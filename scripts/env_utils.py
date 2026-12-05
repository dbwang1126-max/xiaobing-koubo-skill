# -*- coding: utf-8 -*-
"""
跨平台环境工具模块 (env_utils.py)
- 零硬编码个人路径，全面兼容 Windows / macOS / Linux
- 自动探测 FFmpeg / FFprobe、可用硬件视频编码器、GPU 与 NVIDIA Broadcast 2.3+
- Windows 下统一无黑框静默启动子进程，并规避管道死锁
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


def run_cmd(
    cmd: list[str],
    timeout: int = 30,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=check,
        creationflags=SUBPROCESS_FLAGS,
    )


def find_ffmpeg_pair() -> tuple[str | None, str | None]:
    """按优先级自动探测本机可用的 ffmpeg / ffprobe 可执行文件。"""
    env_ff = os.environ.get("KOUBO_FFMPEG_PATH", "").strip()
    env_fp = os.environ.get("KOUBO_FFPROBE_PATH", "").strip()
    if env_ff and Path(env_ff).is_file():
        fp = env_fp if (env_fp and Path(env_fp).is_file()) else _sibling_ffprobe(env_ff)
        return env_ff, fp

    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    if ff:
        return ff, fp or _sibling_ffprobe(ff)

    # 常见跨平台默认安装位置（绝不写死特定用户名）
    candidates: list[Path] = []
    if IS_MACOS:
        candidates.extend([
            Path("/opt/homebrew/bin/ffmpeg"),
            Path("/usr/local/bin/ffmpeg"),
        ])
    elif IS_LINUX:
        candidates.extend([
            Path("/usr/bin/ffmpeg"),
            Path("/usr/local/bin/ffmpeg"),
        ])
    elif IS_WINDOWS:
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        user_home = Path.home()
        candidates.extend([
            prog_files / "ffmpeg" / "bin" / "ffmpeg.exe",
            Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
            local_app / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
            user_home / "scoop" / "shims" / "ffmpeg.exe",
        ])
        # 常见随附静态 ffmpeg-ffprobe-static 的创意工具目录探测
        for drive in ("C:", "D:", "E:"):
            p = Path(drive + "/") / "chatcut" / "resources" / "app.asar.unpacked" / "node_modules" / "ffmpeg-ffprobe-static" / "ffmpeg.exe"
            candidates.append(p)
        # WinGet Packages 动态扫描
        winget_root = local_app / "Microsoft" / "WinGet" / "Packages"
        if winget_root.exists():
            for hit in winget_root.glob("*FFmpeg*/**/ffmpeg.exe"):
                candidates.append(hit)
                break

    for c in candidates:
        if c.is_file():
            return str(c), _sibling_ffprobe(str(c))

    # 兜底：若用户装了 imageio-ffmpeg
    try:
        import imageio_ffmpeg  # type: ignore
        img_ff = imageio_ffmpeg.get_ffmpeg_exe()
        if img_ff and Path(img_ff).is_file():
            return img_ff, _sibling_ffprobe(img_ff)
    except Exception:
        pass

    return None, None


def _sibling_ffprobe(ffmpeg_path: str) -> str | None:
    p = Path(ffmpeg_path)
    name = "ffprobe.exe" if p.suffix.lower() == ".exe" else "ffprobe"
    sib = p.with_name(name)
    if sib.is_file():
        return str(sib)
    return shutil.which("ffprobe")


def detect_video_encoders(ffmpeg_path: str | None) -> list[str]:
    if not ffmpeg_path:
        return []
    try:
        proc = run_cmd([ffmpeg_path, "-hide_banner", "-encoders"], timeout=10)
        txt = proc.stdout or ""
    except Exception:
        return []
    found = []
    for enc in ("h264_nvenc", "hevc_nvenc", "h264_videotoolbox", "h264_qsv", "h264_amf", "libx264"):
        if re.search(rf"\b{enc}\b", txt):
            found.append(enc)
    return found


def pick_best_h264_encoder(ffmpeg_path: str | None, gpu_vendor: str = "") -> tuple[str, list[str]]:
    """探测并返回当前机器真正能编码通过的最佳 H.264 编码器及质量参数。"""
    encs = detect_video_encoders(ffmpeg_path)
    priority: list[tuple[str, list[str]]] = []
    if "h264_nvenc" in encs and (not gpu_vendor or gpu_vendor == "nvidia"):
        priority.append(("h264_nvenc", ["-preset", "p5", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-pix_fmt", "yuv420p"]))
    if "h264_videotoolbox" in encs and IS_MACOS:
        priority.append(("h264_videotoolbox", ["-q:v", "65", "-pix_fmt", "yuv420p"]))
    if "h264_qsv" in encs:
        priority.append(("h264_qsv", ["-global_quality", "19", "-pix_fmt", "yuv420p"]))
    if "h264_amf" in encs:
        priority.append(("h264_amf", ["-quality", "quality", "-rc", "cqp", "-qp_i", "19", "-qp_p", "19", "-pix_fmt", "yuv420p"]))
    priority.append(("libx264", ["-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]))

    if not ffmpeg_path:
        return "libx264", ["-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]

    # 真实跑 1 帧冒烟测试，防止某些驱动声明有 NVENC/QSV 但初始化失败
    for enc, extra in priority:
        if enc == "libx264":
            return enc, extra
        try:
            test = run_cmd(
                [
                    ffmpeg_path, "-v", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1:r=30",
                    "-frames:v", "2",
                    "-c:v", enc, *extra,
                    "-f", "null", "-",
                ],
                timeout=8,
            )
            if test.returncode == 0:
                return enc, extra
        except Exception:
            continue
    return "libx264", ["-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]


def detect_gpu_info() -> dict[str, Any]:
    """跨平台 GPU 型号、厂商、显存与 RTX 判定。"""
    info: dict[str, Any] = {
        "vendor": "unknown",
        "name": "Unknown GPU",
        "vram_gb": 0.0,
        "is_rtx": False,
        "is_apple_silicon": False,
        "all_gpus": [],
    }

    # 1. 优先查 nvidia-smi（最准确获取型号与显存）
    nvsmi = shutil.which("nvidia-smi")
    if not nvsmi and IS_WINDOWS:
        cand = Path(r"C:\Windows\System32\nvidia-smi.exe")
        if cand.is_file():
            nvsmi = str(cand)
    if nvsmi:
        try:
            p = run_cmd([nvsmi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], timeout=6)
            if p.returncode == 0 and p.stdout.strip():
                line = p.stdout.strip().splitlines()[0]
                parts = [s.strip() for s in line.split(",")]
                name = parts[0]
                vram_mb = float(parts[1]) if len(parts) > 1 and parts[1].replace(".", "", 1).isdigit() else 0.0
                info["vendor"] = "nvidia"
                info["name"] = name
                info["vram_gb"] = round(vram_mb / 1024.0, 1)
                info["is_rtx"] = bool(re.search(r"\bRTX\b", name, re.IGNORECASE))
                info["all_gpus"].append(name)
                return info
        except Exception:
            pass

    # 2. Apple Silicon Mac 检测
    if IS_MACOS:
        arch = platform.machine().lower()
        if arch in ("arm64", "aarch64"):
            info["vendor"] = "apple"
            info["is_apple_silicon"] = True
            try:
                chip = run_cmd(["sysctl", "-n", "machdep.cpu.brand_string"], timeout=4).stdout.strip()
                mem_b = int(run_cmd(["sysctl", "-n", "hw.memsize"], timeout=4).stdout.strip() or "0")
                info["name"] = chip or "Apple Silicon"
                info["vram_gb"] = round(mem_b / (1024 ** 3), 1)
                info["all_gpus"].append(info["name"])
            except Exception:
                info["name"] = "Apple Silicon (Unified Memory)"
            return info

    # 3. Windows CIM / PowerShell 通用显卡检测（AMD / Intel / 老显卡）
    if IS_WINDOWS:
        try:
            ps = run_cmd(
                [
                    "powershell.exe", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM | ConvertTo-Json -Compress",
                ],
                timeout=8,
            )
            if ps.returncode == 0 and ps.stdout.strip():
                data = json.loads(ps.stdout.strip())
                if isinstance(data, dict):
                    data = [data]
                names = [str(d.get("Name") or "") for d in data if d.get("Name")]
                info["all_gpus"] = names
                # 优先挑独立显卡
                chosen = names[0] if names else "Integrated GPU"
                for n in names:
                    if re.search(r"NVIDIA|RTX|GTX|Radeon RX|Arc", n, re.IGNORECASE):
                        chosen = n
                        break
                info["name"] = chosen
                low = chosen.lower()
                if "nvidia" in low or "rtx" in low or "gtx" in low:
                    info["vendor"] = "nvidia"
                    info["is_rtx"] = "rtx" in low
                elif "amd" in low or "radeon" in low:
                    info["vendor"] = "amd"
                elif "intel" in low:
                    info["vendor"] = "intel"
        except Exception:
            pass

    return info


def detect_nvidia_broadcast() -> dict[str, Any]:
    """只读检查 NVIDIA Broadcast 版本（不主动启动程序，严格遵循只读体检规范）。"""
    res: dict[str, Any] = {
        "installed": False,
        "version": "",
        "mcp_supported": False,
        "exe_path": "",
        "note": "",
    }
    if not IS_WINDOWS:
        res["note"] = "NVIDIA Broadcast 仅支持 Windows + RTX 显卡"
        return res
    exe = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NVIDIA Corporation" / "NVIDIA Broadcast" / "NVIDIA Broadcast.exe"
    if not exe.is_file():
        res["note"] = "未安装 NVIDIA Broadcast（若有 RTX 显卡可免费安装 2.3+ 解锁离线眼神矫正与虚拟补光）"
        return res
    res["installed"] = True
    res["exe_path"] = str(exe)
    try:
        ps = run_cmd(
            ["powershell.exe", "-NoProfile", "-Command", f"(Get-Item '{exe}').VersionInfo.ProductVersion"],
            timeout=6,
        )
        ver = (ps.stdout or "").strip()
        res["version"] = ver
        nums = [int(x) for x in re.findall(r"\d+", ver)[:2]]
        if len(nums) >= 2 and (nums[0] > 2 or (nums[0] == 2 and nums[1] >= 3)):
            res["mcp_supported"] = True
            res["note"] = f"已就绪 v{ver}（支持离线 MCP 文件处理：眼神矫正 / 虚拟补光 / VSR 4K 超分 / Studio Voice）"
        else:
            res["note"] = f"当前版本 v{ver} 偏旧，建议免费升级至 2.3+ 解锁本地 MCP 离线自动化"
    except Exception:
        res["note"] = "已检测到安装文件，但读取版本号失败"
    return res


def detect_optional_tools() -> dict[str, Any]:
    """探测外部免费加速工具（uv / realesrgan-ncnn-vulkan / rife-ncnn-vulkan）。"""
    return {
        "uv": shutil.which("uv") or "",
        "realesrgan_ncnn": shutil.which("realesrgan-ncnn-vulkan") or "",
        "rife_ncnn": shutil.which("rife-ncnn-vulkan") or "",
    }


def probe_media(video_path: str, ffprobe_path: str | None) -> dict[str, Any]:
    """读取口播视频的技术规格（含 VFR 可变帧率检测）。"""
    p = Path(video_path)
    if not p.is_file():
        raise FileNotFoundError(f"找不到媒体文件: {video_path}")
    if not ffprobe_path:
        raise RuntimeError("未找到 ffprobe，请先安装 FFmpeg")

    proc = run_cmd(
        [
            ffprobe_path, "-v", "error",
            "-show_format", "-show_streams",
            "-of", "json", str(p),
        ],
        timeout=15,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 读取失败: {proc.stderr}")
    data = json.loads(proc.stdout)
    v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})

    def _parse_fps(s: str | None) -> float:
        if not s or s == "0/0":
            return 0.0
        if "/" in s:
            a, b = s.split("/", 1)
            return float(a) / float(b) if float(b) != 0 else 0.0
        return float(s)

    avg_fps = _parse_fps((v_stream or {}).get("avg_frame_rate"))
    r_fps = _parse_fps((v_stream or {}).get("r_frame_rate"))
    is_vfr = abs(avg_fps - r_fps) > 0.35 if (avg_fps > 0 and r_fps > 0) else False

    width = int((v_stream or {}).get("width") or 0)
    height = int((v_stream or {}).get("height") or 0)
    # 旋转元数据修正（手机竖拍常见 rotation=90/-90）
    rotation = 0
    for sd in (v_stream or {}).get("side_data_list", []):
        if "rotation" in sd:
            rotation = abs(int(sd["rotation"]))
    tags = (v_stream or {}).get("tags") or {}
    if "rotate" in tags:
        try:
            rotation = abs(int(tags["rotate"]))
        except Exception:
            pass
    if rotation in (90, 270):
        width, height = height, width

    duration = float(fmt.get("duration") or (v_stream or {}).get("duration") or 0.0)
    return {
        "path": str(p.resolve()),
        "filename": p.name,
        "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
        "duration_sec": round(duration, 2),
        "width": width,
        "height": height,
        "orientation": "vertical" if height > width else "horizontal",
        "is_4k": max(width, height) >= 3840 or min(width, height) >= 2160,
        "video_codec": (v_stream or {}).get("codec_name", ""),
        "avg_fps": round(avg_fps, 2),
        "r_fps": round(r_fps, 2),
        "is_vfr": is_vfr,
        "has_audio": a_stream is not None,
        "audio_codec": (a_stream or {}).get("codec_name", "") if a_stream else "",
        "audio_sr": int((a_stream or {}).get("sample_rate") or 0) if a_stream else 0,
        "audio_channels": int((a_stream or {}).get("channels") or 0) if a_stream else 0,
    }
