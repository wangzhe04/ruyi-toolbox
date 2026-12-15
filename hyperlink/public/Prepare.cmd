@echo off
setlocal
cd /d "%~dp0" || exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Online\Prepare.ps1"
set "RC=%errorlevel%"
if not "%RC%"=="0" echo Preparation failed. Check the message above and rerun Prepare.cmd.
if /I not "%~1"=="unattended" pause
exit /b %RC%
