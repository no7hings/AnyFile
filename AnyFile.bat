@echo off
setlocal EnableExtensions
cd /d "%~dp0"

title AnyFile

rem A Low-integrity launcher would still start AnyFile at Low integrity even
rem when the executable itself is Medium. Shell integration needs Medium.
whoami /groups | findstr /I /C:"S-1-16-4096" >nul
if not errorlevel 1 goto low_integrity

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

set "CURRENT_PYW="
if exist ".venv\Scripts\pythonw.exe" set "CURRENT_PYW=.venv\Scripts\pythonw.exe"
if not defined CURRENT_PYW if exist "python\pythonw.exe" set "CURRENT_PYW=python\pythonw.exe"

rem Windows starts a process at min(user integrity, executable integrity).
rem A Low-labelled pythonw.exe in a sandbox/workspace therefore still runs Low.
icacls "%CURRENT_PYW%" 2>nul | findstr /I /C:"Low Mandatory Level" >nul
if not errorlevel 1 goto relocate

wscript.exe //nologo "%~dp0AnyFile.vbs" %*
if not errorlevel 1 exit /b 0
echo.
echo AnyFile failed to start. See the message above.
pause
exit /b 1

:relocate
if not exist "python\pythonw.exe" (
    echo.
    echo [AnyFile] The bundled python runtime is required to build a
    echo Medium-integrity copy. Please keep the python folder complete.
    echo.
    pause
    exit /b 1
)

set "APP_DIR=%LOCALAPPDATA%\AnyFile\app"

rem Avoid syncing over a running copy: loaded DLLs/EXEs are locked.
rem Check AnyFile's health endpoint instead of any netstat line mentioning
rem port 8848; TIME_WAIT sockets would otherwise false-positive forever.
powershell.exe -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; try { $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8848/api/health' -TimeoutSec 2; if ($health.ok -eq $true -and $health.mcp_url) { exit 0 } } catch {}; exit 1" >nul 2>&1
if not errorlevel 1 goto app_running

if not exist "%APP_DIR%" mkdir "%APP_DIR%"
if not exist "%APP_DIR%\python\pythonw.exe" (
    echo.
    echo [AnyFile] First run: syncing AnyFile to a normal user directory...
    echo   %APP_DIR%
    echo This copies the app and bundled Python once; it may take a moment.
    echo.
)

robocopy "%CD%" "%APP_DIR%" /E /MT:16 /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD dist build .git .venv __pycache__ .pytest_cache /XF *.pyc *.pyo *.log
if errorlevel 8 goto copy_failed

icacls "%APP_DIR%\python\pythonw.exe" 2>nul | findstr /I /C:"Low Mandatory Level" >nul
if not errorlevel 1 goto copied_low

cd /d "%APP_DIR%"
wscript.exe //nologo "%APP_DIR%\AnyFile.vbs" %*
if not errorlevel 1 exit /b 0
echo.
echo AnyFile failed to start. See the message above.
pause
exit /b 1

:low_integrity
echo.
echo [AnyFile] This launcher is running at Low integrity.
echo Windows would start AnyFile at Low integrity too, so Explorer/Shell
echo integration cannot open folders. Please double-click AnyFile.bat in
echo File Explorer (or a normal desktop shortcut), not from a DSH terminal.
echo.
pause
exit /b 1

:app_running
echo.
echo [AnyFile] AnyFile is already running.
echo It may be minimized to the system tray. Restore it from the tray icon,
echo or right-click the tray icon and choose the exit item, then run this launcher again.
echo The new copy must start as a Medium-integrity process for folder opening to work.
echo.
pause
exit /b 1

:copy_failed
echo.
echo [AnyFile] Could not sync the app copy to:
echo   %APP_DIR%
echo Close AnyFile and try again.
echo.
pause
exit /b 1

:copied_low
echo.
echo [AnyFile] The copied pythonw.exe is still marked Low integrity.
echo Please run this launcher from a normal Medium-integrity Explorer
echo session, and try again.
echo.
pause
exit /b 1
