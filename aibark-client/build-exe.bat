@echo off
title AIBark Client - EXE Build
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

echo ============================================================
echo   AIBark Client - PyInstaller EXE Build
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

REM --- Check PyInstaller ---
echo.
echo [INFO] Checking PyInstaller...
pip show pyinstaller >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing PyInstaller...
    pip install pyinstaller
    if errorlevel 1 (
        echo [ERROR] PyInstaller install failed
        pause
        exit /b 1
    )
)

REM --- Install dependencies ---
echo [INFO] Installing project dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency install failed
    pause
    exit /b 1
)

REM --- Build with spec file ---
echo.
echo [INFO] Building AIBark Client...
echo.
pyinstaller aibark-client.spec --clean
if errorlevel 1 (
    echo.
    echo [ERROR] Build failed!
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Build completed!
echo ============================================================
echo.
echo   Output: dist\aibark.exe
echo.
echo   Usage (GUI mode):
echo     aibark.exe
echo.
echo   Usage (CLI mode):
echo     aibark.exe list -g news -n 10
echo     aibark.exe groups
echo     aibark.exe sync --full
echo.

pause
