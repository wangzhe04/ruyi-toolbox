@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo Preparing Ruyi ASR for Windows x64. Keep this window open.
echo Download about 5 GB. Leave at least 18 GB free on this drive.
set "UV_PYTHON_INSTALL_DIR=%~dp0tools\python"
set "UV_PYTHON_BIN_DIR=%~dp0tools\bin"
if not defined UV_CACHE_DIR set "UV_CACHE_DIR=%~dp0tools\cache\uv"
set "UV_HTTP_TIMEOUT=600"
set "VIRTUAL_ENV="
set "PYTHONHOME="
set "PYTHONPATH="
tools\uv.exe python install --no-config --no-bin --no-registry 3.11.15 || goto fail
tools\uv.exe run --no-config --no-project --managed-python --python 3.11.15 python -I -B -X utf8 -u tools\prepare.py || goto fail
if /I "%~1"=="register" call RuyiASR\Register.cmd unattended || goto fail
if /I not "%~1"=="unattended" pause
exit /b 0
:fail
echo Preparation failed. Check this output and retry Prepare.cmd.
if /I not "%~1"=="unattended" pause
exit /b 1
