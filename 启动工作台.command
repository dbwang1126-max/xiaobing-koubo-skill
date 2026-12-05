#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "=============================================================="
echo "  小柄口播免费精修工作台 · xiaobing-koubo-skill"
echo "  纯本地免费运行 · 正在启动 http://127.0.0.1:18660/"
echo "  关闭本窗口即可停止本地服务"
echo "=============================================================="

(sleep 2 && open "http://127.0.0.1:18660/" 2>/dev/null || true) &

if command -v uv >/dev/null 2>&1; then
  exec uv run studio_app/server.py
elif command -v python3 >/dev/null 2>&1; then
  exec python3 studio_app/server.py
else
  echo "[提示] 未检测到 uv 或 python3，请先运行下方命令免费安装 uv："
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  read -r -p "按回车键退出..."
fi
