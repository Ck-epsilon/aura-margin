@echo off
title Aura Margin
setlocal
cd /d "%~dp0backend"

if not exist ".venv\Scripts\python.exe" (
    echo Preparing the environment for the first run, this takes about a minute...
    python -m venv .venv
    if errorlevel 1 goto setup_failed
    ".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
    if errorlevel 1 goto setup_failed
)

".venv\Scripts\python.exe" run.py
if errorlevel 1 pause
exit /b 0

:setup_failed
echo.
echo Failed to prepare the environment. Python 3.11 or newer is required.
pause
exit /b 1
