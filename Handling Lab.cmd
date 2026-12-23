@echo off
setlocal
cd /d "%~dp0"
call find-python.cmd
if errorlevel 1 (
  pause
  exit /b 1
)
"%PY%" -S -B run.py cm
if errorlevel 1 pause
