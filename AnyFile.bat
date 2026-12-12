@echo off
setlocal
cd /d "%~dp0"

title AnyFile

if not exist "python\python.exe" (
    echo.
    echo [AnyFile] python\python.exe not found.
    echo Please keep the project folder complete.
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

wscript //nologo "%~dp0AnyFile.vbs" %*
if errorlevel 1 (
    echo.
    echo AnyFile failed to start. See the message above.
    pause
)
