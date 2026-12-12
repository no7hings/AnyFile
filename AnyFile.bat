@echo off
setlocal
cd /d "%~dp0"

title AnyFile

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
