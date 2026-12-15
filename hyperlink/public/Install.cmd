@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
if not exist "Workbench\Start-Workbench.cmd" goto incomplete
if not exist "RuyiMotion\runtime\python.exe" goto incomplete
if not exist "RuyiASR\runtime\python.exe" goto incomplete
RuyiMotion\runtime\python.exe -I -B -X utf8 RuyiMotion\install.py register || goto fail
RuyiASR\runtime\python.exe -I -B -X utf8 RuyiASR\install.py register || goto fail
echo Registered Ruyi Motion Engine and Ruyi ASR. Open Workbench\Start-Workbench.cmd or restart Workbench.
if /I not "%~1"=="unattended" pause
exit /b 0
:incomplete
echo This directory is incomplete. Run Prepare.cmd on the online machine first.
:fail
echo Installation incomplete. Review the error above. No online repair attempted.
if /I not "%~1"=="unattended" pause
exit /b 1
