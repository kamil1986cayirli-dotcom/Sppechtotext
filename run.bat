@echo off
cd /d "%~dp0"
if not exist .venv call setup.bat
if not exist .venv exit /b 1
.venv\Scripts\python -m streamlit run app.py
