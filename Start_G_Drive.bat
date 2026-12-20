@echo off
setlocal
cd /d "%~dp0"
set "OLD=G:\amazon hackathon\kal-subah"
set "PRIOR=%OLD%\.data"
if exist "G:\amazon hackathon\parent\kal-subah\.data\kal_subah.sqlite3" set "PRIOR=G:\amazon hackathon\parent\kal-subah\.data"
set "CONF=%OLD%\.env"
if not exist "%OLD%\.venv\Scripts\python.exe" goto missing
if not exist "%CONF%" goto missing
set "DATA_DIR=%~dp0.data"
"%OLD%\.venv\Scripts\python.exe" scripts\run_local.py --port 8765 --open-browser --settings-file "%CONF%" --import-existing "%PRIOR%"
if errorlevel 1 pause
exit /b
:missing
echo Existing G: installation unavailable. See START_HERE.md for a fresh installation.
pause
