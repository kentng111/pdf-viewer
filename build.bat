@echo off
rem Build dist\PDF1\PDF1.exe with PyInstaller (version comes from pdfviewer\__init__.py).
cd /d "%~dp0"
.venv\Scripts\python tools\make_version_info.py || exit /b 1
call shellthumb\build.bat || exit /b 1
.venv\Scripts\python -m PyInstaller --noconfirm --clean pdfviewer.spec || exit /b 1
echo.
echo Done: dist\PDF1\PDF1.exe
if /i not "%~1"=="nopause" pause
