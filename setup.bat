@echo off
rem First-time setup: create venv and install requirements.
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv || exit /b 1
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
pause
