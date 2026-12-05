@echo off
setlocal
set "PID_FOUND="
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":17860 " ^| findstr "LISTENING"') do set "PID_FOUND=%%p"

if not defined PID_FOUND (
    echo Aura Margin is not running on port 17860.
    timeout /t 2 >nul 2>&1
    exit /b 0
)

taskkill /PID %PID_FOUND% /F >nul 2>&1
echo Aura Margin stopped.
timeout /t 2 >nul 2>&1
exit /b 0
