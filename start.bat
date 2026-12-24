@echo off
setlocal
title English Dictation and OCR Tool
cd /d "%~dp0"
set "PYTHONUTF8=1"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found. Run "uv sync" first.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" run.py %*
if errorlevel 1 (
    echo.
    echo The program exited with an error. See the log above.
    pause
)
endlocal
