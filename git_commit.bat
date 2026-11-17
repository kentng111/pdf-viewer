@echo off
rem Commit all changes in this folder. Asks for a message (Enter = date and time).
setlocal enabledelayedexpansion
cd /d "%~dp0"

where git >nul 2>nul
if errorlevel 1 (
  echo git was not found. Install Git for Windows first.
  pause
  exit /b 1
)
if not exist ".git" (
  echo Not a git repository yet. Run git_init.bat first.
  pause
  exit /b 1
)

git add -A
git diff --cached --quiet
if not errorlevel 1 (
  echo No changes to commit.
  pause
  exit /b 0
)

echo Changes:
git status --short
echo.
set "MSG="
set /p MSG=Commit message (Enter = date and time): 
if not defined MSG set "MSG=update %date% %time:~0,5%"

git commit -m "!MSG!"
echo.
git log --oneline -5
pause
