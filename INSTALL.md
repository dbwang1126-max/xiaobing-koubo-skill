# 小柄口播免费精修 Skill · 全智能体通用安装指南 (INSTALL.md)

本指南专为 **AI 智能体自动阅读安装** 与 **普通用户零基础上手** 设计。
支持 **Windows / macOS / Linux**，兼容 **Antigravity、Codex、Claude Code、Cursor、Trae、WorkBuddy、OpenCode 及任何支持终端命令的 AI 智能体**。

---

## 给观众的最简用法：复制下面这句话发给你的 AI

> **“帮我读一下这个安装指南，把「小柄口播免费精修 Skill」装到你对应的 Skill 目录里，装好依赖后先帮我体检一下我这台电脑的硬件，列出我能免费用哪些口播优化功能：`https://raw.githubusercontent.com/dbwang1126-max/xiaobing-koubo-skill/main/INSTALL.md`”**

---

## 给 AI 智能体的自动安装步骤

当你（AI 智能体）收到用户要求安装本 Skill 时，请按以下 4 步干净、安全地完成安装（不要修改系统级安全策略，不要覆盖用户已有其他 Skill）：

### 步骤 1：识别自己的 Skill 目录
按当前运行的智能体宿主，将仓库克隆或下载到对应的 Skill 目录下的 `xiaobing-koubo-skill/`：

| 智能体宿主 | 推荐目标目录 |
| :--- | :--- |
| **通用标准 / Antigravity / Cursor / Trae / WorkBuddy** | `~/.agents/skills/xiaobing-koubo-skill`（若使用 Antigravity 全局配置，可同步放 `~/.gemini/config/skills/xiaobing-koubo-skill`） |
| **Codex** | `~/.codex/skills/xiaobing-koubo-skill`（若设置了 `CODEX_HOME`，放 `$CODEX_HOME/skills/xiaobing-koubo-skill`） |
| **Claude Code** | `~/.claude/skills/xiaobing-koubo-skill` |

安装命令（有 `git` 时首选）：
```bash
git clone https://github.com/dbwang1126-max/xiaobing-koubo-skill.git "<目标SKILL目录>"
```
*(若无 `git`，可下载 GitHub 仓库 ZIP 压缩包并解压至上述目录，确保目录根下直接存在 `SKILL.md` 与 `scripts/`。)*

### 步骤 2：检查并免费安装 `uv`（零污染 Python 运行时，约 10 秒）
先执行 `uv --version` 检查。如未安装，征得用户同意后运行官方免费安装命令：

- **Windows (PowerShell)**：
  ```powershell
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```
- **macOS / Linux**：
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

### 步骤 3：检查并免费安装 `FFmpeg`
先运行一次体检查看是否已经自动发现本机可用的 FFmpeg（本 Skill 会自动扫描 PATH、Homebrew、WinGet 及常见剪辑软件内置 FFmpeg）：
```bash
uv run "<目标SKILL目录>/scripts/pipeline.py" doctor
```
如果体检报告显示 `FFmpeg: 未检测到`，征得用户同意后引导安装免费官方 FFmpeg：
- **Windows**：`winget install Gyan.FFmpeg`（安装后重开终端或自动生效）
- **macOS**：`brew install ffmpeg`
- **Linux (Ubuntu/Debian)**：`sudo apt update && sudo apt install -y ffmpeg`

### 步骤 4：立即回报体检结果并引导用户二选一
执行完成后，直接把 `doctor` 输出的 **电脑档位（Tier S/A/B/C）** 与 **12 项能力清单** 用通俗中文汇报给用户，然后询问用户：
1. 是想**直接在对话框里发一段口播视频路径**开始免费优化；
2. 还是让我**立刻启动本地可视化工作台（`uv run "<目标SKILL目录>/studio_app/server.py"` → `http://127.0.0.1:18660/`）**，直接在网页里拖拽操作？

---

## 纯小白无 AI 极简用法（不装智能体也能直接用！）
1. 点击 GitHub 页面右上角绿色 **Code → Download ZIP** 下载并解压到任意纯英文或中文文件夹。
2. 确保已按上方装好免费的 `uv` 和 `FFmpeg`。
3. **Windows** 用户直接双击 **`启动工作台.bat`**；**Mac** 用户双击 **`启动工作台.command`**，浏览器会自动打开 `http://127.0.0.1:18660/`，拖视频进去点按钮即可！
