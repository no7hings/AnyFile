@echo off
setlocal
cd /d "%~dp0"

title AnyFile

rem AnyFile needs to escape the parent's restricted process context for Shell
rem integration. Re-launch through UAC when not already elevated.
fltmc >nul 2>&1
if errorlevel 1 (
    echo Requesting administrator permission...
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0AnyFile.elevate.ps1"
    if errorlevel 1 (
        echo.
        echo [AnyFile] Administrator permission was not granted.
        pause
        exit /b 1
    )
    exit /b 0
)

if not exist ".venv\Scripts\pythonw.exe" if not exist "python\pythonw.exe" (
    echo.
    echo [AnyFile] runtime not installed.
    echo Please double-click setup.bat first.
    echo.
    pause
    exit /b 1
)

if not exist "AnyFile.vbs" (
    echo.
    echo [AnyFile] AnyFile.vbs not found.
    echo Please keep the project folder complete.
    echo.
    pause
    exit /b 1
)

wscript.exe //nologo "%~dp0AnyFile.vbs" %*
if not errorlevel 1 exit /b 0
if errorlevel 1 (
    echo.
    echo AnyFile failed to start. See the message above.
    pause
)
