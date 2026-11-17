@echo off
rem Run all model tests, then the offscreen GUI tests (OK / NG lines).
cd /d "%~dp0.."
for %%f in (tests\test_*.py) do .venv\Scripts\python %%f
set QT_QPA_PLATFORM=offscreen
for %%f in (tests\gui\gui*.py) do (
  echo == %%f
  .venv\Scripts\python %%f | findstr /B /C:"OK " /C:"NG "
)
pause
