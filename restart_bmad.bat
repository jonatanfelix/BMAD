@echo off
title BMAD Launcher
color 0b

echo.
echo ===================================================
echo      BMAD v3.1.0 - AUDIO & VIDEO GENERATOR
echo ===================================================
echo.
echo [1/4] Stopping existing processes...
echo       (Closing all python.exe to clear Port 5000)
taskkill /F /IM python.exe /T 2>nul
timeout /t 2 /nobreak >nul

echo.
echo [2/4] Starting BMAD Web Server...
start "BMAD Web Server" cmd /k "python ui/app.py"

echo.
echo [3/4] Starting BMAD Worker...
start "BMAD Worker" cmd /k "python runner.py"

echo.
echo [4/4] Opening Dashboard...
timeout /t 3 /nobreak >nul
start http://localhost:5000

echo.
echo ===================================================
echo      BMAD IS RUNNING!
echo ===================================================
echo      - Web Server Window: DO NOT CLOSE
echo      - Worker Window: DO NOT CLOSE
echo.
echo      To STOP: Run this script again or close windows.
echo.
pause
