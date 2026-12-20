@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=G:\amazon hackathon\kal-subah\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" scripts\parent_preview.py --ergo --collect --schools --review-ergo --port 8765
if errorlevel 1 pause
