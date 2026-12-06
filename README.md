# 🎬 小柄口播免费精修 Skill (`xiaobing-koubo-skill`)

> **不花一分钱、不交会员费、不传云端！让 AI 用你自己的电脑硬件，在本地免费完成口播原片的画质升级、发图仿色、录音棚级人声美化与自动配乐。**

[![License: MIT](https://img.shields.io/badge/License-MIT-22d3ee.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-6366f1.svg)](#四档电脑硬件支持与平替矩阵)
[![Agent Skills](https://img.shields.io/badge/Standard-Agent%20Skill%20Universal-10b981.svg)](#一句话发给任何-ai-自动安装)

由自媒体创作者 **王小柄玩Ai（小柄）** 与 AI 智能体高密度实战打磨两个多月开源沉淀。
遵循开放 **Agent Skill (`SKILL.md`)** 通用标准——不管你用的是 **Antigravity、Codex、Claude Code、Cursor 还是主流国产智能体**，都能直接装、直接跑；不懂命令行的小白也可以**双击打开本地可视化网页工作台**拖拽使用！

---

## ✨ 为什么做这个开源项目？

做口播最决定留存的两件事：**人像画面高级、声音清楚耐听**。
以前要靠昂贵灯光麦克风，后来要靠剪辑软件开年费 VIP（画质增强、智能补光、眼神矫正、人声美化样样收费）。
现在只需这一个开源 Skill，AI 会先帮你**全盘体检电脑硬件与口播原片**，给出最适合你这台机器的免费本地精修方案！

---

## 🧩 三大核心精修模块

### 1. ✂️ 口播基础精剪（v1.2.0 升级：轻尾字不吞 + 句间自然连贯）
- **5ms 声学起止吸附 + 内部冷场智能收紧**：自动将 >0.30s 的句间冷场收紧至 65ms 自然呼吸气口，并自动吸附至真实尾音衰减点，彻底告别「为了保轻尾字而留下生硬句间小停顿」的卡顿感！
- **24ms 等功率升余弦重叠交叉淡化**：每段接缝丝滑过渡且严守整数帧采样锁，字与字、句与句听起来像一口气流畅说完。
- **专属「轻尾字防吞字托底」**：搭配 Soft-Tail Upward Leveler 温和托起句尾轻字，绝不把你每句话最后一个轻字切没。
- **`0.000ms` 零延迟口型强制回锁**：整数帧精确采样锁 + FFT 互相关回锁，彻底告别修完音嘴型慢半拍。
- **保音高微提速（1.05× ~ 1.15×）**：只加快人声节奏不变尖，配乐自动保持 `1.00×` 原速！

### 2. 🎨 画面质感全面升级（按硬件自动分级 + 防过塑保护）
- **清晰度升级 / 4K 增强**：RTX 显卡支持联动 NVIDIA Broadcast VSR；Mac / AMD / 核显自动走高速电影级 CAS 自适应锐化 + Lanczos 4K 平替，不让电脑卡死。
- **帧率统一（治手机 VFR 可变帧率音画错位）**：一键锁死标准 CFR 30 / 50 / 60 fps。
- **智能补光 & 眼神矫正**：RTX 满血解锁离线虚拟主光与眼神矫正；非 RTX 自动切换影调柔光箱补光平替，并诚实给出防飘眼提词建议。
- **🖼️ 特色玩法 ·「发图仿色」**：不用懂调色参数！丢给 AI 任意一张你喜欢的电影剧照或博主截图，自动在 CIE-LAB 空间做**带肤色保护的 3D `.cube` LUT 色彩迁移**——背景光影跟参考图走，人脸气色照样自然不发绿！
- **已美颜原片「防过塑保护」**：相机拍的时候已经开了美颜？勾上它，防止 AI 二次磨皮把脸抹成塑料假面。

### 3. 🎙️ 录音棚级声音母带 + 自动配乐闪避（全平台 100% 满血！）
- **7 级广播级人声精修链**：动态去喷麦 → 口水音瞬态修复 → WPE 盲去混响（彻底干掉卧室/空房回音）→ 自适应降噪 → 动态去齿音 → Pedalboard 广播棚暖感 EQ + 双级压缩 → 模拟暖饱和。
- **轻尾字响度托底（Soft-Tail Upward Leveler）**：把每句尾音柔和托起，绝不掉进配乐里。
- **自动配乐 + 说话智能闪避（Sidechain Ducking）**：导入任意免版税 MP3/WAV，人开口音乐自动压低、停顿温柔抬起、片尾自然淡出。
- **平台高响度砖墙母带**：一键切 `-12 LUFS`（抖音/小红书手机外放响亮甜点）或 `-14 LUFS`（B站/YouTube 标准），真峰值严控 `≤ -1.0 dBFS` 绝不破音。

### ⚡ 额外杀手锏：10 秒「前后左右分屏对比」预览
不用盲等全片导出！十几秒先切出一段 **左边原片 vs 右边 AI 精修、前 5 秒原声 → 后 5 秒录音棚声** 的 10 秒对比样片，满意再点全片渲染！

---

## 💻 四档电脑硬件支持与平替矩阵

装好后运行 `doctor`，AI 会自动判定你的电脑档位，**绝不瞎报错坑人**：

| 档位 | 电脑配置 | 满血原生能力 | 免费平替与说明 |
| :--- | :--- | :--- | :--- |
| **Tier S** | Windows + NVIDIA RTX (20/30/40/50) | 全功能 100% 满血（含 Broadcast 2.3+ 眼神矫正 / 虚拟补光 / VSR 4K / NVENC 硬编） | 零短板 |
| **Tier A** | macOS Apple Silicon (M1–M4) | VideoToolbox 硬编 + 全套 7 级声音母带 + 轻尾字 + 0ms 锁口型 + 发图仿色 + 4K 锐化补光 | 离线眼神矫正受限于无 RTX，诚实提供防飘眼提词建议 |
| **Tier B** | Windows AMD / Intel / GTX 独显 | 全套 7 级声音母带 + 发图仿色 + 影调补光 + CAS 高速 4K 升级 + 稳帧 | 同上 |
| **Tier C** | 轻薄本 / 核显 / 老旧电脑 | 全套 7 级录音棚声音满血飞跑 + 去停顿 + 配乐闪避 + 去黄补光调色 + 发图仿色 | 4K 走轻量高速锐化，不卡机不死机 |

---

## 🚀 一句话发给任何 AI 自动安装

把下面这句话直接复制发给你正在用的 AI 智能体（Antigravity / Codex / Claude Code / Cursor 及主流国产智能体）：

```text
帮我读一下这个安装指南，把「小柄口播免费精修 Skill」装到你对应的 Skill 目录里，装好后按里面的流程一步步引导我使用：
https://raw.githubusercontent.com/dbwang1126-max/xiaobing-koubo-skill/main/INSTALL.md
```

> 💡 **v1.2.0 全新体验（四阶段交互向导 + 句间自然连贯引擎）**：装好后 AI 先亮出 4 个阶段进度地图 → 问你回复 `1` 启动电脑体检 → 给出 `1`–`12` 序号功能菜单 → 支持随时回复 **`工作台`** 打开网页拖拽，或直接在对话框**回复功能序号 + 丢视频**一步步完成；精剪自动启用 5ms 声学起止吸附 + 65ms 气口收紧 + 24ms 等功率升余弦交叉淡化！

### 或者：不懂 AI 命令行？双击直接用本地可视化工作台！
1. 下载本仓库并解压（需本机有免费的 `uv` 与 `FFmpeg`，详见 [INSTALL.md](INSTALL.md)）。
2. **Windows** 双击 `启动工作台.bat` / **macOS** 双击 `启动工作台.command`。
3. 浏览器打开 `http://127.0.0.1:18660/` —— 拖入口播原片、拖入仿色参考图、点一下 **「先生成 10 秒前后分屏对比」**，满意就一键全片导出！

---

## 🛠️ 命令行直接调用参考（开发者 / Agent）

```bash
# 1. 硬件 + 原片双体检
uv run scripts/pipeline.py doctor --video raw_1080p.mp4

# 2. 先出 10 秒前后分屏对比样片（含发图仿色）
uv run scripts/pipeline.py preview-ab \
  --video raw_1080p.mp4 \
  --out preview_ab.mp4 \
  --lighting medium \
  --ref-image my_style_ref.jpg \
  --bgm my_bgm.mp3

# 3. 满意后全片 4K + 录音棚级人声导出
uv run scripts/pipeline.py run \
  --video raw_1080p.mp4 \
  --out polished_4k.mp4 \
  --upscale-4k \
  --lighting medium \
  --ref-image my_style_ref.jpg \
  --trim-silences \
  --speed 1.08 \
  --bgm my_bgm.mp3 \
  --target-lufs -12
```

---

## ❓ 常见问题与声明
- **会上传我的视频或录音到服务器吗？** 绝对不会！全部处理与本地工作台（`127.0.0.1`）均 100% 在你自己的电脑离线完成。
- **为什么仓库不自带流行背景音乐？** 为严守版权合规，本仓库不捆绑第三方有版权音乐；请导入你自己的免版税 MP3/WAV，工作台会自动完成说话智能闪避与淡入淡出。
- **最终效果取决于什么？** 实话实说，取决于两点：① 你电脑本身的硬件性能（RTX 满血，轻薄本走平替）；② 你搭配使用的 AI 智能体与底层模型理解力。

---

## English Quick Summary
**`xiaobing-koubo-skill`** is a 100% free, local, offline Agent Skill + Web Studio for talking-head video creators. It automatically audits your PC/Mac hardware and raw video (`doctor.py`), provides honest tier-based fallbacks, and runs:
- **7-stage studio vocal mastering** (de-plosive, de-click, WPE dereverb, adaptive denoise/de-ess, Pedalboard broadcast EQ/compression, soft-tail upward leveler, FFT **0.000ms lip-sync lock**) + automatic BGM sidechain ducking & LUFS brickwall mastering;
- **Video polish & Reference Image Color Match** (skin-protected CIE-LAB 3D `.cube` LUT generation from any reference image, 4K upscaling with anti-over-smoothing beauty protection, VFR→CFR frame stabilization, smart lighting, optional RTX NVIDIA Broadcast orchestration);
- **10-second split-screen A/B comparison preview** before full render.

Licensed under [MIT](LICENSE).
