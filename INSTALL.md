# 小柄口播免费精修 Skill · 全智能体通用安装指南 (INSTALL.md)

本指南专为 **AI 智能体自动阅读安装** 与 **普通用户零基础上手** 设计。
支持 **Windows / macOS / Linux**，兼容 **Antigravity、Codex、Claude Code、Cursor、Trae、WorkBuddy、OpenCode 及任何支持终端命令的 AI 智能体**。

---

## 给观众的最简用法：复制下面这句话发给你的 AI

> **“帮我读一下这个安装指南，把「小柄口播免费精修 Skill」装到你对应的 Skill 目录里，装好后按里面的流程一步步引导我使用：`https://raw.githubusercontent.com/dbwang1126-max/xiaobing-koubo-skill/main/INSTALL.md`”**

---

## 给 AI 智能体的自动安装步骤

当你（AI 智能体）收到用户要求安装或更新本 Skill 时，请按以下 **3 步** 干净、安全地完成安装（不要修改系统级安全策略，不要覆盖用户已有其他 Skill）：

### 步骤 1：识别自己的 Skill 目录并下载（或更新）本仓库
按当前运行的智能体宿主，将仓库克隆或下载到对应的 Skill 目录下的 `xiaobing-koubo-skill/`：

| 智能体宿主 | 推荐目标目录 |
| :--- | :--- |
| **通用标准 / Antigravity / Cursor / Trae / WorkBuddy** | `~/.agents/skills/xiaobing-koubo-skill`（若使用 Antigravity 全局配置，可同步放 `~/.gemini/config/skills/xiaobing-koubo-skill`） |
| **Codex** | `~/.codex/skills/xiaobing-koubo-skill`（若设置了 `CODEX_HOME`，放 `$CODEX_HOME/skills/xiaobing-koubo-skill`） |
| **Claude Code** | `~/.claude/skills/xiaobing-koubo-skill` |

安装 / 更新命令（有 `git` 时首选）：
```bash
# 首次安装
git clone https://github.com/dbwang1126-max/xiaobing-koubo-skill.git "<目标SKILL目录>"

# 若目标目录已存在旧版本，直接拉取最新升级
git -C "<目标SKILL目录>" pull --ff-only
```
*(若无 `git`，可直接下载官方 ZIP 包 `https://github.com/dbwang1126-max/xiaobing-koubo-skill/archive/refs/heads/main.zip` 并覆盖解压至上述目录，确保目录根下直接存在 `SKILL.md` 与 `scripts/`。)*

### 步骤 2：检查本地免费运行时 `uv` 与 `FFmpeg`
- 检查 `uv --version`。如未安装，**先征得用户同意**再执行官方免费安装命令：
  - **Windows (PowerShell)**：`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
  - **macOS / Linux**：`curl -LsSf https://astral.sh/uv/install.sh | sh`
- 检查 FFmpeg（后续运行体检脚本会自动探测系统 PATH、WinGet、Homebrew 及常见剪辑软件自带 FFmpeg；如确实缺失，引导用户免费安装：`winget install Gyan.FFmpeg` 或 `brew install ffmpeg`）。

### 步骤 3：阅读 `<目标SKILL目录>/SKILL.md` 并进入【阶段 0】友好引导！
**极其重要（新手体验铁律！）**：
- 安装完成后，**不要直接甩给用户一大坨终端日志或原始 JSON！**
- 请立即阅读刚刚装好的 `SKILL.md`，严格按照里面的 **【阶段 0】开场向导卡片** 回复用户：
  1. 先用 4 行清晰告诉用户接下来一共分哪 **4 个阶段**（阶段 1 体检电脑 → 阶段 2 给编号功能清单与二选一 → 阶段 3 跑 10 秒前后对比样片 → 阶段 4 导全片）；
  2. 然后明确问用户：**“是否现在启动【阶段 1：验证电脑环境】？回复 `1` 立刻开始，回复 `2` 暂缓。”**
  3. 后续每走完一个阶段，都严格按 `SKILL.md` 给用户清晰编号（`1`–`12` 功能序号 / `工作台` / `回复 1 导全片`）一步步傻瓜式引导！

---

## 纯小白无 AI 极简用法（不装智能体也能直接用！）
1. 打开 https://github.com/dbwang1126-max/xiaobing-koubo-skill 点击绿色 **Code → Download ZIP** 下载并解压。
2. 确保已按上方装好免费的 `uv` 和 `FFmpeg`。
3. **Windows** 用户双击 **`启动工作台.bat`**；**Mac** 用户双击 **`启动工作台.command`**，浏览器会自动打开 `http://127.0.0.1:18660/`，拖视频进去点按钮即可！
