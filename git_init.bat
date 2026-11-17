@echo off
rem Initialize git for this folder (safe to run again: does nothing if already initialized).
setlocal enabledelayedexpansion
cd /d "%~dp0"

where git >nul 2>nul
if errorlevel 1 (
  echo git was not found. Install Git for Windows first.
  pause
  exit /b 1
)

if exist ".git" (
  echo Already a git repository.
  git status --short --branch
  pause
  exit /b 0
)

git init -b main
if errorlevel 1 (
  echo git init failed.
  pause
  exit /b 1
)

rem Ask for name/email only if they are not set yet
for /f "delims=" %%a in ('git config user.name') do set GIT_NAME=%%a
if not defined GIT_NAME (
  set /p GIT_NAME=Your name for commits:
  git config user.name "!GIT_NAME!"
)
for /f "delims=" %%a in ('git config user.email') do set GIT_MAIL=%%a
if not defined GIT_MAIL (
  set /p GIT_MAIL=Your email for commits:
  git config user.email "!GIT_MAIL!"
)

git add -A
git commit -m "Initial commit"
echo.
echo Done. Use "git log" to see history.
pause
