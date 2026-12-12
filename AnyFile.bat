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

if not defined QTWEBENGINE_CHROMIUM_FLAGS set QTWEBENGINE_CHROMIUM_FLAGS=--no-sandbox --disable-gpu
if not defined QT_OPENGL set QT_OPENGL=software

echo ============================================================
echo   AnyFile - local file workspace
echo   Starting desktop (PySide6 + WebEngine)...
echo   Close the window to exit.
echo ============================================================
echo.

"python\python.exe" desktop.py %*
if errorlevel 1 (
    echo.
    echo AnyFile failed to start. See the message above.
    pause
)
