@echo off
setlocal
rem CM runs its pre-drive command from Documents\Assetto Corsa.
"%SystemRoot%\System32\findstr.exe" /i /x /c:"__CM_CUSTOM_MODE=handling-lab" "cfg\race.ini" >nul 2>nul
if errorlevel 1 exit /b 0
cd /d "%~dp0"
if exist session-backup exit /b 0
call find-python.cmd
if errorlevel 1 exit /b 1
"%PY%" -E -S -B cm_worker.py --before-drive
exit /b %errorlevel%
