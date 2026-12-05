---
name: xiaobing-koubo-skill
description: 小柄口播免费精修 Skill — 不花一分钱，让 AI 在本地完成口播原片硬件体检、基础精剪（去气口停顿+轻尾字保护+0ms口型锁）、画面升级（4K清晰度/稳帧/智能补光/发图仿色/RTX眼神矫正）、7级录音棚人声美化与自动配乐闪避，并支持一键拉起本地可视化工作台。当用户说“帮我免费优化口播视频”“提升口播画质和声音”“体检电脑能跑哪些口播优化”“给口播发图仿色”“启动小柄口播工作台”时使用。
metadata:
  author: "王小柄玩Ai (Xiaobing)"
  version: "1.0.0"
  license: "MIT"
  homepage: "https://github.com/dbwang1126-max/xiaobing-koubo-skill"
---

# 小柄口播免费精修 Skill（全智能体通用开源版）

> **核心承诺**：100% 本地免费运行、绝不向云端上传用户视频、绝不硬编码特定电脑路径、绝不对缺乏硬件的能力弄虚作假。

无论你运行在 **Antigravity、Codex、Claude Code、Cursor、Trae、WorkBuddy 还是其他支持终端命令的 AI 智能体** 中，都严格按以下 **四步标准流程** 服务用户：

---

## 第一步：必做！先体检电脑硬件与原片素材（绝不盲目开跑）

收到用户口播优化需求后，第一步**必须**运行双体检脚本（将 `<SKILL_DIR>` 替换为本 Skill 实际所在目录）：

```bash
# 仅体检电脑硬件与依赖
uv run "<SKILL_DIR>/scripts/pipeline.py" doctor

# 同时体检电脑硬件 + 用户的口播原视频（强烈推荐！）
uv run "<SKILL_DIR>/scripts/pipeline.py" doctor --video "<原视频路径>"
```

*(若本机未装 `uv`，先按同目录 `INSTALL.md` 引导用户一行命令安装 `uv` 与 `FFmpeg`，不要擅自修改系统策略或安装来历不明的二进制。)*

向用户清晰汇报体检结果（说人话，不要只扔原始 JSON）：
1. **你的电脑档位**：`Tier S`（Win+RTX 满血）/ `Tier A`（Apple Silicon Mac）/ `Tier B`（普通独显）/ `Tier C`（轻薄本核显）。
2. **你这台电脑能免费开的功能清单**：明确标出哪些是「满血可用」、哪些走「高速免费平替」、哪些受显卡限制（例如非 RTX 电脑的「离线眼神矫正」诚实说明原因，并给出 `references/hardware-tiers.md` 中的防飘眼提词建议）。
3. **原片诊断结论**（如果传了视频）：例如是否为手机可变帧率（VFR）、画面是否偏暗/偏暖黄、环境底噪是否偏高、是否有明显长停顿；**并主动询问用户原片拍摄时相机是否已自带美颜**（若已美颜，必须开启 `--beauty-protect` 防止二次磨皮变假面！）。

---

## 第二步：让用户二选一交互方式 + 确认精修方案

给出体检报告后，问用户两个简单问题：
1. **操作方式二选一**：
   - **方式 A（对话框傻瓜操作）**：直接在这里勾选要开的功能（还可顺手发一张**参考色调图片**玩「发图仿色」，或给一首本地免版税 MP3 自动配乐），我来一步步帮你跑！
   - **方式 B（现场打开本地可视化工作台）**：我立刻在本机启动网页工作台（`http://127.0.0.1:18660/`），你以后直接拖视频、拖参考图、点鼠标勾选就行！
     - 启动命令：`uv run "<SKILL_DIR>/studio_app/server.py"`（后台常驻运行，仅监听 `127.0.0.1`）。
2. **三大功能区默认推荐开关**（按体检结果帮用户勾好，用户可随时增减）：
   - **一区 · 口播基础精剪（AI 语义删重说/删废词/删吸鼻咳嗽 + 轻尾字保护）**：
     - 当用户需要顺口播、删结巴重说和吸鼻咳嗽杂音时，先运行本地离线字级转写与杂音标点：
       `uv run "<SKILL_DIR>/scripts/transcribe_cuts.py" --video "<原视频路径>"`
     - 由你（AI 智能体）阅读带毫秒时间戳的逐字稿与杂音候选点，精准标出要剪掉的口误重说、废词和吸鼻咳嗽（句首留 `70ms`、句尾留足 `140ms` 保护轻尾字！），拼成 `--keep-ranges "s1-e1,s2-e2,..."` 传入 `pipeline.py run`！
     - 若仅需自动收紧长停顿，直接加 `--trim-silences`；微提速加 `--speed 1.08` 或 `1.10`（配乐自动保持原速）。
   - **二区 · 画面质感升级**：是否升 4K（`--upscale-4k`）、帧率统一（`--target-fps 0/30/50/60`）、智能补光（`--lighting off/light/medium/strong`）、调色预设（`--color-preset natural_clean/dark_tech/warm_skin/news_crisp/cinema_teal`）或 **发图仿色**（`--ref-image <参考图路径> --color-strength 0.65`，内置自动去手机截屏黑边 + 肤色保护 + 黑白场锚定）、是否开启已美颜防过塑（`--beauty-protect`）。
   - **三区 · 录音棚级声音母带**：7 级录音棚人声美化（默认全开：去喷麦/去口水音/WPE 去卧室回音/去噪去齿音/广播级暖感 EQ/轻尾字托底/FFT `0.000ms` 口型锁）+ 可选自动配乐智能闪避（`--bgm <音频路径> --bgm-db -18`）+ 平台响度母带（抖音小红书 `--target-lufs -12`，B站 YouTube `--target-lufs -14`）。

### RTX 显卡专属进阶（NVIDIA Broadcast 2.3+ 联动规则）
- 若 `doctor` 检测到 **Windows + RTX 显卡 + NVIDIA Broadcast 2.3+**，且用户明确要求 **眼神矫正 (`eye_contact`) / 虚拟主光 (`virtual_key_light`) / RTX VSR 4K 超分**：
  - 仅在当前宿主已连接官方 `nvidia-broadcast` MCP 工具时，先按 `nvidia-broadcast` 技能规范执行离线预处理，再把预处理生成的视频传给下方 `pipeline.py` 做调色/仿色与 7 级录音棚声音锁口型（**注意：严禁对已开相机美颜的原片叠加 `video_noise_removal` + `virtual_key_light` + VSR 以防美颜过塑！**）。
  - 若当前宿主未接 `nvidia-broadcast` MCP 或用户不是 RTX 显卡，**直接平滑走本 Skill 内置跨平台平替链**，不要卡死流程，也不要编造未执行的效果。

---

## 第三步：先跑 10 秒「前后分屏对比样片」，满意再导全片！

不要让用户盲等几分钟全片导出后才发现色调偏暖或太亮！**永远先跑 10 秒 A/B 对比预览**：

```bash
uv run "<SKILL_DIR>/scripts/pipeline.py" preview-ab \
  --video "<原视频路径>" \
  --out "<输出目录>/preview_ab_10s.mp4" \
  --lighting light \
  --color-preset natural_clean \
  --target-lufs -12
```

- 样片左半边为原片、右半边为精修后画面；前 5 秒为原声直录、后 5 秒为 7 级录音棚精修声。
- 把 `preview_ab_10s.mp4` 路径发给用户试看试听，根据反馈微调补光、仿色强度或人声暖度。

---

## 第四步：一键全片导出与交付核验

用户确认满意后，执行全片精修（**严禁覆盖用户原片！必须输出到新文件名**）：

```bash
uv run "<SKILL_DIR>/scripts/pipeline.py" run \
  --video "<原视频路径>" \
  --out "<输出目录>/<原名>_AI精修4K.mp4" \
  --upscale-4k \
  --lighting light \
  --color-preset natural_clean \
  --target-lufs -12 \
  --json
```

*(发图仿色加 `--ref-image "<参考图>" --color-strength 0.65`；加配乐加 `--bgm "<配乐.mp3>" --bgm-db -18`；清停顿加 `--trim-silences`；微提速加 `--speed 1.10`；已美颜原片加 `--beauty-protect`。)*

交付时向用户核报 4 个真实数据（全部取自脚本真实 JSON 输出）：
1. 最终成片路径、分辨率、帧率与文件大小；
2. FFT 实测口型同步误差（`post_lag_ms`，确认归零 `0.000ms`）；
3. 成片集成响度（`final_lufs`）与真峰值（`final_true_peak_dbfs`）；
4. 如果开启了清停顿/发图仿色，同步回报节省的冷场时长与 3D LUT 偏移摘要。

---

## 安全与红线
- **保护原素材**：永远只读原片，绝不原地覆盖或删除用户原始视频。
- **零假数据 / 零吹牛**：非 RTX 电脑绝不声称已跑通眼神矫正；缺 FFmpeg 时明确指导免费安装，不伪造成功日志。
- **跨平台命令规范**：Windows PowerShell 5.1 不要使用 `&&` 或 Bash 反斜杠续行，单行传参并用双引号包裹含中文/空格路径。
