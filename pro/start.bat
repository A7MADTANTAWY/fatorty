@echo off
title Super Boss POS - Offline Local System
color 0B
echo =================================================================
echo             SUPER BOSS POS - LOCAL OFFLINE REGISTER             
echo =================================================================
echo.
echo [*] Checking local environment dependencies...
python -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [!] Failed to install python libraries automatically.
    echo [!] Please make sure Python is installed and added to PATH variables.
    pause
    exit /b
)

echo.
echo [*] Launching POS Server on http://127.0.0.1:5000...
echo [*] Opening default web browser shortly...
start "" "http://127.0.0.1:5000"

python app.py
pause
