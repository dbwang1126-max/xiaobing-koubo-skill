@echo off
chcp 65001 >nul
title 小柄口播免费精修工作台 (127.0.0.1:18660)
cd /d "%~dp0"

echo ==============================================================
echo   小柄口播免费精修工作台 · xiaobing-koubo-skill
echo   纯本地免费运行 · 正在启动 http://127.0.0.1:18660/
echo   关闭本窗口即可停止本地服务
echo ==============================================================

where uv >nul 2>nul
if %errorlevel%==0 (
    start "" http://127.0.0.1:18660/
    uv run studio_app\server.py
    goto :end
)

where python >nul 2>nul
if %errorlevel%==0 (
    start "" http://127.0.0.1:18660/
    python studio_app\server.py
    goto :end
)

echo [提示] 未检测到 uv 或 Python。
echo 请先免费安装 uv（一行 PowerShell 命令）：
echo   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
echo 安装完成后重新双击本文件即可！

:end
pause
