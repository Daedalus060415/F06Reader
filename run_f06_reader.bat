@echo off
setlocal
cd /d "%~dp0"

if not exist "f06_reader_app.py" (
  echo [F06 Reader] f06_reader_app.py was not found next to this .bat.
  pause
  exit /b 1
)

where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "f06_reader_app.py" %*
  exit /b 0
)

where python >nul 2>nul
if errorlevel 1 (
  echo [F06 Reader] Python was not found in PATH.
  echo Install Python 3.8+ with Tkinter, then run this file again.
  pause
  exit /b 1
)

echo [F06 Reader] pythonw was not found; starting with python and keeping the console open.
python "f06_reader_app.py" %*
if errorlevel 1 pause
