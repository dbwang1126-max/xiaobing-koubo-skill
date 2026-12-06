# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy",
#   "scipy",
#   "soundfile",
#   "noisereduce",
#   "pedalboard",
#   "nara-wpe",
#   "pillow",
# ]
# ///
# -*- coding: utf-8 -*-
"""
小柄口播免费精修 Skill — 画面升级 + 发图仿色 + 10秒 A/B 前后对比 + 零漂移合成引擎 (video_polish.py)
"""

from __future__ import annotations

import math
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

from audio_studio import (
    SR,
    detect_speech_segments,
    enhance_vocal_wav,
    mix_bgm_and_master_lufs,
    refine_keep_ranges_continuous,
)
from color_match import generate_reference_cube_lut
from env_utils import (
    IS_MACOS,
    IS_WINDOWS,
    detect_gpu_info,
    find_ffmpeg_pair,
    pick_best_h264_encoder,
    probe_media,
    run_cmd,
)

# 5 套实战打磨过的口播电影级调色预设（纯 FFmpeg 高速滤镜，全平台 0 依赖）
COLOR_PRESETS: dict[str, dict[str, str]] = {
    "none": {
        "label": "原片色彩（不调色）",
        "desc": "保持相机原始色彩，不做色温与风格调整",
        "vf": "",
    },
    "natural_clean": {
        "label": "自然通透去黄（推荐）",
        "desc": "轻降室内暖黄偏色、提亮通透肤质，最适合日常室内口播",
        "vf": "colorbalance=rs=-0.03:gs=0.00:bs=0.04:rm=-0.025:gm=0.005:bm=0.035:rh=-0.015:gh=0.00:bh=0.02,eq=contrast=1.05:saturation=1.05:gamma=1.03",
    },
    "dark_tech": {
        "label": "暗黑科技冷调（AI 频道风）",
        "desc": "背景压稳显深邃、冷青高光质感，同时保住面部血色",
        "vf": "colorbalance=rs=-0.05:gs=-0.01:bs=0.07:rm=-0.02:gm=0.00:bm=0.04:rh=0.01:gh=0.01:bh=0.03,eq=contrast=1.09:saturation=1.04:brightness=-0.01:gamma=1.01",
    },
    "warm_skin": {
        "label": "暖调日系好气色",
        "desc": "改善冷白光发青显没精神的问题，画面温和亲切",
        "vf": "colorbalance=rs=0.02:gs=0.01:bs=-0.03:rm=0.03:gm=0.01:bm=-0.025:rh=0.02:gh=0.01:bh=-0.01,eq=contrast=1.04:saturation=1.07:gamma=1.04",
    },
    "news_crisp": {
        "label": "高清新闻质感",
        "desc": "层次明快、干净利落、高清晰度锐利反差",
        "vf": "colorbalance=rs=-0.02:gs=0.00:bs=0.025:rm=-0.015:gm=0.00:bm=0.02,eq=contrast=1.08:saturation=1.03:gamma=1.02",
    },
    "cinema_teal": {
        "label": "电影青橙质感",
        "desc": "暗部微带青蓝层次、中亮部暖肤色突出，大片氛围感",
        "vf": "colorbalance=rs=-0.06:gs=0.01:bs=0.06:rm=0.025:gm=0.00:bm=-0.02:rh=0.03:gh=0.01:bh=-0.02,eq=contrast=1.10:saturation=1.08:gamma=1.00",
    },
}

# 智能补光档位（FFmpeg 影调曲线提拉 + 肤色中性提亮，无脏暗角）
LIGHTING_MODES: dict[str, dict[str, str]] = {
    "off": {"label": "关闭补光", "vf": ""},
    "light": {
        "label": "轻柔补光（自然提气色）",
        "vf": "curves=master='0/0 0.25/0.30 0.55/0.60 1/1'",
    },
    "medium": {
        "label": "标准柔光箱补光（室内暗光推荐）",
        "vf": "curves=master='0/0 0.22/0.30 0.50/0.59 0.80/0.86 1/1',eq=contrast=1.03",
    },
    "strong": {
        "label": "强力暗房救场补光",
        "vf": "curves=master='0/0 0.20/0.33 0.48/0.61 0.78/0.87 1/1',eq=contrast=1.05",
    },
}


def escape_ffmpeg_filter_path(p: Path) -> str:
    """安全转义 FFmpeg 滤镜路径参数（正确处理 Windows 盘符冒号与反斜杠）。"""
    s = str(p.resolve()).replace("\\", "/")
    s = s.replace(":", r"\:")
    s = s.replace("'", r"\'")
    return s


def _load_cjk_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = []
    if IS_WINDOWS:
        candidates = [
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
        ]
    elif IS_MACOS:
        candidates = [
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_ab_overlay_png(width: int, height: int, out_png: Path, audio_mode: str = "switch") -> None:
    """用 Pillow 绘制左右分屏 A/B 对比透明叠加层（青蓝分割线 + 高对比角标，跨平台零字体兼容报错）。"""
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im, "RGBA")
    cx = width // 2

    # 居中发光分割线
    draw.rectangle([cx - 6, 0, cx + 6, height], fill=(34, 211, 238, 60))
    draw.rectangle([cx - 2, 0, cx + 2, height], fill=(34, 211, 238, 245))

    pad = max(18, width // 42)
    f_size = max(24, int(min(width, height) * 0.036))
    font = _load_cjk_font(f_size)

    def draw_pill(x: int, y: int, text: str, bg: tuple[int, int, int, int], fg: tuple[int, int, int, int], align_right: bool = False) -> None:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pw, ph = tw + int(f_size * 1.1), th + int(f_size * 0.65)
        rx = x - pw if align_right else x
        draw.rounded_rectangle([rx, y, rx + pw, y + ph], radius=ph // 2, fill=bg)
        tx = rx + (pw - tw) // 2 - bbox[0]
        ty = y + (ph - th) // 2 - bbox[1]
        draw.text((tx, ty), text, font=font, fill=fg)

    draw_pill(pad, pad, "处理前 · 原片直出", (15, 23, 42, 235), (226, 232, 240, 255), align_right=False)
    draw_pill(width - pad, pad, "处理后 · AI 本地免费精修", (34, 211, 238, 245), (6, 11, 23, 255), align_right=True)

    # 底部提示条（说明音频前 5 秒原声 / 后 5 秒精修）
    if audio_mode == "switch":
        sub_font = _load_cjk_font(max(18, int(f_size * 0.72)))
        tip = "声音对比：前 5 秒原声直录  →  后 5 秒 7 级录音棚精修"
        bb = draw.textbbox((0, 0), tip, font=sub_font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        pw, ph = tw + 36, th + 20
        bx = (width - pw) // 2
        by = height - ph - pad
        draw.rounded_rectangle([bx, by, bx + pw, by + ph], radius=ph // 2, fill=(6, 11, 23, 225), outline=(34, 211, 238, 190), width=2)
        draw.text((bx + 18 - bb[0], by + 10 - bb[1]), tip, font=sub_font, fill=(241, 245, 249, 255))

    im.save(str(out_png), "PNG")


def build_video_filter_chain(
    meta: dict[str, Any],
    opts: dict[str, Any],
    lut_cube_path: Path | None = None,
) -> list[str]:
    """根据用户选项与原片规格组装高质量 FFmpeg 视频滤镜链。"""
    vfs: list[str] = []

    # 1. 帧率稳帧 / 提升（彻底治好手机 VFR 可变帧率导致的音画不同步）
    target_fps = int(opts.get("target_fps") or 0)
    if target_fps > 0:
        vfs.append(f"fps={target_fps}")

    # 2. 分级清晰度与 4K 升级（严守已美颜原片防过塑保护！）
    upscale_4k = bool(opts.get("upscale_4k", False))
    beauty_protect = bool(opts.get("beauty_protect", False))
    w, h = meta["width"], meta["height"]
    is_vert = h > w

    if upscale_4k:
        tw, th = (2160, 3840) if is_vert else (3840, 2160)
        if w < tw or h < th:
            # 非美颜原片先清暗部彩色颗粒底噪，再 Lanczos 4K + 双频棚拍清晰度重构（微反差 + CAS 自适应边缘锐化）
            if not beauty_protect:
                vfs.append("hqdn3d=3.5:2.8:6.0:5.0")
            vfs.append(f"scale={tw}:{th}:flags=lanczos+accurate_rnd+full_chroma_int")
            if beauty_protect:
                # 已美颜原片禁止强锐化与压黑（防止眼神/睫毛边缘显假或变塑料）
                vfs.append("cas=strength=0.14")
            else:
                vfs.append("unsharp=lx=7:ly=7:la=0.72:cx=3:cy=3:ca=0.18")
                vfs.append("cas=strength=0.48")
        else:
            # 本身已是 4K，仅做干净清晰度微提
            if beauty_protect:
                vfs.append("cas=strength=0.10")
            else:
                vfs.append("unsharp=lx=5:ly=5:la=0.42:cx=3:cy=3:ca=0.12")
                vfs.append("cas=strength=0.32")
    else:
        if not beauty_protect and opts.get("light_sharpen", True):
            vfs.append("hqdn3d=2.2:1.8:4.0:3.0")
            vfs.append("unsharp=lx=5:ly=5:la=0.65:cx=3:cy=3:ca=0.15")
            vfs.append("cas=strength=0.45")

    # 3. 智能画面补光
    light_mode = str(opts.get("lighting_mode") or "off")
    if light_mode in LIGHTING_MODES and LIGHTING_MODES[light_mode]["vf"]:
        vfs.append(LIGHTING_MODES[light_mode]["vf"])

    # 4. 电影级调色预设（若启用了发图仿色，则预设可退让或温和叠加）
    preset = str(opts.get("color_preset") or "none")
    if preset in COLOR_PRESETS and COLOR_PRESETS[preset]["vf"] and not lut_cube_path:
        vfs.append(COLOR_PRESETS[preset]["vf"])

    # 5. 发图仿色 3D LUT（优先级高于通用预设）
    if lut_cube_path and lut_cube_path.is_file():
        vfs.append(f"lut3d=file='{escape_ffmpeg_filter_path(lut_cube_path)}':interp=tetrahedral")

    vfs.append("format=yuv420p")
    return vfs


def _apply_speed_and_trim_audio_video(
    ffmpeg_path: str,
    src_video: Path,
    enhanced_vocal_wav: Path,
    segments: list[tuple[int, int]],
    fps: int,
    speed: float,
    vf_chain: list[str],
    enc_name: str,
    enc_args: list[str],
    out_video_only: Path,
    out_vocal_wav: Path,
    work_dir: Path,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """
    整数帧零漂移精确裁剪 + 可选保音高微提速：
    - 视频采用两段式精确寻帧 (-ss max(0, s-2.5) -i SRC + trim + setpts)，避免单次 -ss 关键帧误差
    - 音频采用 [f0*spf : f1*spf] 采样锁 + WSOLA atempo，每段严格锁死整数帧样本数，累计漂移 0.000ms
    """
    vocal, sr = sf.read(str(enhanced_vocal_wav), dtype="float32")
    if vocal.ndim > 1:
        vocal = vocal.mean(axis=1)
    spf = sr / float(fps)  # 30fps->1600, 50fps->960, 60fps->800 (全为精确整数!)

    seg_video_files: list[Path] = []
    seg_audio_pieces: list[tuple[np.ndarray, int, int]] = []
    total_out_frames = 0
    orig_total_frames = sum(max(0, b - a) for a, b in segments)
    xfade_n = int(0.024 * sr)  # 24ms 等功率升余弦重叠交叉淡化，彻底消除句间断层感与爆音！

    for idx, (f0, f1) in enumerate(segments):
        if f1 <= f0:
            continue
        s_sec = f0 / float(fps)
        e_sec = f1 / float(fps)
        dur_orig = e_sec - s_sec
        nf = max(2, int(round(dur_orig / speed * fps)))
        eff_speed = dur_orig / (nf / float(fps))
        target_samples = int(round(nf * spf))
        total_out_frames += nf

        # 1. 视频两段式精准寻帧与渲染
        pre_ss = max(0.0, s_sec - 2.5)
        fine_ss = s_sec - pre_ss
        fine_end = e_sec - pre_ss
        seg_vf = list(vf_chain)
        seg_vf.insert(0, f"trim=start={fine_ss:.6f}:end={fine_end:.6f},setpts=(PTS-STARTPTS)/{eff_speed:.8f}")
        # 确保输出严格锁定目标 fps
        seg_v_path = work_dir / f"seg_{idx:04d}.mp4"
        cmd_v = [
            ffmpeg_path, "-y", "-v", "error",
            "-ss", f"{pre_ss:.6f}", "-i", str(src_video),
            "-vf", ",".join(seg_vf),
            "-r", str(fps), "-frames:v", str(nf),
            "-video_track_timescale", "90000",
            "-an", "-c:v", enc_name, *enc_args,
            str(seg_v_path),
        ]
        r_v = run_cmd(cmd_v, timeout=600)
        if r_v.returncode != 0:
            raise RuntimeError(f"视频切片渲染失败 (段 {idx}): {r_v.stderr}")
        seg_video_files.append(seg_v_path)

        # 2. 音频精确样本切片（多取 24ms 前导样本供等功率升余弦交叉淡化，严格零帧漂移！）
        extra_lead = xfade_n if idx > 0 else 0
        raw_lead = int(round(extra_lead * eff_speed))
        i0_raw = int(round(f0 * spf))
        i0 = max(0, i0_raw - raw_lead)
        actual_raw_lead = i0_raw - i0
        actual_lead_out = int(round(actual_raw_lead / eff_speed))
        i1 = min(len(vocal), int(round(f1 * spf)) + int(0.04 * sr))
        chunk = vocal[i0:i1]
        if abs(eff_speed - 1.0) > 0.002 and len(chunk) > 256:
            a_in = work_dir / f"a_in_{idx:04d}.wav"
            a_out = work_dir / f"a_out_{idx:04d}.wav"
            sf.write(str(a_in), chunk, sr, subtype="PCM_24")
            r_a = run_cmd(
                [ffmpeg_path, "-y", "-v", "error", "-i", str(a_in), "-af", f"atempo={eff_speed:.6f}", "-c:a", "pcm_s24le", str(a_out)],
                timeout=60,
            )
            if r_a.returncode == 0 and a_out.is_file():
                chunk, _ = sf.read(str(a_out), dtype="float32")
                if chunk.ndim > 1:
                    chunk = chunk.mean(axis=1)

        want_n = target_samples + actual_lead_out
        if len(chunk) < want_n:
            chunk = np.pad(chunk, (0, want_n - len(chunk)))
        else:
            chunk = chunk[:want_n]
        seg_audio_pieces.append((chunk.astype(np.float32), target_samples, actual_lead_out))

        if progress_cb:
            pct = 45 + int(35 * (idx + 1) / max(1, len(segments)))
            progress_cb(pct, f"零漂移连贯精剪渲染片段 {idx + 1}/{len(segments)}...")

    # 等功率升余弦重叠拼接（保证每段起始点严格锁死在 pos = out_f0 * spf，句间丝滑无断层！）
    if seg_audio_pieces:
        total_out_samples = sum(n for _, n, _ in seg_audio_pieces)
        full_audio = np.zeros(total_out_samples, dtype=np.float32)
        pos = 0
        for p_idx, (chunk, need_n, lead_n) in enumerate(seg_audio_pieces):
            if p_idx == 0:
                full_audio[0:need_n] = chunk[lead_n : lead_n + need_n]
            else:
                xf = min(xfade_n, lead_n, pos, need_n)
                if xf > 4:
                    t_rad = np.linspace(0.0, np.pi * 0.5, xf, dtype=np.float32)
                    full_audio[pos - xf : pos] = (
                        full_audio[pos - xf : pos] * np.cos(t_rad)
                        + chunk[lead_n - xf : lead_n] * np.sin(t_rad)
                    )
                full_audio[pos : pos + need_n] = chunk[lead_n : lead_n + need_n]
            pos += need_n
        fi = min(int(0.010 * sr), len(full_audio) // 4)
        if fi > 1:
            full_audio[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
            full_audio[-fi:] *= np.linspace(1.0, 0.0, fi, dtype=np.float32)
    else:
        full_audio = vocal
    sf.write(str(out_vocal_wav), full_audio, sr, subtype="PCM_24")

    concat_txt = work_dir / "concat.txt"
    escaped_lines = []
    for p in seg_video_files:
        sp = p.as_posix().replace("'", r"'\''")
        escaped_lines.append(f"file '{sp}'")
    concat_txt.write_text("\n".join(escaped_lines) + "\n", encoding="utf-8")
    r_cat = run_cmd(
        [ffmpeg_path, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(out_video_only)],
        timeout=300,
    )
    if r_cat.returncode != 0:
        raise RuntimeError(f"视频拼接失败: {r_cat.stderr}")

    return {
        "segments_kept": len(seg_video_files),
        "orig_kept_sec": round(orig_total_frames / float(fps), 2),
        "final_video_sec": round(total_out_frames / float(fps), 2),
        "final_audio_sec": round(len(full_audio) / float(sr), 2),
    }


def render_ab_preview(
    video_path: Path,
    out_path: Path,
    opts: dict[str, Any],
    preview_start: float | None = None,
    preview_duration: float = 10.0,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """
    一键生成 10 秒左右分屏「处理前 vs 处理后」高冲击力对比样片：
    - 画面左半边：原片直出；右半边：经本 Skill 优化后的画质 + 补光 + 调色/仿色
    - 声音前 5 秒：原片直录原声；后 5 秒：7 级录音棚精修 + 配乐闪避
    """
    ff, fp = find_ffmpeg_pair()
    if not ff or not fp:
        raise RuntimeError("未找到 FFmpeg/FFprobe，请先安装 FFmpeg")

    meta = probe_media(str(video_path), fp)
    gpu = detect_gpu_info()
    enc_name, enc_args = pick_best_h264_encoder(ff, gpu.get("vendor", ""))

    dur = min(preview_duration, max(2.0, meta["duration_sec"]))
    start_t = float(preview_start) if preview_start is not None else min(max(0.0, meta["duration_sec"] * 0.15), max(0.0, meta["duration_sec"] - dur))
    target_fps = int(opts.get("target_fps") or (50 if 48 <= meta["avg_fps"] <= 52 else (60 if meta["avg_fps"] >= 55 else 30)))

    # 预览直接按真实目标分辨率出片（开启 4K 时直接出真 4K 分屏，绝不缩水成模糊 1080p！）
    is_vert = meta["height"] > meta["width"]
    use_4k = bool(opts.get("upscale_4k", True))
    if use_4k:
        pw, ph = (2160, 3840) if is_vert else (3840, 2160)
    else:
        pw, ph = (1080, 1920) if is_vert else (1920, 1080)

    if progress_cb:
        progress_cb(10, "正在直接从无损原片提取 10 秒音频与色彩样本...")

    with tempfile.TemporaryDirectory(prefix="koubo_ab_") as tmp:
        td = Path(tmp)
        # 1. 如果传了参考图，直接对原视频生成发图仿色 3D LUT（绝不对原视频做有损二次压制！）
        lut_path: Path | None = None
        lut_info = None
        ref_img = str(opts.get("reference_image") or "").strip()
        if ref_img and Path(ref_img).is_file():
            if progress_cb:
                progress_cb(25, "正在按参考图计算肤色保护 + 黑白场锚定 3D LUT 仿色...")
            lut_path = td / "ref_match.cube"
            lut_info = generate_reference_cube_lut(
                ff, video_path, Path(ref_img), lut_path,
                strength=float(opts.get("color_strength", 0.65)),
                skin_protect=float(opts.get("skin_protect", 0.60)),
            )

        # 2. 音频前后对比合成：直接从原视频抽取标准 WAV（严禁往 .mp4 塞 pcm_s24le 导致 24/32bit 错位变白噪！）
        ab_audio = td / "ab_audio.wav"
        voice_stats = None
        master_stats = None
        if meta["has_audio"]:
            if progress_cb:
                progress_cb(42, "正在运行 7 级录音棚人声精修与 0.000ms 口型对齐...")
            raw_wav = td / "raw.wav"
            r_wav = run_cmd(
                [
                    ff, "-y", "-v", "error",
                    "-ss", f"{start_t:.3f}", "-i", str(video_path),
                    "-t", f"{dur:.3f}",
                    "-vn", "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s24le",
                    str(raw_wav),
                ],
                timeout=60,
            )
            if r_wav.returncode != 0 or not raw_wav.is_file():
                raise RuntimeError(f"预览音频提取失败: {r_wav.stderr}")

            # 强制自检：确保抽取出的音频时长与目标一致（杜绝静默截断或步长错位）
            raw_s_mono, sr_chk = sf.read(str(raw_wav), dtype="float32")
            if sr_chk != SR or len(raw_s_mono) < int(dur * SR * 0.85):
                raise RuntimeError(f"提取音轨异常（sr={sr_chk}, len={len(raw_s_mono)}/{int(dur*SR)}）")

            if opts.get("studio_voice", True):
                enh_wav = td / "enh.wav"
                voice_stats = enhance_vocal_wav(
                    raw_wav, enh_wav,
                    enable_dereverb=bool(opts.get("enable_dereverb", True)),
                    denoise_strength=float(opts.get("denoise_strength", 0.62)),
                    warmth=str(opts.get("voice_warmth", "broadcast")),
                    soft_tail_protect=bool(opts.get("soft_tail_protect", True)),
                )
                bgm_str = str(opts.get("bgm_path") or "").strip()
                bgm_p = Path(bgm_str) if bgm_str and Path(bgm_str).is_file() else None
                master_wav = td / "master.wav"
                master_stats = mix_bgm_and_master_lufs(
                    ff, enh_wav, master_wav,
                    bgm_path=bgm_p,
                    bgm_rel_db=float(opts.get("bgm_rel_db", -18.0)),
                    target_lufs=float(opts.get("target_lufs", -12.0)),
                )
            else:
                master_wav = raw_wav

            # 拼接：前 5 秒原声直录（真实音量）→ 后 5 秒 7 级录音棚母带（40ms 丝滑过渡）
            raw_s = np.stack([raw_s_mono, raw_s_mono], axis=1)
            mst_s, _ = sf.read(str(master_wav), dtype="float32")
            if mst_s.ndim == 1:
                mst_s = np.stack([mst_s, mst_s], axis=1)
            n = min(len(raw_s), len(mst_s))
            raw_s, mst_s = raw_s[:n], mst_s[:n]
            mid = n // 2
            xf = min(int(0.04 * SR), mid // 2)
            ab = np.empty_like(raw_s)
            ab[: mid - xf] = raw_s[: mid - xf]
            w_r = np.linspace(1.0, 0.0, 2 * xf, dtype=np.float32)[:, None]
            ab[mid - xf : mid + xf] = raw_s[mid - xf : mid + xf] * w_r + mst_s[mid - xf : mid + xf] * (1.0 - w_r)
            ab[mid + xf :] = mst_s[mid + xf :]
            sf.write(str(ab_audio), ab, SR, subtype="PCM_24")

        # 3. 画面左右分屏合成（直接从原视频实时读取！左半原片双线性拉齐展示真实原貌，右半走完整真 4K 清晰度+补光+仿色链）
        if progress_cb:
            progress_cb(70, f"正在渲染 {'4K' if use_4k else '1080p'} 左右分屏 10 秒对比样片...")
        overlay_png = td / "ab_overlay.png"
        _render_ab_overlay_png(pw, ph, overlay_png, audio_mode="switch" if meta["has_audio"] else "none")

        preview_opts = dict(opts)
        preview_opts["upscale_4k"] = use_4k
        preview_opts["target_fps"] = target_fps
        preview_opts["light_sharpen"] = True
        right_vfs = build_video_filter_chain(meta, preview_opts, lut_cube_path=lut_path)
        right_vf_str = ",".join(right_vfs)

        half_w = pw // 2
        fc = (
            f"[0:v]fps={target_fps},split=2[orig_in][proc_in];"
            f"[orig_in]scale={pw}:{ph}:flags=bilinear,crop={half_w}:{ph}:0:0[left];"
            f"[proc_in]{right_vf_str},scale={pw}:{ph}:flags=lanczos,crop={half_w}:{ph}:{half_w}:0[right];"
            f"[left][right]hstack=inputs=2[split];"
            f"[split][1:v]overlay=0:0:format=auto,format=yuv420p[vout]"
        )

        out_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ff, "-y", "-v", "error",
            "-ss", f"{start_t:.3f}", "-i", str(video_path),
            "-i", str(overlay_png),
        ]
        if meta["has_audio"] and ab_audio.is_file():
            cmd.extend([
                "-i", str(ab_audio),
                "-t", f"{dur:.3f}",
                "-filter_complex", fc,
                "-map", "[vout]", "-map", "2:a",
                "-c:a", "aac", "-b:a", "256k",
            ])
        else:
            cmd.extend(["-t", f"{dur:.3f}", "-filter_complex", fc, "-map", "[vout]", "-an"])
        cmd.extend(["-c:v", enc_name, *enc_args, "-movflags", "+faststart", str(out_path)])

        r_fin = run_cmd(cmd, timeout=300)
        if r_fin.returncode != 0:
            raise RuntimeError(f"分屏对比渲染失败: {r_fin.stderr}")

    if progress_cb:
        progress_cb(100, "10 秒前后对比样片生成完成！")

    return {
        "ok": True,
        "output_path": str(out_path.resolve()),
        "resolution": f"{pw}x{ph}",
        "encoder": enc_name,
        "preview_start": round(start_t, 2),
        "preview_duration": round(dur, 2),
        "voice_stats": voice_stats,
        "master_stats": master_stats,
        "lut_info": lut_info,
    }


def run_full_polish(
    video_path: Path,
    out_path: Path,
    opts: dict[str, Any],
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """执行完整口播原片本地免费精修（硬件分级画质 + 发图仿色 + 7 级录音棚声音 + 安全去停顿 + 配乐闪避）。"""
    ff, fp = find_ffmpeg_pair()
    if not ff or not fp:
        raise RuntimeError("未找到 FFmpeg/FFprobe，请先安装 FFmpeg")

    meta = probe_media(str(video_path), fp)
    gpu = detect_gpu_info()
    enc_name, enc_args = pick_best_h264_encoder(ff, gpu.get("vendor", ""))

    # 决定目标帧率（默认保留 50/60 或锁 30，避免丢失用户高帧率原片流畅感）
    req_fps = int(opts.get("target_fps") or 0)
    if req_fps <= 0:
        if 48 <= meta["avg_fps"] <= 52:
            req_fps = 50
        elif meta["avg_fps"] >= 55:
            req_fps = 60
        else:
            req_fps = 30
    opts_eff = dict(opts)
    opts_eff["target_fps"] = req_fps

    trim_silences = bool(opts_eff.get("trim_silences", False))
    speed = float(opts_eff.get("speed", 1.0))
    speed = float(np.clip(speed, 0.85, 1.35))

    with tempfile.TemporaryDirectory(prefix="koubo_run_") as tmp:
        td = Path(tmp)

        # 1. 发图仿色 3D LUT（如果用户给了参考图）
        lut_path: Path | None = None
        lut_info = None
        ref_img = str(opts_eff.get("reference_image") or "").strip()
        if ref_img and Path(ref_img).is_file():
            if progress_cb:
                progress_cb(8, "正在按参考图生成皮肤保护 3D LUT 仿色表...")
            lut_path = td / "ref_match.cube"
            lut_info = generate_reference_cube_lut(
                ff, video_path, Path(ref_img), lut_path,
                strength=float(opts_eff.get("color_strength", 0.65)),
                skin_protect=float(opts_eff.get("skin_protect", 0.60)),
            )

        vf_chain = build_video_filter_chain(meta, opts_eff, lut_cube_path=lut_path)

        # 2. 人声提取与 7 级录音棚美化 + 0.000ms 口型对齐
        voice_stats = None
        master_stats = None
        trim_stats = None

        raw_wav = td / "raw_48k.wav"
        enh_wav = td / "enh_48k.wav"
        if meta["has_audio"]:
            if progress_cb:
                progress_cb(18, "正在提取 48kHz 无损音轨...")
            r_ex = run_cmd(
                [ff, "-y", "-v", "error", "-i", str(video_path), "-vn", "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s24le", str(raw_wav)],
                timeout=120,
            )
            if r_ex.returncode != 0:
                raise RuntimeError(f"音频提取失败: {r_ex.stderr}")

            if opts_eff.get("studio_voice", True):
                if progress_cb:
                    progress_cb(30, "正在运行 7 级录音棚人声美化 + 轻尾字托底 + 0.000ms 口型锁...")
                voice_stats = enhance_vocal_wav(
                    raw_wav, enh_wav,
                    enable_dereverb=bool(opts_eff.get("enable_dereverb", True)),
                    denoise_strength=float(opts_eff.get("denoise_strength", 0.62)),
                    warmth=str(opts_eff.get("voice_warmth", "broadcast")),
                    soft_tail_protect=bool(opts_eff.get("soft_tail_protect", True)),
                )
            else:
                shutil.copy2(raw_wav, enh_wav)

        # 3. 视频渲染（分「直接全片渲染」与「语义指定保留区间 / 安全清停顿 / 微提速零漂移切片渲染」）
        video_only = td / "video_polished.mp4"
        spliced_vocal = td / "vocal_final_pre_bgm.wav"

        keep_ranges_raw = opts_eff.get("keep_ranges") or []
        parsed_keep_frames: list[tuple[int, int]] = []
        if keep_ranges_raw:
            total_f = max(2, int(round(meta["duration_sec"] * req_fps)))
            for pair in keep_ranges_raw:
                s_t, e_t = float(pair[0]), float(pair[1])
                f0 = max(0, int(math.floor(s_t * req_fps)))
                f1 = min(total_f, int(math.ceil(e_t * req_fps)))
                if f1 - f0 >= 2:
                    parsed_keep_frames.append((f0, f1))

        if meta["has_audio"] and (keep_ranges_raw or trim_silences or abs(speed - 1.0) > 0.005):
            v_arr, _ = sf.read(str(enh_wav), dtype="float32")
            if v_arr.ndim > 1:
                v_arr = v_arr.mean(axis=1)
            if keep_ranges_raw:
                if progress_cb:
                    progress_cb(42, f"正在对语义精剪清单（{len(keep_ranges_raw)} 段）执行 5ms 句间连贯对齐与冷场收紧...")
                if opts_eff.get("tighten_continuity", True):
                    segments = refine_keep_ranges_continuous(
                        v_arr,
                        [(float(p[0]), float(p[1])) for p in keep_ranges_raw],
                        sr=SR,
                        fps=float(req_fps),
                    )
                else:
                    segments = parsed_keep_frames
            elif trim_silences:
                if progress_cb:
                    progress_cb(42, "正在扫描句间冷场并执行 5ms 轻尾字护航 + 65ms 丝滑连贯收紧...")
                segments = detect_speech_segments(
                    v_arr, sr=SR, fps=float(req_fps),
                    silence_db=float(opts_eff.get("silence_db", -42.5)),
                    min_silence_sec=float(opts_eff.get("min_silence_sec", 0.30)),
                    head_pad_sec=0.025,
                    tail_pad_sec=0.042,
                )
            else:
                total_f = max(2, int(round(len(v_arr) / float(SR) * req_fps)))
                segments = [(0, total_f)]

            trim_stats = _apply_speed_and_trim_audio_video(
                ff, video_path, enh_wav, segments, req_fps, speed,
                vf_chain, enc_name, enc_args, video_only, spliced_vocal, td, progress_cb=progress_cb,
            )
        else:
            if progress_cb:
                progress_cb(50, f"正在使用 {enc_name} 硬件加速渲染高清优化画面...")
            r_vid = run_cmd(
                [
                    ff, "-y", "-v", "error",
                    "-i", str(video_path),
                    "-vf", ",".join(vf_chain),
                    "-r", str(req_fps),
                    "-an", "-c:v", enc_name, *enc_args,
                    str(video_only),
                ],
                timeout=1800,
            )
            if r_vid.returncode != 0:
                raise RuntimeError(f"视频画质渲染失败: {r_vid.stderr}")
            if meta["has_audio"]:
                shutil.copy2(enh_wav, spliced_vocal)

        # 4. 自动配乐智能闪避 + LUFS 砖墙终混 + 无损封装成片
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if meta["has_audio"]:
            if progress_cb:
                progress_cb(85, "正在混入自动配乐闪避并锁定短视频 LUFS 响度母带...")
            bgm_str = str(opts_eff.get("bgm_path") or "").strip()
            bgm_p = Path(bgm_str) if bgm_str and Path(bgm_str).is_file() else None
            master_wav = td / "master_48k.wav"
            master_stats = mix_bgm_and_master_lufs(
                ff, spliced_vocal, master_wav,
                bgm_path=bgm_p,
                bgm_rel_db=float(opts_eff.get("bgm_rel_db", -18.0)),
                target_lufs=float(opts_eff.get("target_lufs", -12.0)),
            )
            if progress_cb:
                progress_cb(94, "正在无损封装最终成片...")
            r_mux = run_cmd(
                [
                    ff, "-y", "-v", "error",
                    "-i", str(video_only), "-i", str(master_wav),
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                    "-shortest", "-movflags", "+faststart",
                    str(out_path),
                ],
                timeout=300,
            )
            if r_mux.returncode != 0:
                raise RuntimeError(f"成片封装失败: {r_mux.stderr}")
        else:
            shutil.copy2(video_only, out_path)

    out_meta = probe_media(str(out_path), fp)
    if progress_cb:
        progress_cb(100, "全部精修完成！")

    return {
        "ok": True,
        "output_path": str(out_path.resolve()),
        "encoder": enc_name,
        "input_meta": meta,
        "output_meta": out_meta,
        "voice_stats": voice_stats,
        "master_stats": master_stats,
        "trim_stats": trim_stats,
        "lut_info": lut_info,
    }
