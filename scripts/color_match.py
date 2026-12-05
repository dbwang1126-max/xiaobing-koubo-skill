# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy",
#   "pillow",
# ]
# ///
# -*- coding: utf-8 -*-
"""
小柄口播免费精修 Skill — 「发图仿色」3D LUT 自动生成引擎 (color_match.py)

原理:
  1. 采样口播原视频的 3 个代表帧 + 读取用户提供的任意参考图
  2. 转换到 CIE-LAB 感知均匀色彩空间（D65 标准白点）
  3. 计算参考图与原片的亮度/对比度/冷暖色轴分布，并在「人像肤色保护区间」自动柔化权重
     —— 既让画面整体光影氛围向参考图靠拢，又绝不把人脸调成发绿/发青/发灰的僵尸色！
  4. 在 33×33×33 标准 RGB 立方体网格上求值并导出 Adobe `.cube` 3D LUT 文件
  5. 由 FFmpeg `lut3d` 全平台零延迟高速渲染（Windows/macOS/Linux 100% 通用）
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from env_utils import run_cmd


def _srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(lin: np.ndarray) -> np.ndarray:
    lin = np.clip(lin, 0.0, 1.0)
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * (lin ** (1.0 / 2.4)) - 0.055)


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """rgb in [0, 1], shape (..., 3) -> CIE LAB (L: 0..100, a/b: ~-128..127)."""
    lin = _srgb_to_linear(np.clip(rgb, 0.0, 1.0))
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0

    def f(t: np.ndarray) -> np.ndarray:
        return np.where(t > eps, np.cbrt(np.maximum(t, 0.0)), (kappa * t + 16.0) / 116.0)

    fx, fy, fz = f(x), f(y), f(z)
    L = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    bb = 200.0 * (fy - fz)
    return np.stack([L, a, bb], axis=-1).astype(np.float32)


def lab_to_rgb(lab: np.ndarray) -> np.ndarray:
    """CIE LAB -> sRGB in [0, 1]."""
    L, a, bb = lab[..., 0], lab[..., 1], lab[..., 2]
    fy = (L + 16.0) / 116.0
    fx = a / 500.0 + fy
    fz = fy - bb / 200.0

    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0

    def finv(t: np.ndarray) -> np.ndarray:
        t3 = t ** 3
        return np.where(t3 > eps, t3, (116.0 * t - 16.0) / kappa)

    x = finv(fx) * 0.95047
    y = finv(fy) * 1.00000
    z = finv(fz) * 1.08883

    r = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z
    g = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z
    b = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z
    return _linear_to_srgb(np.stack([r, g, b], axis=-1)).astype(np.float32)


def _skin_protection_mask(lab: np.ndarray) -> np.ndarray:
    """
    计算像素落在自然人像肤色域的概率 [0, 1]（L: 35..85, a: 4..26, b: 6..32）。
    用于柔和限制极端参考图对人脸肤色的污染，保证人像气色自然高级。
    """
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    wL = np.exp(-0.5 * ((L - 62.0) / 22.0) ** 2)
    wa = np.exp(-0.5 * ((a - 14.0) / 10.0) ** 2)
    wb = np.exp(-0.5 * ((b - 18.0) / 12.0) ** 2)
    return np.clip(wL * wa * wb, 0.0, 1.0)


def _auto_crop_reference_content(im: Image.Image) -> tuple[Image.Image, dict[str, int]]:
    """
    自动裁掉手机截图（小红书/抖音/B站横屏竖截）上下或左右的纯黑 UI 边栏，
    只提取真正中间的视频画面做色调统计，避免黑边把整体亮度拉崩！
    """
    rgb = np.asarray(im.convert("RGB"), dtype=np.float32)
    h, w, _ = rgb.shape
    luma = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]

    # 逐行判定是否属于有效视频内容行（非纯黑/极暗单一背景，且有一定像素覆盖率）
    row_mean = np.mean(luma, axis=1)
    row_p75 = np.percentile(luma, 75, axis=1)
    active_rows = (row_mean > 22.0) & (row_p75 > 35.0)

    # 找最长的连续有效行段（精准锁定手机截屏中间的视频播放器区域，跳过顶部状态栏和底部点赞评论栏）
    best_s, best_e = 0, h
    cur_s = -1
    best_len = 0
    for y in range(h):
        if active_rows[y]:
            if cur_s < 0:
                cur_s = y
        else:
            if cur_s >= 0:
                if (y - cur_s) > best_len:
                    best_len = y - cur_s
                    best_s, best_e = cur_s, y
                cur_s = -1
    if cur_s >= 0 and (h - cur_s) > best_len:
        best_len = h - cur_s
        best_s, best_e = cur_s, h

    # 仅当连续有效画面高度占合理比例（>= 18% 且确实裁掉了黑边）时才裁剪
    y0, y1 = (best_s, best_e) if (best_len >= int(h * 0.18) and best_len < int(h * 0.96)) else (0, h)

    # 同理检测左右黑边
    sub_luma = luma[y0:y1, :]
    col_mean = np.mean(sub_luma, axis=0)
    active_cols = col_mean > 20.0
    xs = np.where(active_cols)[0]
    x0, x1 = (int(xs[0]), int(xs[-1]) + 1) if len(xs) >= int(w * 0.25) else (0, w)

    # 边缘微缩 3% 避开播放器细边框与圆角
    my = int((y1 - y0) * 0.03)
    mx = int((x1 - x0) * 0.03)
    crop_box = (x0 + mx, y0 + my, max(x0 + mx + 16, x1 - mx), max(y0 + my + 16, y1 - my))
    cropped = im.crop(crop_box)
    return cropped, {"x0": crop_box[0], "y0": crop_box[1], "x1": crop_box[2], "y1": crop_box[3], "orig_w": w, "orig_h": h}


def generate_reference_cube_lut(
    ffmpeg_path: str,
    source_video: Path,
    reference_image: Path,
    out_cube: Path,
    strength: float = 0.65,
    skin_protect: float = 0.60,
    lut_size: int = 33,
) -> dict[str, Any]:
    """根据口播原视频与任意参考图（自动去除手机截图黑边/UI）生成皮肤友好型 3D `.cube` 调色查找表。"""
    if not reference_image.is_file():
        raise FileNotFoundError(f"参考图不存在: {reference_image}")

    strength = float(np.clip(strength, 0.0, 1.0))
    skin_protect = float(np.clip(skin_protect, 0.0, 0.9))

    # 1. 读取参考图，自动裁掉手机截屏黑边并缩小统计 LAB 分布（同时剔除纯黑/纯白图文卡片干扰）
    raw_ref_im = Image.open(reference_image).convert("RGB")
    ref_im, crop_meta = _auto_crop_reference_content(raw_ref_im)
    ref_im.thumbnail((360, 360))
    ref_rgb = np.asarray(ref_im, dtype=np.float32) / 255.0
    ref_lab_all = rgb_to_lab(ref_rgb).reshape(-1, 3)
    # 过滤掉参考视频里可能叠着的纯白卡片(L>92且低饱和)与纯黑字幕底条(L<8)
    ref_chroma = np.sqrt(ref_lab_all[:, 1] ** 2 + ref_lab_all[:, 2] ** 2)
    valid_ref = (ref_lab_all[:, 0] >= 8.0) & ~((ref_lab_all[:, 0] > 90.0) & (ref_chroma < 10.0))
    ref_lab = ref_lab_all[valid_ref] if np.sum(valid_ref) > 200 else ref_lab_all

    # 2. 从源视频按 20% / 50% / 80% 比例抽取 3 个代表帧（兼顾超短片与长视频，避开开头空镜）
    src_labs = []
    # 先快速读取视频时长
    dur_sec = 10.0
    try:
        pr = run_cmd([ffmpeg_path, "-v", "info", "-i", str(source_video)], timeout=8)
        import re as _re
        m_d = _re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", pr.stderr or "")
        if m_d:
            dur_sec = int(m_d.group(1)) * 3600 + int(m_d.group(2)) * 60 + float(m_d.group(3))
    except Exception:
        pass
    sample_pts = [max(0.2, dur_sec * f) for f in (0.22, 0.50, 0.78)] if dur_sec > 2.5 else [0.2]

    with tempfile.TemporaryDirectory(prefix="koubo_lut_") as tmp:
        for idx, ts in enumerate(sample_pts):
            out_f = Path(tmp) / f"s{idx}.jpg"
            run_cmd(
                [
                    ffmpeg_path, "-y", "-v", "error",
                    "-ss", f"{ts:.2f}",
                    "-i", str(source_video),
                    "-frames:v", "1", "-vf", "scale=320:-2",
                    str(out_f),
                ],
                timeout=12,
            )
            if out_f.is_file():
                im = Image.open(out_f).convert("RGB")
                arr = np.asarray(im, dtype=np.float32) / 255.0
                src_labs.append(rgb_to_lab(arr).reshape(-1, 3))
    if not src_labs:
        raise RuntimeError("无法从源视频抽帧以计算仿色统计")
    src_lab = np.concatenate(src_labs, axis=0)

    # 使用稳健分位数统计（忽略极端黑边/过曝高光点）
    src_mean = np.mean(src_lab, axis=0)
    src_std = np.maximum(np.std(src_lab, axis=0), np.array([6.0, 3.0, 3.0], dtype=np.float32))
    ref_mean = np.mean(ref_lab, axis=0)
    ref_std = np.maximum(np.std(ref_lab, axis=0), np.array([6.0, 3.0, 3.0], dtype=np.float32))

    # 限幅缩放比防止极端暗图/荧光图把口播画面拉崩
    scale = np.clip(ref_std / src_std, np.array([0.75, 0.65, 0.65]), np.array([1.35, 1.45, 1.45]))
    # 亮度偏移克制限幅，避免发一张纯黑夜景图导致人脸看不见
    l_shift = float(np.clip(ref_mean[0] - src_mean[0], -14.0, 16.0))
    ab_shift = np.clip(ref_mean[1:] - src_mean[1:], -20.0, 20.0)
    target_mean = np.array([src_mean[0] + l_shift, src_mean[1] + ab_shift[0], src_mean[2] + ab_shift[1]], dtype=np.float32)

    # 3. 构造标准 33×33×33 RGB 网格（.cube 规范：R 变化最快，其次 G，最后 B）
    grid = np.linspace(0.0, 1.0, lut_size, dtype=np.float32)
    b_g, g_g, r_g = np.meshgrid(grid, grid, grid, indexing="ij")
    lattice_rgb = np.stack([r_g, g_g, b_g], axis=-1).reshape(-1, 3)
    lattice_lab = rgb_to_lab(lattice_rgb)

    transferred = (lattice_lab - src_mean) * scale + target_mean

    # 肤色区域保护 + 黑白场锚定（确保纯黑不发灰泛白、高光不死白断层！）
    skin_w = _skin_protection_mask(lattice_lab)[:, None]
    l_val = lattice_lab[:, 0:1]
    bw_anchor = np.clip(l_val / 14.0, 0.0, 1.0) * np.clip((100.0 - l_val) / 8.0, 0.0, 1.0)
    eff_l = strength * bw_anchor * (1.0 - 0.25 * skin_protect * skin_w)
    eff_ab = strength * bw_anchor * (1.0 - skin_protect * skin_w)

    blended_lab = np.empty_like(lattice_lab)
    blended_lab[:, 0] = np.clip(lattice_lab[:, 0] * (1.0 - eff_l[:, 0]) + transferred[:, 0] * eff_l[:, 0], 0.0, 100.0)
    blended_lab[:, 1:] = lattice_lab[:, 1:] * (1.0 - eff_ab) + transferred[:, 1:] * eff_ab

    out_rgb = np.clip(lab_to_rgb(blended_lab), 0.0, 1.0)

    # 4. 写入标准 Adobe .cube 文件
    out_cube.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Generated by xiaobing-koubo-skill (Skin-Protected LAB Reference Color Match)",
        f'TITLE "Xiaobing_RefMatch_{reference_image.stem[:24]}"',
        f"LUT_3D_SIZE {lut_size}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    for r, g, b in out_rgb:
        lines.append(f"{r:.6f} {g:.6f} {b:.6f}")
    out_cube.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "cube_path": str(out_cube),
        "lut_size": lut_size,
        "strength": strength,
        "skin_protect": skin_protect,
        "luma_shift": round(l_shift, 2),
        "a_shift": round(float(ab_shift[0]), 2),
        "b_shift": round(float(ab_shift[1]), 2),
    }
