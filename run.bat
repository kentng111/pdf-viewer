@echo off
rem Launch PDF1 (PDF viewer). You can also drop a PDF onto this file.
set "HERE=%~dp0"
if not exist "%HERE%.venv\Scripts\pythonw.exe" (
  echo .venv not found. Run setup.bat first.
  pause
  exit /b 1
)
start "" "%HERE%.venv\Scripts\pythonw.exe" "%HERE%main.py" %*
