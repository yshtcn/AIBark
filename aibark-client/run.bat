@echo off
title AIBark Client
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

echo ============================================================
echo   AIBark Client - Local Run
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

REM --- Check config ---
if not exist "config\client.json" (
    echo.
    echo [WARN] config\client.json not found!
    echo [WARN] Please copy config\client.json from the sample and edit:
    echo          - server_url: your AIBark server address
    echo          - user_key:   your AU_ user key
    echo.
)

REM --- Start client ---
echo.
echo [INFO] Starting AIBark client...
echo [INFO] The app will appear in the system tray.
echo.
python main.py %*

pause
