@echo off
setlocal
cd /d "%~dp0"

if not exist "f06_reader_app.py" (
  echo [F06 Reader] f06_reader_app.py was not found next to this .bat.
  pause
  exit /b 1
)

where python >nul 2>nul
if errorlevel 1 (
  echo [F06 Reader] Python was not found in PATH.
  echo Install Python 3.8+ with Tkinter, then run this file again.
  pause
  exit /b 1
)

echo [F06 Reader] debug launch: the console will show Python errors.
python "f06_reader_app.py" %*
set "CODE=%errorlevel%"
echo.
echo [F06 Reader] exit code: %CODE%
pause
exit /b %CODE%
