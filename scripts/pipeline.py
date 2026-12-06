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
小柄口播免费精修 Skill — 统一命令行总入口 (pipeline.py)
供任意 AI 智能体 (Antigravity / Codex / Claude Code / Cursor 及主流国产智能体) 一条命令调用！

示例:
  uv run scripts/pipeline.py doctor --video raw.mp4
  uv run scripts/pipeline.py presets
  uv run scripts/pipeline.py preview-ab --video raw.mp4 --out preview_ab.mp4 --color-preset natural_clean --lighting medium
  uv run scripts/pipeline.py run --video raw.mp4 --out polished_4k.mp4 --upscale-4k --lighting medium --ref-image style.jpg --bgm bgm.mp3
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from doctor import print_human_report, run_doctor
from video_polish import COLOR_PRESETS, LIGHTING_MODES, render_ab_preview, run_full_polish


def _add_polish_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--video", required=True, help="待优化的口播原片路径")
    p.add_argument("--out", required=True, help="输出成片路径 (.mp4)")
    p.add_argument("--upscale-4k", action="store_true", help="开启 4K 清晰度升级")
    p.add_argument("--target-fps", type=int, default=0, help="目标帧率 (0=智能保持, 可设 30/50/60)")
    p.add_argument("--lighting", default="light", choices=list(LIGHTING_MODES.keys()), help="智能画面补光档位")
    p.add_argument("--color-preset", default="natural_clean", choices=list(COLOR_PRESETS.keys()), help="内置电影调色预设")
    p.add_argument("--ref-image", default="", help="可选：发图仿色参考图路径 (.jpg/.png)，启用后覆盖通用预设")
    p.add_argument("--color-strength", type=float, default=0.65, help="发图仿色强度 (0.0~1.0)")
    p.add_argument("--beauty-protect", action="store_true", help="原片已自带相机美颜，开启防二次磨皮过塑保护")
    p.add_argument("--no-studio-voice", action="store_true", help="关闭 7 级录音棚人声美化")
    p.add_argument("--no-dereverb", action="store_true", help="关闭 WPE 盲去混响")
    p.add_argument("--denoise-strength", type=float, default=0.62, help="自适应降噪强度 (0.0~0.85)")
    p.add_argument("--voice-warmth", default="broadcast", choices=["broadcast", "podcast_warm", "crisp_clean"], help="人声 EQ 质感预设")
    p.add_argument("--no-soft-tail", action="store_true", help="关闭轻尾字防吞字托底")
    p.add_argument("--trim-silences", action="store_true", help="开启自动清理长停顿（v1.2.0 5ms声学吸附 + 65ms自然气口 + 24ms交叉淡化，防吞轻尾字且句间丝滑连贯）")
    p.add_argument("--keep-ranges", default="", help="可选：AI 语义精剪后的保留时间段列表，如 '6.20-26.40,27.30-33.40'（自动删除口误重说/吸鼻/废词并自动优化句间连贯）")
    p.add_argument("--no-continuity-tighten", action="store_true", help="关闭 --keep-ranges 自动句间微停顿收紧（仅在需保留纯原生停顿时使用）")
    p.add_argument("--speed", type=float, default=1.0, help="保音高微提速倍率 (1.0=原速, 常用 1.08 或 1.10)")
    p.add_argument("--bgm", default="", help="可选：免版税背景音乐路径 (.mp3/.wav)，自动说话闪避")
    p.add_argument("--bgm-db", type=float, default=-18.0, help="配乐相对人声响度 dB (默认 -18.0)")
    p.add_argument("--target-lufs", type=float, default=-12.0, help="最终成片响度 LUFS (抖音/小红书推荐 -12, B站/YouTube推荐 -14)")
    p.add_argument("--json", action="store_true", help="输出纯 JSON")


def _parse_keep_ranges(raw: str) -> list[tuple[float, float]]:
    out = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part or "-" not in part:
            continue
        a, b = part.split("-", 1)
        out.append((float(a.strip()), float(b.strip())))
    return out


def _opts_from_args(args: argparse.Namespace) -> dict:
    return {
        "upscale_4k": bool(args.upscale_4k),
        "target_fps": int(args.target_fps),
        "lighting_mode": args.lighting,
        "color_preset": args.color_preset,
        "reference_image": args.ref_image,
        "color_strength": float(args.color_strength),
        "beauty_protect": bool(args.beauty_protect),
        "studio_voice": not bool(args.no_studio_voice),
        "enable_dereverb": not bool(args.no_dereverb),
        "denoise_strength": float(args.denoise_strength),
        "voice_warmth": args.voice_warmth,
        "soft_tail_protect": not bool(args.no_soft_tail),
        "trim_silences": bool(args.trim_silences),
        "keep_ranges": _parse_keep_ranges(getattr(args, "keep_ranges", "")),
        "tighten_continuity": not bool(getattr(args, "no_continuity_tighten", False)),
        "speed": float(args.speed),
        "bgm_path": args.bgm,
        "bgm_rel_db": float(args.bgm_db),
        "target_lufs": float(args.target_lufs),
    }


def main() -> int:
    ap = argparse.ArgumentParser(prog="xiaobing-koubo", description="小柄口播免费精修 Skill 统一 CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="电脑硬件 + 口播原片双体检")
    p_doc.add_argument("--video", default=None, help="可选：待诊断原片路径")
    p_doc.add_argument("--json", action="store_true", help="输出纯 JSON")

    sub.add_parser("presets", help="列出全部内置调色与补光预设")

    p_ab = sub.add_parser("preview-ab", help="生成 10 秒左右分屏前后对比样片")
    _add_polish_flags(p_ab)
    p_ab.add_argument("--start", type=float, default=None, help="预览起始秒数（留空自动选取）")
    p_ab.add_argument("--duration", type=float, default=10.0, help="预览时长秒数（默认 10s）")

    p_run = sub.add_parser("run", help="执行完整口播本地免费精修导出")
    _add_polish_flags(p_run)

    args = ap.parse_args()

    if args.cmd == "doctor":
        rep = run_doctor(args.video)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            print_human_report(rep)
        return 0

    if args.cmd == "presets":
        print(json.dumps({"color_presets": COLOR_PRESETS, "lighting_modes": LIGHTING_MODES}, ensure_ascii=False, indent=2))
        return 0

    def _log_progress(pct: int, msg: str) -> None:
        if not args.json:
            print(f"[{pct:3d}%] {msg}", flush=True)

    opts = _opts_from_args(args)
    if args.cmd == "preview-ab":
        res = render_ab_preview(
            Path(args.video), Path(args.out), opts,
            preview_start=args.start, preview_duration=args.duration, progress_cb=_log_progress,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "run":
        res = run_full_polish(Path(args.video), Path(args.out), opts, progress_cb=_log_progress)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
