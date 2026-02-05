@echo off
title BMAD Launcher
color 0b
chcp 65001 >nul

echo.
echo ===================================================
echo      BMAD v3.1.0 - AUDIO & VIDEO GENERATOR
echo ===================================================
echo.

echo [0/4] Setting Working Directory...
cd /d "%~dp0"
echo CWD: %CD%

:: Detect Virtual Environment
set PYTHON_EXEC=python
set BMAD_DIR=%~dp0
if exist "%BMAD_DIR%venv\Scripts\python.exe" (
    echo [INFO] Using Virtual Environment (venv)
    set PYTHON_EXEC=%BMAD_DIR%venv\Scripts\python.exe
) else if exist "%BMAD_DIR%.venv\Scripts\python.exe" (
    echo [INFO] Using Virtual Environment (.venv)
    set PYTHON_EXEC=%BMAD_DIR%.venv\Scripts\python.exe
) else (
    echo [WARNING] Using System Python (Ensure dependencies are installed)
)

echo [1/4] Stopping existing processes...
echo       (Closing all python.exe to clear Port 5000)
taskkill /F /IM python.exe /T 2>nul
timeout /t 2 /nobreak >nul

echo.
echo [2/5] Starting BMAD Web Server (Backend)...
start "BMAD Backend" cmd /k "chcp 65001 >nul && cd /d "%BMAD_DIR%ui" && "%PYTHON_EXEC%" app.py"

echo.
echo [3/5] Starting BMAD Worker (Queue Processor)...
start "BMAD Worker" cmd /k "chcp 65001 >nul && cd /d "%BMAD_DIR%" && "%PYTHON_EXEC%" runner.py"

echo.
echo [4/5] Starting BMAD Telegram Bot...
start "BMAD Telegram" cmd /k "chcp 65001 >nul && cd /d "%BMAD_DIR%" && "%PYTHON_EXEC%" modules\telegram_service.py"

echo.
echo [5/5] Starting BMAD React Frontend...
start "BMAD Frontend" cmd /k "cd /d "%BMAD_DIR%ui\frontend" && npm run dev"

echo.
echo ====================================
echo    System Restarted!
echo    - Window 1: Flask Backend (5000)
echo    - Window 2: Queue Worker
echo    - Window 3: Telegram Bot
echo    - Window 4: React Frontend (5173)
echo ====================================
echo.
echo Opening Dashboard...
timeout /t 5 /nobreak >nul
start http://localhost:5173
pause
