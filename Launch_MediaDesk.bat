@echo off
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python 3 is not installed or not on PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/windows/
    echo and keep "tcl/tk and IDLE" ticked during setup.
    pause
    exit /b 1
)
%PY% -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
    echo MediaDesk needs Python 3.10 or newer with Tkinter.
    echo Re-run the Python installer, choose Modify, and tick "tcl/tk and IDLE".
    pause
    exit /b 1
)
%PY% MediaDesk.py
if errorlevel 1 pause
