@echo off
chcp 65001 >nul
setlocal
title 英文 OCR 文字提取
cd /d "%~dp0"
set "PYTHONUTF8=1"

if not exist ".venv\Scripts\python.exe" (
    echo [错误] 未找到虚拟环境 .venv，请先在项目目录执行 uv sync。
    pause
    exit /b 1
)

".venv\Scripts\python.exe" run.py %*
if errorlevel 1 (
    echo.
    echo 程序异常退出，请查看上方日志。
    pause
)
endlocal
