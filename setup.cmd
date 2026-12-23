@echo off
setlocal
cd /d "%~dp0"
call find-python.cmd
if errorlevel 1 goto fail
if "%~1"=="" goto guided
"%PY%" -S -B setup_harness.py %*
exit /b %errorlevel%
:guided
echo Handling Lab - portable Windows setup
echo This installs the track and optional Content Manager mode, then checks the harness.
echo It leaves existing matching content in place. Keep this folder after setup.
"%PY%" -S -B setup_harness.py install --mode
if errorlevel 1 goto fail
echo Setup complete. Use robot.cmd for automation or the Handling Lab mode for manual driving.
pause
exit /b 0
:fail
echo Setup stopped. See INSTALL.md for recovery.
if "%~1"=="" pause
exit /b 1
