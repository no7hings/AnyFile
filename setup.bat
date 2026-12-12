@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title AnyFile Setup

echo ============================================
echo  AnyFile Setup
echo ============================================
echo.
echo This will create .venv and install:
echo   Flask, PySide6, imageio-ffmpeg
echo.
echo Python 3.10 - 3.13 is required.
echo.

if not exist "setup.py" goto :no_project

if exist ".venv\Scripts\python.exe" goto :run_venv

set "PY_CMD="
set "PY_ARGS="

for %%V in (3.12 3.13 3.11 3.10) do (
    if not defined PY_CMD (
        py -%%V -c "import sys, venv; raise SystemExit(0 if (3,10)<=sys.version_info[:2]<(3,14) else 1)" >nul 2>nul
        if not errorlevel 1 (
            set "PY_CMD=py"
            set "PY_ARGS=-%%V"
        )
    )
)

if not defined PY_CMD (
    python -c "import sys, venv; raise SystemExit(0 if (3,10)<=sys.version_info[:2]<(3,14) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD goto :no_python

echo Using Python:
%PY_CMD% %PY_ARGS% --version
echo.
%PY_CMD% %PY_ARGS% setup.py %*
if errorlevel 1 goto :failed
goto :success

:run_venv
echo Using existing virtual environment:
".venv\Scripts\python.exe" --version
echo.
".venv\Scripts\python.exe" setup.py %*
if errorlevel 1 goto :failed
goto :success

:success
echo.
echo ============================================
echo  Done. Double-click AnyFile.bat to start.
echo ============================================
echo.
pause
exit /b 0

:failed
echo.
echo Setup failed. Read the error above and try again.
echo.
pause
exit /b 1

:no_python
echo Python 3.10 - 3.13 was not found.
echo.
echo Install Python 3.12 from:
echo   https://www.python.org/downloads/windows/
echo.
echo During installation, enable "Add python.exe to PATH".
echo Then run setup.bat again.
echo.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:no_project
echo setup.py not found. Please run this file inside the AnyFile folder.
pause
exit /b 1
