@echo off
title AIBark Server
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

echo ============================================================
echo   AIBark Server - Local Run
echo ============================================================
echo.

REM --- Check Python ---
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.12+
    pause
    exit /b 1
)
for /f "tokens=*" %%i in ('python --version 2^>^&1') do echo [INFO] Found %%i

REM --- Install dependencies ---
echo.
echo [INFO] Installing dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency install failed
    pause
    exit /b 1
)

REM --- Start server ---
echo.
echo [INFO] Starting AIBark server on http://0.0.0.0:8000
echo [INFO] Config dir: ./config  (auto-created on first run)
echo [INFO] Data dir:   ./data    (auto-created on first run)
echo [INFO] Press Ctrl+C to stop
echo.
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload

pause
 --port 8000 --reload

pause
