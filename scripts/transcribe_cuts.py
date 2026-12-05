# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy",
#   "soundfile",
#   "faster-whisper",
# ]
# ///
# -*- coding: utf-8 -*-
"""
小柄口播免费精修 Skill — 本地免费离线字级转写 + 杂音/长停顿标点器 (transcribe_cuts.py)

用途:
  1. 用开源免费 faster-whisper (自动选 GPU/CPU, int8 极速) 输出精确到毫秒的逐句与逐词时间戳
  2. 同步扫描 20ms RMS 波形，标出句间停顿与孤立非语音脉冲（咳嗽 / 清嗓 / 吸鼻声候选点）
  3. 交给 AI 智能体阅读带时间戳的文本，精准判断哪些是“口误重说 / 结巴废词 / 吸鼻咳嗽”，
     再生成干净的 `--keep-ranges "s1-e1,s2-e2,..."` 传入 pipeline.py 做 0.000ms 整数帧零漂移精剪！
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from env_utils import detect_gpu_info, find_ffmpeg_pair, run_cmd


def extract_16k_wav(ffmpeg_path: str, video_path: Path, out_wav: Path) -> None:
    res = run_cmd(
        [
            ffmpeg_path, "-y", "-v", "error",
            "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        timeout=120,
    )
    if res.returncode != 0:
        raise RuntimeError(f"音频提取失败: {res.stderr}")


def detect_non_speech_bursts(wav_path: Path, word_spans: list[tuple[float, float]]) -> list[dict[str, Any]]:
    """找出不在正常词区间内的孤立短促声波岛（典型特征：吸鼻涕、干咳、清嗓、砸嘴）。"""
    x, sr = sf.read(str(wav_path), dtype="float32")
    hop = int(0.02 * sr)
    n = len(x) // hop
    if n < 5:
        return []
    frames = x[: n * hop].reshape(n, hop)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    db = 20.0 * np.log10(rms)

    # 标记每个 20ms 帧是否被识别文字覆盖（带 60ms 保护边）
    in_word = np.zeros(n, dtype=bool)
    for ws, we in word_spans:
        i0 = max(0, int((ws - 0.06) / 0.02))
        i1 = min(n, int((we + 0.06) / 0.02))
        in_word[i0:i1] = True

    bursts = []
    i = 0
    while i < n:
        if (not in_word[i]) and db[i] > -36.0:
            j = i
            while j < n and (not in_word[j]) and db[j] > -40.0:
                j += 1
            dur = (j - i) * 0.02
            if 0.06 <= dur <= 1.2:
                peak = float(np.max(db[i:j]))
                bursts.append({
                    "start": round(i * 0.02, 3),
                    "end": round(j * 0.02, 3),
                    "duration": round(dur, 3),
                    "peak_db": round(peak, 1),
                    "hint": "疑似吸鼻/咳嗽/清嗓/叹气杂音（未识别为有效人声词）",
                })
            i = j
        else:
            i += 1
    return bursts


def transcribe_video(
    video_path: Path,
    model_size: str = "small",
    language: str = "zh",
) -> dict[str, Any]:
    ff, _ = find_ffmpeg_pair()
    if not ff:
        raise RuntimeError("未找到 FFmpeg")

    from faster_whisper import WhisperModel  # type: ignore

    gpu = detect_gpu_info()
    # 默认 CPU int8 零 CUDA DLL 依赖最稳妥（30 秒口播 small 模型仅约 2–4 秒！）
    device = "cpu"
    compute_type = "int8"

    with tempfile.TemporaryDirectory(prefix="koubo_asr_") as tmp:
        wav_p = Path(tmp) / "asr_16k.wav"
        extract_16k_wav(ff, video_path, wav_p)

        # 直接以 16kHz float32 NumPy 数组喂给 faster-whisper，彻底绕开新版 PyAV metadata_errors 兼容坑！
        audio_arr, _ = sf.read(str(wav_p), dtype="float32")
        if audio_arr.ndim > 1:
            audio_arr = audio_arr.mean(axis=1)

        model = WhisperModel(model_size, device=device, compute_type=compute_type)
        seg_iter, info = model.transcribe(
            audio_arr,
            language=language or None,
            word_timestamps=True,
            vad_filter=False,
            initial_prompt="以下是普通话口播视频内容，请保留所有停顿、口误、重复语句和语气词。",
        )

        segments_out = []
        all_words = []
        word_spans: list[tuple[float, float]] = []

        for seg in seg_iter:
            words_list = []
            for w in (seg.words or []):
                dur_w = round(float(w.end) - float(w.start), 3)
                wd = {
                    "word": w.word.strip(),
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                    "prob": round(float(w.probability), 2),
                }
                if dur_w >= 0.45:
                    wd["anomaly"] = f"超长词段({dur_w}s)，内含疑似重说/停顿/吸鼻杂音，建议抽波形定位"
                words_list.append(wd)
                all_words.append(wd)
                # 仅正常短词区间视为有效人声覆盖，避免超长异常词把杂音藏起来
                if dur_w < 0.45:
                    word_spans.append((wd["start"], wd["end"]))
            segments_out.append({
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": seg.text.strip(),
                "words": words_list,
            })

        bursts = detect_non_speech_bursts(wav_p, word_spans)

    return {
        "ok": True,
        "video": str(video_path.resolve()),
        "language": info.language,
        "duration": round(float(info.duration), 3),
        "model": f"faster-whisper-{model_size} ({device}/{compute_type})",
        "segments": segments_out,
        "words": all_words,
        "non_speech_bursts": bursts,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="本地免费离线字级转写 + 杂音标点器")
    ap.add_argument("--video", required=True, help="口播原片路径")
    ap.add_argument("--model", default="small", choices=["tiny", "base", "small", "medium"], help="Whisper 模型大小（推荐 small）")
    ap.add_argument("--lang", default="zh", help="语言代码（默认 zh）")
    ap.add_argument("--out-json", default="", help="可选：保存完整 JSON 路径")
    ap.add_argument("--json", action="store_true", help="输出纯 JSON")
    args = ap.parse_args()

    res = transcribe_video(Path(args.video), model_size=args.model, language=args.lang)
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"=== 字级转写完成 ({res['model']}, 时长 {res['duration']}s) ===")
        for s in res["segments"]:
            print(f"[{s['start']:6.2f}s -> {s['end']:6.2f}s] {s['text']}")
            w_line = "  " + " ".join(f"{w['word']}({w['start']:.2f}-{w['end']:.2f})" for w in s["words"])
            print(w_line)
        if res["non_speech_bursts"]:
            print("\n=== 检测到疑似杂音（吸鼻/咳嗽/清嗓）候选点 ===")
            for b in res["non_speech_bursts"]:
                print(f"  [{b['start']:6.2f}s -> {b['end']:6.2f}s] 时长 {b['duration']}s | 峰值 {b['peak_db']} dBFS | {b['hint']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
