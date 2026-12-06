# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy",
#   "scipy",
#   "soundfile",
#   "noisereduce",
#   "pedalboard",
#   "nara-wpe",
# ]
# ///
# -*- coding: utf-8 -*-
"""
小柄口播免费精修 Skill — 录音棚级人声母带 + 轻尾字保护 + 0.000ms 口型锁 + 自动配乐闪避 (audio_studio.py)

核心管线:
  1. 动态去喷麦 + 85Hz 零相位高通（保胸腔厚度）
  2. 口水音瞬态修复（2.2–11kHz 微脉冲抑制）
  3. 广播级 WPE 盲去混响（nara_wpe 85/15 干湿自然融合，自带 STFT Wiener 兜底）
  4. 静音段自适应降噪 + 动态去齿音（5.5–9kHz）
  5. 广播棚 EQ + 双级压缩 + 轻模拟暖色饱和（pedalboard，自带纯 SciPy 兜底）
  6. 轻尾字防吞字托底器（Soft-Tail Upward Leveler，保护 -41 ~ -16 dBFS 句尾轻字）
  7. FFT 互相关强制回锁 0.000ms 零延迟口型对齐
  8. 句间自然连贯 + 轻尾字双护航（5ms 声学起止精准吸附 + >0.30s 冷场压至 65ms 自然气口 + 轻尾字托底，绝不吞字也不留生硬微停顿）
  9. 自动配乐智能闪避（Sidechain Ducking）+ 短视频 LUFS 砖墙限幅母带
"""

from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from scipy import signal

from env_utils import SUBPROCESS_FLAGS, run_cmd

SR = 48000


def zero_phase_band(x: np.ndarray, lo: float, hi: float, sr: int = SR, order: int = 4) -> np.ndarray:
    nyq = sr * 0.5
    sos = signal.butter(order, [lo / nyq, hi / nyq], btype="bandpass", output="sos")
    return signal.sosfiltfilt(sos, x).astype(np.float32)


def stage1_deplosive(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """85Hz 零相位高通 + 85–165Hz 动态喷麦抑制（保胸腔磁性厚度）。"""
    nyq = sr * 0.5
    sos_hp = signal.butter(4, 85.0 / nyq, btype="highpass", output="sos")
    x = signal.sosfiltfilt(sos_hp, x).astype(np.float32)

    low_band = zero_phase_band(x, 85.0, 165.0, sr, order=3)
    mid_band = zero_phase_band(x, 220.0, 1400.0, sr, order=3)
    win = max(1, int(0.020 * sr))
    kernel = np.ones(win, dtype=np.float32) / win
    e_low = np.sqrt(np.maximum(1e-10, np.convolve(low_band ** 2, kernel, mode="same")))
    e_mid = np.sqrt(np.maximum(1e-10, np.convolve(mid_band ** 2, kernel, mode="same")))

    ratio = e_low / (e_mid + 0.015)
    excess = np.clip((ratio - 1.35) / 1.4, 0.0, 1.0) * np.clip((e_low - 0.035) / 0.04, 0.0, 1.0)
    sm = np.ones(max(1, int(0.015 * sr)), dtype=np.float32) / max(1, int(0.015 * sr))
    excess = np.convolve(excess, sm, mode="same")
    atten = 1.0 - 0.78 * excess
    return (x - low_band * (1.0 - atten)).astype(np.float32)


def stage2_declick_mouth_noise(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """精准压制 2.2–11kHz 湿声口水音与吸气瞬态杂点，不闷辅音。"""
    hi_band = zero_phase_band(x, 2200.0, 11000.0, sr, order=3)
    body_band = zero_phase_band(x, 120.0, 800.0, sr, order=3)

    w_fast, w_slow = max(1, int(0.002 * sr)), max(1, int(0.045 * sr))
    env_fast = np.sqrt(np.maximum(1e-12, np.convolve(hi_band ** 2, np.ones(w_fast, np.float32) / w_fast, mode="same")))
    env_slow = np.sqrt(np.maximum(1e-12, np.convolve(hi_band ** 2, np.ones(w_slow, np.float32) / w_slow, mode="same")))
    env_body = np.sqrt(np.maximum(1e-12, np.convolve(body_band ** 2, np.ones(w_slow, np.float32) / w_slow, mode="same")))

    spike = env_fast / (env_slow + 0.002)
    quiet_body = np.clip(1.0 - (env_body / 0.055), 0.25, 1.0)
    click_prob = np.clip((spike - 3.6) / 3.0, 0.0, 1.0) * quiet_body * np.clip((env_fast - 0.004) / 0.006, 0.0, 1.0)
    sm = np.ones(max(1, int(0.004 * sr)), dtype=np.float32) / max(1, int(0.004 * sr))
    click_prob = np.convolve(click_prob, sm, mode="same")
    return (x - hi_band * (0.82 * click_prob)).astype(np.float32)


def stage3_dereverb(x: np.ndarray, sr: int = SR, strength: float = 0.85) -> np.ndarray:
    """WPE 盲去混响（消除空房/卧室墙面回声），默认 85/15 干湿自然融合。"""
    n_fft, hop = 1024, 256
    strength = float(np.clip(strength, 0.0, 0.95))
    if strength <= 0.01:
        return x
    try:
        from nara_wpe.wpe import wpe as nara_wpe_fn  # type: ignore

        _, _, Z = signal.stft(x, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
        Z_clean = nara_wpe_fn(Z[:, None, :], taps=10, delay=3, iterations=3, statistics_mode="full")[:, 0, :]
        _, y_wpe = signal.istft(Z_clean, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
        y_wpe = y_wpe[: len(x)].astype(np.float32)
        if len(y_wpe) < len(x):
            y_wpe = np.pad(y_wpe, (0, len(x) - len(y_wpe)))
        return (strength * y_wpe + (1.0 - strength) * x).astype(np.float32)
    except Exception:
        _, _, Z = signal.stft(x, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
        mag2 = np.abs(Z) ** 2
        reverb_est = np.zeros_like(mag2)
        running = np.zeros(mag2.shape[0], dtype=np.float32)
        for t in range(mag2.shape[1]):
            if t >= 6:
                running = 0.84 * running + 0.16 * mag2[:, t - 6]
            reverb_est[:, t] = running * 0.42
        gain = signal.medfilt2d(np.maximum(0.30, (mag2 - reverb_est) / (mag2 + 1e-10)).astype(np.float32), (3, 3))
        _, y_out = signal.istft(Z * gain, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
        y_out = y_out[: len(x)].astype(np.float32)
        return np.pad(y_out, (0, max(0, len(x) - len(y_out)))).astype(np.float32)


def stage4_denoise_and_deess(x: np.ndarray, sr: int = SR, denoise_strength: float = 0.62) -> np.ndarray:
    """自适应静音采样降噪 + 5.5–9kHz 动态去齿音。"""
    x_dn = x
    if denoise_strength > 0.01:
        try:
            import noisereduce as nr  # type: ignore

            win, step = int(0.5 * sr), int(0.1 * sr)
            if len(x) > win:
                best_i, best_e = 0, float("inf")
                for i in range(0, len(x) - win, step):
                    e = float(np.mean(x[i : i + win] ** 2))
                    if e < best_e:
                        best_e, best_i = e, i
                noise_clip = x[best_i : best_i + win]
                x_dn = nr.reduce_noise(
                    y=x,
                    sr=sr,
                    y_noise=noise_clip,
                    stationary=True,
                    prop_decrease=float(np.clip(denoise_strength, 0.1, 0.85)),
                    n_fft=1024,
                    freq_mask_smooth_hz=350,
                    time_mask_smooth_ms=40,
                ).astype(np.float32)
        except Exception:
            x_dn = x

    sib = zero_phase_band(x_dn, 5500.0, 9000.0, sr, order=3)
    w_sib = max(1, int(0.008 * sr))
    e_sib = np.sqrt(np.maximum(1e-12, np.convolve(sib ** 2, np.ones(w_sib, np.float32) / w_sib, mode="same")))
    over = np.clip((e_sib - 0.022) / 0.045, 0.0, 1.0)
    over = np.convolve(over, np.ones(max(1, int(0.012 * sr)), np.float32) / max(1, int(0.012 * sr)), mode="same")
    return (x_dn - sib * (0.48 * over)).astype(np.float32)


def stage5_studio_mastering_rack(x: np.ndarray, sr: int = SR, warmth: str = "broadcast") -> np.ndarray:
    """广播级暖感 EQ + 双级压缩 + 柔和模拟饱和（缺 pedalboard 时自动退回 SciPy 轻量机架）。"""
    # 先把极小原声预归一化到约 -19 dBFS，保证不同麦克风都能落进最佳压缩甜区
    rms_active = float(np.sqrt(np.mean(x ** 2) + 1e-12))
    target_pre = 10.0 ** (-20.0 / 20.0)
    pre_gain = float(np.clip(target_pre / max(rms_active, 1e-5), 0.35, 8.0))
    x_in = np.clip(x * pre_gain, -0.98, 0.98).astype(np.float32)

    try:
        import pedalboard as pb  # type: ignore

        low_boost = 2.6 if warmth == "podcast_warm" else (1.5 if warmth == "crisp_clean" else 2.2)
        pres_boost = 2.8 if warmth == "crisp_clean" else 2.4
        board = pb.Pedalboard([
            pb.NoiseGate(threshold_db=-44.0, ratio=2.0, attack_ms=6.0, release_ms=180.0),
            pb.HighpassFilter(cutoff_frequency_hz=82.0),
            pb.PeakFilter(cutoff_frequency_hz=148.0, gain_db=low_boost, q=1.0),
            pb.PeakFilter(cutoff_frequency_hz=330.0, gain_db=-2.8, q=1.4),
            pb.PeakFilter(cutoff_frequency_hz=880.0, gain_db=-1.0, q=1.5),
            pb.PeakFilter(cutoff_frequency_hz=3100.0, gain_db=pres_boost, q=1.1),
            pb.HighShelfFilter(cutoff_frequency_hz=9200.0, gain_db=2.0, q=0.7),
            pb.Compressor(threshold_db=-19.0, ratio=2.6, attack_ms=12.0, release_ms=110.0),
            pb.Compressor(threshold_db=-12.0, ratio=1.8, attack_ms=4.0, release_ms=60.0),
            pb.Gain(gain_db=3.2),
            pb.Limiter(threshold_db=-1.5, release_ms=60.0),
        ])
        y = board(x_in, sr)
        y_sat = np.tanh(y * 1.15) / math.tanh(1.15)
        return (0.92 * y + 0.08 * y_sat).astype(np.float32)
    except Exception:
        # 轻量纯 SciPy 兜底：压峰 + 暖饱和
        y = np.tanh(x_in * 1.45) / math.tanh(1.45)
        return y.astype(np.float32)


def stage6_soft_tail_leveler(x: np.ndarray, sr: int = SR, max_boost_db: float = 4.5) -> np.ndarray:
    """
    轻尾字防吞字上拉平衡器 (Soft-Tail Upward Leveler):
    - 仅对 -41 ~ -16 dBFS 之间的轻声尾字平滑托升（最高 +4.5 dB）
    - -41 dBFS 以下纯底噪区保持 0 dB 增益，绝不把底噪抽上来！
    - 120ms 平滑包络，听感完全自然无抽吸感
    """
    if max_boost_db <= 0.1:
        return x
    win = max(1, int(0.030 * sr))
    env = np.sqrt(np.maximum(1e-12, np.convolve(x ** 2, np.ones(win, np.float32) / win, mode="same")))
    db = 20.0 * np.log10(env + 1e-12)

    # 在 [-41, -35] 渐入，在 [-35, -24] 达最大托升，在 [-24, -16] 渐回 0dB
    fade_in = np.clip((db - (-41.0)) / 6.0, 0.0, 1.0)
    fade_out = np.clip((-16.0 - db) / 8.0, 0.0, 1.0)
    boost_db = max_boost_db * fade_in * fade_out

    sm_win = max(1, int(0.120 * sr))
    boost_db = np.convolve(boost_db, np.ones(sm_win, np.float32) / sm_win, mode="same")
    gain = np.power(10.0, boost_db / 20.0).astype(np.float32)
    y = x * gain
    # 透明软限幅防局部过载
    return np.clip(y, -0.96, 0.96).astype(np.float32)


def align_zero_lag(ref: np.ndarray, proc: np.ndarray, sr: int = SR) -> tuple[np.ndarray, float, float]:
    """FFT 互相关强制回锁 0.000ms 零延迟口型对齐。"""
    n = min(len(ref), len(proc))
    if n < int(0.5 * sr):
        return proc[: len(ref)], 0.0, 0.0
    s0 = min(int(5 * sr), max(0, n // 4))
    s1 = min(n, s0 + int(15 * sr))
    a = ref[s0:s1] - np.mean(ref[s0:s1])
    b = proc[s0:s1] - np.mean(proc[s0:s1])
    max_shift = min(int(0.06 * sr), len(a) // 4)
    if max_shift < 1:
        return proc[: len(ref)], 0.0, 0.0

    corr = signal.correlate(b, a, mode="full", method="fft")
    mid = len(a) - 1
    lag = int(np.argmax(corr[mid - max_shift : mid + max_shift + 1])) - max_shift

    if lag > 0:
        aligned = np.concatenate([proc[lag:], np.zeros(lag, dtype=np.float32)])
    elif lag < 0:
        aligned = np.concatenate([np.zeros(-lag, dtype=np.float32), proc[:lag]])
    else:
        aligned = proc
    aligned = aligned[: len(ref)]
    if len(aligned) < len(ref):
        aligned = np.pad(aligned, (0, len(ref) - len(aligned)))

    b2 = aligned[s0:s1] - np.mean(aligned[s0:s1])
    lag2 = int(np.argmax(signal.correlate(b2, a, mode="full", method="fft")[mid - max_shift : mid + max_shift + 1])) - max_shift
    return aligned.astype(np.float32), round(lag * 1000.0 / sr, 3), round(lag2 * 1000.0 / sr, 3)


def detect_speech_segments(
    wav: np.ndarray,
    sr: int = SR,
    fps: float = 30.0,
    silence_db: float = -42.5,
    min_silence_sec: float = 0.30,
    head_pad_sec: float = 0.025,
    tail_pad_sec: float = 0.042,
) -> list[tuple[int, int]]:
    """
    句间自然连贯 + 轻尾字防吞字双重精剪检测（v1.2.0 升级）:
    - 5ms 高精度 RMS 声学包络扫描：只裁掉真正 >= 0.30s 的句间冷场，收紧为约 65ms 自然呼吸衔接
    - 句尾按 -42.5 dBFS 真实尾音衰减点再留 42ms 尾韵，搭配 Soft-Tail Upward Leveler 托底，
      彻底根治「既要保轻尾字、又不能在句与句之间留下生硬小停顿」的两难痛点！
    - 返回严格对齐到目标帧率整数帧的保留片段列表 [(start_frame, end_frame), ...]
    """
    total_frames = max(1, int(round(len(wav) / sr * fps)))
    hop = int(0.005 * sr)  # 5ms 声学精细步进
    n_hops = len(wav) // hop
    if n_hops < 40:
        return [(0, total_frames)]

    frames = wav[: n_hops * hop].reshape(n_hops, hop)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    db = 20.0 * np.log10(rms)

    active = db >= silence_db
    min_sil_hops = int(round(min_silence_sec / 0.005))

    keep = np.ones(n_hops, dtype=bool)
    i = 0
    while i < n_hops:
        if not active[i]:
            j = i
            while j < n_hops and not active[j]:
                j += 1
            if (j - i) >= min_sil_hops:
                cut_s = 0 if i == 0 else i + int(round(tail_pad_sec / 0.005))
                cut_e = n_hops if j == n_hops else j - int(round(head_pad_sec / 0.005))
                if cut_e > cut_s:
                    keep[cut_s:cut_e] = False
            i = j
        else:
            i += 1

    segs_sec: list[tuple[float, float]] = []
    in_seg = False
    s_idx = 0
    for idx, k in enumerate(keep):
        if k and not in_seg:
            s_idx = idx
            in_seg = True
        elif not k and in_seg:
            segs_sec.append((s_idx * 0.005, idx * 0.005))
            in_seg = False
    if in_seg:
        segs_sec.append((s_idx * 0.005, n_hops * 0.005))

    if not segs_sec:
        return [(0, total_frames)]

    frame_segs: list[tuple[int, int]] = []
    for s_t, e_t in segs_sec:
        f0 = max(0, int(math.floor(s_t * fps)))
        f1 = min(total_frames, int(math.ceil(e_t * fps)))
        if f1 - f0 < max(2, int(0.08 * fps)):
            continue
        if frame_segs and f0 <= frame_segs[-1][1] + 1:
            frame_segs[-1] = (frame_segs[-1][0], max(frame_segs[-1][1], f1))
        else:
            frame_segs.append((f0, f1))

    return frame_segs or [(0, total_frames)]


def refine_keep_ranges_continuous(
    wav: np.ndarray,
    keep_ranges_sec: list[tuple[float, float]],
    sr: int = SR,
    fps: float = 30.0,
    max_internal_sil_sec: float = 0.30,
    keep_breath_sec: float = 0.065,
    sil_db: float = -42.5,
) -> list[tuple[int, int]]:
    """
    语义精剪句间连贯优化器（v1.2.0 新增）:
    对 AI 给出的 `--keep-ranges` 执行两步无痕顺滑精修：
      1. 5ms 声学起止微吸附（±20ms 安全窗口，绝不误吞相邻重录词，同时剥掉多余句首/句尾冷空气）
      2. 自动压缩段内 >0.30s 的长停顿至 65ms 自然气口（40ms 句尾衰减 + 25ms 下句起音）
    配合 video_polish.py 的 24ms 等功率升余弦交叉淡化，让每句话严丝合缝自然连贯！
    """
    total_frames = max(1, int(round(len(wav) / sr * fps)))
    dur = len(wav) / float(sr)
    hop = int(0.005 * sr)
    n_win = len(wav) // hop
    if n_win < 20 or not keep_ranges_sec:
        return [(0, total_frames)]

    rms_5ms = np.sqrt(np.mean(wav[: n_win * hop].reshape(n_win, hop) ** 2, axis=1) + 1e-12)
    db_5ms = 20.0 * np.log10(rms_5ms + 1e-12)

    def _snap_start(t_hint: float) -> float:
        i0 = max(0, int((t_hint - 0.015) / 0.005))
        i1 = min(n_win - 1, int((t_hint + 0.025) / 0.005))
        idx = int(t_hint / 0.005)
        for i in range(i0, i1 + 1):
            if db_5ms[i] > -36.0:
                idx = i
                break
        return max(0.0, idx * 0.005 - 0.018)

    def _snap_end(t_hint: float) -> float:
        i0 = max(0, int((t_hint - 0.020) / 0.005))
        i1 = min(n_win - 1, int((t_hint + 0.025) / 0.005))
        last = int(t_hint / 0.005)
        for i in range(i0, i1 + 1):
            if db_5ms[i] > -40.5:
                last = i
        return min(dur, (last + 1) * 0.005 + 0.032)

    min_sil_w = int(round(max_internal_sil_sec / 0.005))
    refined_sec: list[tuple[float, float]] = []
    for raw_a, raw_b in keep_ranges_sec:
        a = _snap_start(float(raw_a))
        b = _snap_end(float(raw_b))
        if refined_sec and a < refined_sec[-1][1] and (float(raw_a) - refined_sec[-1][1]) < 0.20:
            a = refined_sec[-1][1]
        if b - a < 0.10:
            continue

        ia = max(0, int(a / 0.005))
        ib = min(n_win - 1, int(b / 0.005))
        runs: list[tuple[int, int]] = []
        cur = None
        for i in range(ia, ib + 1):
            if db_5ms[i] < sil_db:
                if cur is None:
                    cur = i
            else:
                if cur is not None:
                    if (i - cur) >= min_sil_w:
                        runs.append((cur, i))
                    cur = None
        if cur is not None and (ib - cur) >= min_sil_w:
            runs.append((cur, ib))

        if not runs:
            refined_sec.append((a, b))
        else:
            pos = a
            for r0, r1 in runs:
                t0 = r0 * 0.005 + 0.040
                t1 = r1 * 0.005 - max(0.015, keep_breath_sec - 0.040)
                if t1 > t0 + 0.05 and t0 > pos + 0.08:
                    refined_sec.append((pos, t0))
                    pos = max(t0, t1)
            if b > pos + 0.08:
                refined_sec.append((pos, b))

    frame_segs: list[tuple[int, int]] = []
    for s_t, e_t in refined_sec:
        f0 = max(0, int(round(s_t * fps)))
        f1 = min(total_frames, int(round(e_t * fps)))
        if f1 - f0 < 2:
            continue
        if frame_segs and f0 <= frame_segs[-1][1]:
            f0 = frame_segs[-1][1]
        if f1 - f0 >= 2:
            frame_segs.append((f0, f1))
    return frame_segs or [(0, total_frames)]


def enhance_vocal_wav(
    in_wav: Path,
    out_wav: Path,
    enable_dereverb: bool = True,
    denoise_strength: float = 0.62,
    warmth: str = "broadcast",
    soft_tail_protect: bool = True,
) -> dict[str, Any]:
    """执行完整 7 级录音棚人声美化 + 0.000ms 口型锁。"""
    raw, sr = sf.read(str(in_wav), dtype="float32")
    if raw.ndim > 1:
        raw = raw.mean(axis=1)
    if sr != SR:
        # 统一重采样到 48kHz
        g = math.gcd(sr, SR)
        raw = signal.resample_poly(raw, SR // g, sr // g).astype(np.float32)
        sr = SR

    x = stage1_deplosive(raw, sr)
    x = stage2_declick_mouth_noise(x, sr)
    if enable_dereverb:
        x = stage3_dereverb(x, sr, strength=0.85)
    x = stage4_denoise_and_deess(x, sr, denoise_strength=denoise_strength)
    x = stage5_studio_mastering_rack(x, sr, warmth=warmth)
    if soft_tail_protect:
        x = stage6_soft_tail_leveler(x, sr, max_boost_db=4.5)
    x, raw_lag_ms, post_lag_ms = align_zero_lag(raw, x, sr)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if not np.all(np.isfinite(x)):
        raise RuntimeError("人声美化输出包含 NaN/Inf 异常值")
    sf.write(str(out_wav), x, sr, subtype="PCM_24")
    return {
        "sample_rate": sr,
        "duration_sec": round(len(x) / sr, 3),
        "raw_lag_ms": raw_lag_ms,
        "post_lag_ms": post_lag_ms,
    }


def _measure_lufs(ffmpeg_path: str, audio_path: Path, default_lufs: float = -16.0, max_sec: float = 0.0) -> tuple[float, float]:
    """用 FFmpeg ebur128 测量音频集成响度 (LUFS) 与真峰值 (dBFS)。"""
    cmd = [ffmpeg_path, "-v", "info"]
    if max_sec > 0:
        cmd.extend(["-t", f"{max_sec:.1f}"])
    cmd.extend(["-i", str(audio_path), "-af", "ebur128=peak=true", "-f", "null", "-"])
    probe = run_cmd(cmd, timeout=60)
    measured_i = default_lufs
    measured_tp = -1.5
    for line in reversed((probe.stderr or "").splitlines()):
        s = line.strip()
        if s.startswith("I:") and "LUFS" in s:
            try:
                measured_i = float(s.split()[1])
                break
            except Exception:
                pass
    for line in reversed((probe.stderr or "").splitlines()):
        s = line.strip()
        if s.startswith("Peak:") and "dBFS" in s:
            try:
                measured_tp = float(s.split()[1])
                break
            except Exception:
                pass
    return measured_i, measured_tp


def mix_bgm_and_master_lufs(
    ffmpeg_path: str,
    voice_wav: Path,
    out_wav: Path,
    bgm_path: Path | None = None,
    bgm_rel_db: float = -18.0,
    target_lufs: float = -12.0,
) -> dict[str, Any]:
    """
    自动配乐智能闪避 (Sidechain Ducking) + 短视频高响度 4× 超采样砖墙母带。
    - 自动测量用户导入的任意 BGM 自身响度并精准归一化到人声下方 `bgm_rel_db`，
      无论用户拖入极响电音还是极轻钢琴曲，配乐永远恰到好处绝不盖人声！
    - 保证背景音乐保持 1.00× 原速、人开口柔和压低、结尾 1.2s 平滑淡出、真峰值 <= -1.0 dBFS。
    """
    info = sf.info(str(voice_wav))
    dur = float(info.duration)
    if dur < 0.2:
        raise RuntimeError(f"输入人声时长异常过短: {dur}s")
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    # 先测语音集成响度（I）精确计算目标增益（单遍零相位漂移增益 + 4× 砖墙限幅，绝不引入双遍 FIR 滞后！）
    measured_i, _ = _measure_lufs(ffmpeg_path, voice_wav, default_lufs=-16.0)
    gain_db = float(np.clip(target_lufs - measured_i, -12.0, 16.0))
    fade_start = max(0.0, dur - 1.2)
    bgm_measured_i = None

    if bgm_path and bgm_path.is_file():
        # 自适应测量用户 BGM 自身响度，确保精准落在 (target_lufs + bgm_rel_db + 2.5dB 闪避余量)
        bgm_measured_i, _ = _measure_lufs(ffmpeg_path, bgm_path, default_lufs=-14.0, max_sec=45.0)
        desired_bgm_idle_lufs = target_lufs + bgm_rel_db + 2.5
        bgm_gain_db = float(np.clip(desired_bgm_idle_lufs - bgm_measured_i, -36.0, 12.0))
        fc = (
            f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={gain_db:+.2f}dB,asplit=2[v_mix][v_sc];"
            f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:{dur:.4f},asetpts=PTS-STARTPTS,"
            f"volume={bgm_gain_db:+.2f}dB,afade=t=in:st=0:d=0.6,afade=t=out:st={fade_start:.4f}:d=1.2[m_pre];"
            f"[m_pre][v_sc]sidechaincompress=threshold=0.04:ratio=3.2:attack=25:release=360:makeup=1[m_duck];"
            f"[v_mix][m_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            f"aresample=192000,alimiter=limit=0.78:level=disabled:attack=0.3:release=30:asc=0,aresample=48000[out]"
        )
        cmd = [
            ffmpeg_path, "-y", "-v", "error",
            "-i", str(voice_wav),
            "-stream_loop", "-1", "-i", str(bgm_path),
            "-filter_complex", fc,
            "-map", "[out]",
            "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
            str(out_wav),
        ]
    else:
        af = (
            f"aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={gain_db:+.2f}dB,"
            f"aresample=192000,alimiter=limit=0.78:level=disabled:attack=0.3:release=30:asc=0,aresample=48000"
        )
        cmd = [
            ffmpeg_path, "-y", "-v", "error",
            "-i", str(voice_wav),
            "-af", af,
            "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
            str(out_wav),
        ]

    res = run_cmd(cmd, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"音频终混失败: {res.stderr}")

    # 复测最终成片响度、真峰值与时长一致性自检
    out_info = sf.info(str(out_wav))
    if abs(out_info.duration - dur) > 0.35:
        raise RuntimeError(f"终混音频时长异常: 预期 {dur:.2f}s，实际 {out_info.duration:.2f}s")
    final_lufs, final_tp = _measure_lufs(ffmpeg_path, out_wav, default_lufs=target_lufs)

    return {
        "pre_lufs": round(measured_i, 2),
        "applied_gain_db": round(gain_db, 2),
        "bgm_measured_lufs": round(bgm_measured_i, 2) if bgm_measured_i is not None else None,
        "final_lufs": round(final_lufs, 2),
        "final_true_peak_dbfs": round(final_tp, 2),
        "bgm_used": bool(bgm_path and bgm_path.is_file()),
    }
