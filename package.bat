@echo off
rem Build + make release files in dist\release:
rem   PDF1-VERSION-win64.zip   (app folder + install.bat / uninstall.bat)
rem   PDF1-VERSION-setup.exe   (only if Inno Setup 6 is installed)
cd /d "%~dp0"
call "%~dp0build.bat" nopause || exit /b 1
powershell -NoProfile -ExecutionPolicy Bypass -File installer\make_release.ps1 || exit /b 1
pause
