@echo off
cd /d "%~dp0"
if not exist .venv call setup.bat
if not exist .venv exit /b 1
.venv\Scripts\python -m uvicorn api:app --port 8600 %*
