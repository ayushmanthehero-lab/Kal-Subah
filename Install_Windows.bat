@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3.12 -m venv .venv
if errorlevel 1 python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail
:install
".venv\Scripts\python.exe" -m pip install -r requirements-windows.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "import fastapi,uvicorn,boto3,awscrt,pypdf,cryptography"
if errorlevel 1 goto fail
echo Installed. Starting local checks without Bedrock.
call Start_Checked_Parents.bat
exit /b 0
:fail
echo Install 64-bit Python 3.12 from python.org with the Python launcher. Check your internet connection and retry.
pause
exit /b 1
