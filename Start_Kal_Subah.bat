@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
where py >nul 2>nul
if errorlevel 1 goto missing_python
py -3.13 -c "import sys" >nul 2>nul
if errorlevel 1 goto use312
py -3.13 -m venv .venv
if errorlevel 1 goto failed
goto install
:use312
py -3.12 -m venv .venv
if errorlevel 1 goto missing_python
:install
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if errorlevel 1 goto failed
.venv\Scripts\python.exe scripts\run_local.py --open-browser
if errorlevel 1 goto failed
exit /b 0
:missing_python
echo Install Python 3.13 or 3.12 with the Windows Python launcher.
pause
exit /b 1
:failed
echo Startup failed. See START_HERE.md and the error above.
pause
exit /b 1
