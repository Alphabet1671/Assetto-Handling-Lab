@echo off
setlocal
cd /d "%~dp0"
call find-python.cmd
if errorlevel 1 exit /b 1
if /i "%~1"=="gui" (
  "%PY%" -S -B run.py cm
  exit /b
)
if "%~1"=="" (
  "%PY%" -S -B run.py list
  echo.
  echo Enter a test name above. CSP runs automatically. Hold F9 to abort.
  set "TEST="
  set "SURFACE_MU="
  set /p "TEST=Test name (or mu for grip only): "
  set /p "SURFACE_MU=Surface factor (Enter keeps current): "
  goto interactive
)
"%PY%" -S -B run.py %*
exit /b %errorlevel%
:interactive
set "ACTION=auto"
if /i "%TEST%"=="mu" (
  set "ACTION=mu"
  set "TEST=ramp"
)
if not defined TEST set "TEST=ramp"
if defined SURFACE_MU (
  "%PY%" -S -B run.py %ACTION% "%TEST%" --mu "%SURFACE_MU%"
) else (
  "%PY%" -S -B run.py %ACTION% "%TEST%"
)
pause
