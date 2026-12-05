# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy",
#   "scipy",
#   "soundfile",
#   "pillow",
# ]
# ///
# -*- coding: utf-8 -*-
"""
小柄口播免费精修 Skill — 硬件环境 + 口播原片双体检引擎 (doctor.py)

用法:
  uv run scripts/doctor.py
  uv run scripts/doctor.py --video /path/to/raw.mp4 --json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from env_utils import (
    IS_MACOS,
    IS_WINDOWS,
    detect_gpu_info,
    detect_nvidia_broadcast,
    detect_optional_tools,
    detect_video_encoders,
    find_ffmpeg_pair,
    pick_best_h264_encoder,
    probe_media,
    run_cmd,
)


def classify_hardware_tier(gpu: dict[str, Any], nv_bc: dict[str, Any]) -> dict[str, Any]:
    if IS_WINDOWS and gpu.get("is_rtx"):
        return {
            "tier": "Tier S",
            "title": "满血 RTX 独立显卡档",
            "score": 100 if nv_bc.get("mcp_supported") else 92,
            "summary": (
                "你的电脑带独立 NVIDIA RTX 显卡，几乎可以 100% 跑满全部免费本地优化能力！"
                + (
                    "已检测到 NVIDIA Broadcast 2.3+，可直接离线运行眼神矫正、虚拟补光与 RTX VSR 4K 超分。"
                    if nv_bc.get("mcp_supported")
                    else "建议免费安装/升级 NVIDIA Broadcast 2.3+ 以解锁本地离线眼神矫正、虚拟补光与 RTX VSR 超分；未装前也能跑通全套 7 级录音棚声音 + FFmpeg 4K 锐化调色。"
                )
            ),
        }
    if IS_MACOS and gpu.get("is_apple_silicon"):
        return {
            "tier": "Tier A",
            "title": "Apple Silicon 苹果芯片档",
            "score": 88,
            "summary": (
                "你的 Mac 具备 VideoToolbox 硬件编码和强悍统一内存：全套 7 级录音棚声音、轻尾字保护、"
                "0.000ms 锁口型、智能去停顿、自动配乐、发图仿色与 4K 清晰度增强全部流畅免费本地跑！"
                "仅「离线眼神矫正」因强依赖 RTX 显卡，会自动提供防飘眼提词器平替建议。"
            ),
        }
    if gpu.get("vendor") in ("nvidia", "amd", "intel") and any(
        k in gpu.get("name", "").lower() for k in ("gtx", "radeon rx", "arc", "quadro")
    ):
        return {
            "tier": "Tier B",
            "title": "普通独立显卡档",
            "score": 80,
            "summary": (
                "全套 7 级录音棚声音母带、0ms 锁口型、清停顿、发图仿色、补光调色与 CAS 电影级 4K 清晰度升级全部高速可用！"
                "离线眼神矫正自动切换防飘眼拍摄建议，不硬上容易穿帮的假模型。"
            ),
        }
    return {
        "tier": "Tier C",
        "title": "轻薄本 / 核显通用档",
        "score": 72,
        "summary": (
            "无需独显！全套 7 级录音棚人声美化、去回音、轻尾字保护、智能去停顿、自动配乐闪避、"
            "去黄补光调色与发图仿色均可 100% 免费流畅本地运行！4K 升清自动采用高速 CAS 电影级锐化平替，拒绝电脑风扇起飞卡死。"
        ),
    }


def build_capability_matrix(
    tier_info: dict[str, Any],
    gpu: dict[str, Any],
    nv_bc: dict[str, Any],
    ffmpeg_ok: bool,
    opt_tools: dict[str, Any],
) -> list[dict[str, Any]]:
    is_rtx = bool(IS_WINDOWS and gpu.get("is_rtx"))
    has_bc = bool(nv_bc.get("mcp_supported"))

    return [
        # --- 第一区：口播基础精剪 ---
        {
            "group": "口播基础精剪",
            "id": "smart_trim",
            "name": "气口 / 咳嗽 / 长停顿自动清理（含轻尾字保护）",
            "status": "native" if ffmpeg_ok else "missing_dep",
            "engine": "全波形 RMS 扫描 (-44dB 阈值 + 140ms 尾韵留白) + 整数帧无痕拼接",
            "fallback": "缺少 FFmpeg 时无法剪辑，请按下方指南免费安装 FFmpeg",
        },
        {
            "group": "口播基础精剪",
            "id": "lip_sync_lock",
            "name": "0.000ms FFT 零延迟口型强制回锁",
            "status": "native",
            "engine": "SciPy FFT 互相关采样对齐 + 整数帧音画同步锁",
            "fallback": "全平台原生满血可用",
        },
        {
            "group": "口播基础精剪",
            "id": "pace_speed",
            "name": "保音高自然微提速（如 1.08× / 1.10×，配乐保持原速）",
            "status": "native" if ffmpeg_ok else "missing_dep",
            "engine": "WSOLA 保音高变速 + 整数帧量化（零累计漂移）",
            "fallback": "全平台原生满血可用",
        },
        # --- 第二区：画面质感全面升级 ---
        {
            "group": "画面质感升级",
            "id": "upscale_4k",
            "name": "清晰度升级 / 4K 增强（含防已美颜过塑保护）",
            "status": "native" if (has_bc and is_rtx) else ("alt_ready" if ffmpeg_ok else "missing_dep"),
            "engine": (
                "NVIDIA Broadcast RTX VSR 4K 超分（满血）"
                if (has_bc and is_rtx)
                else (
                    "Real-ESRGAN NCNN Vulkan 超分"
                    if opt_tools.get("realesrgan_ncnn")
                    else "FFmpeg Lanczos 4K + CAS 对比度自适应电影锐化（高速平替）"
                )
            ),
            "fallback": "非 RTX 电脑默认使用高速 CAS 电影锐化 + Lanczos 4K，1 分钟视频几十秒出片，避免纯 CPU 超分卡死；支持开启「已美颜防过塑」保护原生肤质。",
        },
        {
            "group": "画面质感升级",
            "id": "fps_normalize",
            "name": "帧率统一（治手机 VFR 音画错位）& 帧率提升",
            "status": "native" if ffmpeg_ok else "missing_dep",
            "engine": (
                "CFR 标准锁帧 (30/50/60fps) + RIFE AI 丝滑补帧"
                if opt_tools.get("rife_ncnn")
                else "FFmpeg CFR 标准稳帧 / 帧率转换（全平台秒跑）"
            ),
            "fallback": "如需 30→60fps AI 补帧且带独显，可免费放入开源 rife-ncnn-vulkan 自动启用。",
        },
        {
            "group": "画面质感升级",
            "id": "lighting",
            "name": "智能画面补光 & 面部提亮聚光",
            "status": "native" if (has_bc and is_rtx) else ("alt_ready" if ffmpeg_ok else "missing_dep"),
            "engine": (
                "NVIDIA Broadcast 虚拟主光 (Virtual Key Light)"
                if (has_bc and is_rtx)
                else "FFmpeg 影调曲线暗部提拉 + 肤色中性白平衡 + 柔和聚光暗角（全平台平替）"
            ),
            "fallback": "非 RTX 电脑用影调提亮 + 暗角聚焦模拟柔光箱，不磨皮不假面。",
        },
        {
            "group": "画面质感升级",
            "id": "eye_contact",
            "name": "眼神矫正（解决瞟提词器不看镜头）",
            "status": "native" if (has_bc and is_rtx) else "hardware_limited",
            "engine": (
                "NVIDIA Broadcast 2.3+ 离线眼神矫正 (Eye Contact)"
                if (has_bc and is_rtx)
                else "需要 Windows + NVIDIA RTX 显卡"
            ),
            "fallback": (
                "你有 RTX 显卡！免费安装/升级 NVIDIA Broadcast 2.3+ 即可解锁本地离线眼神矫正。"
                if is_rtx and not has_bc
                else "Mac / 非 RTX 暂无不鬼畜的免费离线眼神模型；强烈建议拍摄时将提词器窗口贴近镜头正下方并缩窄字宽，从源头消除飘眼。"
            ),
        },
        {
            "group": "画面质感升级",
            "id": "color_ref",
            "name": "⭐ 发图仿色（丢一张参考图自动配灯光与色调）& 风格预设",
            "status": "native" if ffmpeg_ok else "missing_dep",
            "engine": "CIE-LAB 肤色保护色彩迁移 + 自动生成 33³ 标准 .cube 3D LUT + FFmpeg 硬件渲染",
            "fallback": "全平台 100% 免费本地秒跑！支持任意参考图仿色及 5 套内置口播调色预设。",
        },
        # --- 第三区：录音棚级声音母带 ---
        {
            "group": "录音棚声音母带",
            "id": "studio_voice",
            "name": "⭐ 7 级录音棚人声美化（降噪 / 去卧室回音 / 去喷麦口水音 / 暖感 EQ）",
            "status": "native",
            "engine": "去喷麦 + 口水音修复 + WPE 盲去混响 + 自适应降噪 + 去齿音 + Pedalboard 广播棚 EQ/双级压缩",
            "fallback": "全平台 100% 满血可用，不挑显卡，普通手机麦/耳机麦立刻脱胎换骨！",
        },
        {
            "group": "录音棚声音母带",
            "id": "soft_tail",
            "name": "轻尾字防吞字响度托底",
            "status": "native",
            "engine": "Soft-Tail Upward Leveler (-41 ~ -16 dBFS 平滑柔和托升最高 +4.5 dB)",
            "fallback": "全平台原生满血可用，彻底告别每句最后一个字变虚听不清。",
        },
        {
            "group": "录音棚声音母带",
            "id": "auto_bgm_lufs",
            "name": "自动配乐智能闪避 + 短视频高响度砖墙母带",
            "status": "native" if ffmpeg_ok else "missing_dep",
            "engine": "说话自动压低 BGM (-17 dB) + 停顿平滑抬起 + 4× 超采样砖墙限幅 (-12 / -14 LUFS)",
            "fallback": "全平台原生满血可用，导入任意 MP3/WAV 配乐一键混音。",
        },
        # --- 第四区：预览与交互 ---
        {
            "group": "预览与效率",
            "id": "ab_preview",
            "name": "⭐ 10 秒左右分屏「处理前 vs 处理后」对比样片预览",
            "status": "native" if ffmpeg_ok else "missing_dep",
            "engine": "自动截取黄金口播段渲染左右分屏 + 音频对比样片（十几秒出结果，满意再导全片）",
            "fallback": "全平台原生可用，也适合直接拿来做爆款对比演示。",
        },
    ]


def analyze_video_diagnostics(video_path: str, ffmpeg_path: str, ffprobe_path: str) -> dict[str, Any]:
    """深度体检口播原片：分辨率/帧率/VFR、亮度与暖黄偏色、音量底噪/混响风险、长停顿数。"""
    meta = probe_media(video_path, ffprobe_path)
    issues: list[str] = []
    recommendations: dict[str, Any] = {
        "upscale_4k": not meta["is_4k"],
        "target_fps": 30 if meta["is_vfr"] else (50 if 48 <= meta["avg_fps"] <= 52 else (60 if meta["avg_fps"] >= 55 else 30)),
        "lighting_mode": "auto",
        "color_preset": "natural_clean",
        "beauty_protect": False,
        "studio_voice": True,
        "soft_tail_protect": True,
        "trim_silences": False,
        "speed": 1.0,
        "target_lufs": -12.0,
    }

    if not meta["is_4k"]:
        issues.append(f"原片分辨率为 {meta['width']}×{meta['height']}（非 4K），建议开启「清晰度升级 / 4K 增强」。")
    if meta["is_vfr"]:
        issues.append(f"检测到手机可变帧率 VFR（avg={meta['avg_fps']} / r={meta['r_fps']}），强烈建议锁定标准帧率防止音画越剪越歪。")
    elif meta["avg_fps"] > 31:
        issues.append(f"原片为高帧率 {meta['avg_fps']}fps，支持保留高帧率流畅导出或统一成电影感 30fps。")

    visual_metrics: dict[str, Any] = {}
    audio_metrics: dict[str, Any] = {}

    with tempfile.TemporaryDirectory(prefix="koubo_diag_") as tmp:
        tmp_dir = Path(tmp)
        # 1. 抽 3 帧检测画面亮度、对比度与暖黄/偏青色温
        dur = max(1.0, meta["duration_sec"])
        sample_ts = [dur * 0.2, dur * 0.5, dur * 0.8]
        lumas, warm_biases, saturations = [], [], []
        try:
            from PIL import Image
            for idx, t in enumerate(sample_ts):
                img_p = tmp_dir / f"f{idx}.jpg"
                run_cmd([ffmpeg_path, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", video_path, "-frames:v", "1", "-vf", "scale=480:-2", str(img_p)], timeout=12)
                if img_p.is_file():
                    arr = np.asarray(Image.open(img_p).convert("RGB"), dtype=np.float32)
                    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
                    luma = 0.299 * r + 0.587 * g + 0.114 * b
                    lumas.append(float(np.mean(luma)))
                    warm_biases.append(float(np.mean(r - b)))
                    mx = np.maximum(np.maximum(r, g), b)
                    mn = np.minimum(np.minimum(r, g), b)
                    saturations.append(float(np.mean((mx - mn) / (mx + 1e-5))))
            if lumas:
                avg_luma = round(float(np.mean(lumas)), 1)
                avg_warm = round(float(np.mean(warm_biases)), 1)
                avg_sat = round(float(np.mean(saturations)), 3)
                visual_metrics = {
                    "avg_brightness_255": avg_luma,
                    "warm_bias_r_minus_b": avg_warm,
                    "avg_saturation": avg_sat,
                }
                if avg_luma < 95:
                    issues.append(f"画面整体偏暗（平均亮度 {avg_luma}/255），建议开启「智能补光」提亮面部与暗部。")
                    recommendations["lighting_mode"] = "medium"
                elif avg_luma > 185:
                    issues.append(f"画面整体偏亮（平均亮度 {avg_luma}/255），建议关闭强补光，改用中性微调色防止过曝。")
                    recommendations["lighting_mode"] = "off"
                else:
                    recommendations["lighting_mode"] = "light"
                if avg_warm > 18:
                    issues.append(f"画面明显偏暖黄（R-B 色偏 +{avg_warm}），建议开启「自然通透去黄」白平衡校正。")
                    recommendations["color_preset"] = "natural_clean"
                elif avg_warm < -14:
                    issues.append(f"画面略偏冷青（R-B 色偏 {avg_warm}），建议微暖肤色还原气色。")
                    recommendations["color_preset"] = "warm_skin"
        except Exception:
            pass

        # 2. 抽前 60 秒 16k 单声道 WAV 检测音频响度、底噪、轻尾字与长停顿数量
        if meta["has_audio"]:
            wav_p = tmp_dir / "diag.wav"
            try:
                import soundfile as sf
                run_cmd(
                    [
                        ffmpeg_path, "-y", "-v", "error",
                        "-i", video_path, "-t", "60",
                        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_p),
                    ],
                    timeout=15,
                )
                if wav_p.is_file():
                    x, sr = sf.read(str(wav_p), dtype="float32")
                    hop = int(0.02 * sr)
                    n_frames = len(x) // hop
                    if n_frames > 10:
                        frames = x[: n_frames * hop].reshape(n_frames, hop)
                        rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
                        db = 20.0 * np.log10(rms)
                        noise_floor = round(float(np.percentile(db, 10)), 1)
                        speech_level = round(float(np.percentile(db, 85)), 1)
                        peak_db = round(float(20.0 * np.log10(np.max(np.abs(x)) + 1e-12)), 1)
                        snr_est = round(speech_level - noise_floor, 1)

                        # 统计 >=0.45s 的静音段数量
                        silent = db < -42.0
                        long_pauses = 0
                        run_len = 0
                        for flag in silent:
                            if flag:
                                run_len += 1
                            else:
                                if run_len >= 23:  # 23 * 20ms = 460ms
                                    long_pauses += 1
                                run_len = 0

                        audio_metrics = {
                            "noise_floor_dbfs": noise_floor,
                            "speech_level_dbfs": speech_level,
                            "peak_dbfs": peak_db,
                            "estimated_snr_db": snr_est,
                            "long_pauses_first_60s": long_pauses,
                        }
                        if noise_floor > -48.0:
                            issues.append(f"环境底噪偏高（约 {noise_floor} dBFS），强烈建议开启「7 级录音棚去噪 + 去混响」。")
                        if speech_level < -22.0:
                            issues.append(f"原声人声偏小（约 {speech_level} dBFS），建议开启「广播棚压缩 + 短视频 -12 LUFS 响度母带 + 轻尾字托底」。")
                        if long_pauses >= 3:
                            issues.append(f"前 60 秒检测到 {long_pauses} 处明显长停顿/冷场，建议开启「智能清理长停顿（带轻尾字保护）」让口播更干练。")
                            recommendations["trim_silences"] = True
            except Exception:
                pass
        else:
            issues.append("未检测到音轨，仅可进行画面优化。")
            recommendations["studio_voice"] = False

    if not issues:
        issues.append("原片基础底子不错！可直接开启「录音棚质感润色 + 电影级调色/仿色 + 4K 清晰度微提」拉满高级感。")

    return {
        "meta": meta,
        "visual_metrics": visual_metrics,
        "audio_metrics": audio_metrics,
        "issues": issues,
        "recommendations": recommendations,
    }


def run_doctor(video_path: str | None = None) -> dict[str, Any]:
    ff, fp = find_ffmpeg_pair()
    gpu = detect_gpu_info()
    nv_bc = detect_nvidia_broadcast()
    opt_tools = detect_optional_tools()
    encoders = detect_video_encoders(ff)
    best_enc, _ = pick_best_h264_encoder(ff, gpu.get("vendor", ""))
    tier = classify_hardware_tier(gpu, nv_bc)
    capabilities = build_capability_matrix(tier, gpu, nv_bc, bool(ff), opt_tools)

    report: dict[str, Any] = {
        "ok": True,
        "system": {
            "os": platform.system(),
            "os_release": platform.release(),
            "arch": platform.machine(),
            "cpu_count": os.cpu_count() or 1,
            "python_version": platform.python_version(),
        },
        "gpu": gpu,
        "nvidia_broadcast": nv_bc,
        "ffmpeg": {
            "installed": bool(ff),
            "ffmpeg_path": ff or "",
            "ffprobe_path": fp or "",
            "available_encoders": encoders,
            "recommended_encoder": best_enc,
        },
        "optional_tools": opt_tools,
        "tier": tier,
        "capabilities": capabilities,
        "video_diagnosis": None,
    }

    if video_path:
        if not ff or not fp:
            report["video_diagnosis"] = {"error": "未找到 FFmpeg/FFprobe，无法体检视频素材"}
        else:
            report["video_diagnosis"] = analyze_video_diagnostics(video_path, ff, fp)

    return report


def print_human_report(rep: dict[str, Any]) -> None:
    t = rep["tier"]
    s = rep["system"]
    g = rep["gpu"]
    ff = rep["ffmpeg"]
    bc = rep["nvidia_broadcast"]

    print("=" * 68)
    print(f"  小柄口播免费精修 Skill · 电脑与素材双体检报告")
    print("=" * 68)
    print(f"电脑档位  : [{t['tier']}] {t['title']} (适配分 {t['score']}/100)")
    print(f"系统环境  : {s['os']} {s['os_release']} ({s['arch']}) | CPU {s['cpu_count']} 核 | Python {s['python_version']}")
    print(f"显卡设备  : {g['name']} (厂商: {g['vendor']} | 显存/统一内存: {g['vram_gb']} GB | RTX: {'是' if g['is_rtx'] else '否'})")
    print(f"FFmpeg    : {'已就绪 -> ' + ff['ffmpeg_path'] if ff['installed'] else '未检测到（需免费安装）'}")
    print(f"硬件编码  : 推荐 {ff['recommended_encoder']} (可用: {', '.join(ff['available_encoders']) or '无'})")
    print(f"NV Broadcast: {bc['note']}")
    print("-" * 68)
    print(f"体检总结  : {t['summary']}")
    print("-" * 68)
    print("你的电脑可免费开启的功能清单:")
    icon_map = {"native": "[满血可用]", "alt_ready": "[平替可用]", "hardware_limited": "[硬件受限]", "missing_dep": "[缺FFmpeg]"}
    for cap in rep["capabilities"]:
        print(f"  {icon_map.get(cap['status'], '[?]')} [{cap['group']}] {cap['name']}")
        print(f"      当前方案: {cap['engine']}")
        if cap["status"] != "native":
            print(f"      平替建议: {cap['fallback']}")
    if rep.get("video_diagnosis"):
        vd = rep["video_diagnosis"]
        print("-" * 68)
        if "error" in vd:
            print(f"素材体检失败: {vd['error']}")
        else:
            m = vd["meta"]
            print(f"原片规格  : {m['filename']} | {m['width']}×{m['height']} | {m['avg_fps']}fps ({'VFR可变帧率!' if m['is_vfr'] else 'CFR稳帧'}) | {m['duration_sec']}s | {m['size_mb']}MB")
            if vd.get("visual_metrics"):
                vm = vd["visual_metrics"]
                print(f"画面指标  : 平均亮度 {vm['avg_brightness_255']}/255 | 色温偏暖 {vm['warm_bias_r_minus_b']:+.1f} | 饱和度 {vm['avg_saturation']}")
            if vd.get("audio_metrics"):
                am = vd["audio_metrics"]
                print(f"声音指标  : 人声 {am['speech_level_dbfs']} dBFS | 底噪 {am['noise_floor_dbfs']} dBFS | 信噪比 {am['estimated_snr_db']} dB | 前60秒长停顿 {am['long_pauses_first_60s']} 处")
            print("AI 诊断建议:")
            for item in vd["issues"]:
                print(f"  • {item}")
    print("=" * 68)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="小柄口播免费精修 Skill — 硬件与素材双体检引擎")
    ap.add_argument("--video", default=None, help="可选：待诊断的口播原视频路径")
    ap.add_argument("--json", action="store_true", help="输出纯 JSON 供 Agent 或工作台调用")
    args = ap.parse_args()

    result = run_doctor(args.video)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_human_report(result)
