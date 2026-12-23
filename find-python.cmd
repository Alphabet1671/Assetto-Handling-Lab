@echo off
rem Called from the project folder. Only a local override may point to a private interpreter.
set "PY=%AC_ROBOT_PYTHON%"
if not defined PY if exist python.local set /p "PY="<python.local
if not defined PY for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PY=%%P"
if not defined PY set "PY=python.exe"
"%PY%" -S -B -c "import sys; sys.exit(0 if sys.version_info >= (3,11) and sys.maxsize > 2**32 else 1)" >nul 2>&1
if errorlevel 1 (
  echo Install 64-bit Python 3.11 or newer, or set AC_ROBOT_PYTHON to python.exe.
  echo See INSTALL.md for setup instructions.
  exit /b 1
)
exit /b 0
