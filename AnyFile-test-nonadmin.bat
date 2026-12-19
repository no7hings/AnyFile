@echo off
setlocal EnableExtensions
cd /d "%~dp0"

title AnyFile - non-admin test

rem DSH's workspace-write labels files Low. Windows runs an executable at the
rem minimum of the user integrity and the executable file integrity, so files
rem inside the workspace must be copied to a normal user directory and launched
rem from there. This launcher must itself be started from a medium-integrity
rem context (double-click in File Explorer), not from a DSH tool process.

whoami /groups | findstr /I /C:"S-1-16-12288" >nul
if not errorlevel 1 goto elevated
whoami /groups | findstr /I /C:"S-1-16-8192" >nul
if not errorlevel 1 goto medium
whoami /groups | findstr /I /C:"S-1-16-4096" >nul
if not errorlevel 1 goto low
goto unknown

:medium
set "TEST_BASE=%LOCALAPPDATA%\AnyFileMediumTest"
set "TEST_APP=%TEST_BASE%\app"
set "TEST_ROOT=%TEST_BASE%\root"
set "ANYFILE_TESTING=1"
set "ANYFILE_DATA=%TEST_BASE%\data"

echo.
echo Launcher integrity: Medium
echo Copying AnyFile to a normal user directory...
echo   %TEST_APP%
echo This is about 850 MB on the first run; it may take a little while.
echo.

if not exist "%TEST_BASE%" mkdir "%TEST_BASE%"
if not exist "%TEST_APP%" mkdir "%TEST_APP%"
robocopy "%CD%" "%TEST_APP%" /E /MT:16 /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD dist build .git .venv __pycache__ .pytest_cache /XF *.pyc *.pyo *.log
if errorlevel 8 goto copy_failed

icacls "%TEST_APP%\python\pythonw.exe" 2>nul | findstr /I /C:"Low Mandatory Level" >nul
if not errorlevel 1 goto copied_low

if not exist "%TEST_ROOT%" mkdir "%TEST_ROOT%"
if not exist "%TEST_ROOT%\test-open.txt" (
    >"%TEST_ROOT%\test-open.txt" echo AnyFile non-admin open test file.
)
if exist "%TEST_APP%\Cover.jpg" if not exist "%TEST_ROOT%\test-image.jpg" copy /y "%TEST_APP%\Cover.jpg" "%TEST_ROOT%\test-image.jpg" >nul 2>&1
if not exist "%TEST_ROOT%\folder\test.txt" (
    mkdir "%TEST_ROOT%\folder" >nul 2>&1
    >"%TEST_ROOT%\folder\test.txt" echo AnyFile non-admin reveal test file.
)

echo.
echo Starting AnyFile non-admin test instance...
echo   URL : http://127.0.0.1:8869
echo   App : %TEST_APP%
echo   Data: %ANYFILE_DATA%
echo.
timeout /t 2 >nul

cd /d "%TEST_APP%"
start "" "%TEST_APP%\python\pythonw.exe" "%TEST_APP%\desktop.py" --root "%TEST_ROOT%" --port 8869 --allow-multiple
exit /b 0

:elevated
echo.
echo [AnyFile test] This launcher is running as administrator (High integrity).
echo The non-admin test needs a standard, medium-integrity launch.
echo Close AnyFile and double-click this file in File Explorer, without
echo "Run as administrator".
echo.
pause
exit /b 1

:low
echo.
echo [AnyFile test] This launcher is running at Low integrity.
echo Windows will start AnyFile at Low integrity too, where Explorer and
echo Shell COM cannot open folders. This is why the previous test failed.
echo.
echo Press Win+E, open this folder in File Explorer, and double-click this
echo file there. Do not launch it from a DSH terminal or low-integrity tool.
echo.
pause
exit /b 1

:unknown
echo.
echo [AnyFile test] Could not determine the current integrity level.
echo Please double-click this file in File Explorer as a standard user.
echo.
pause
exit /b 1

:copy_failed
echo.
echo [AnyFile test] Copy failed. Close the test instance and try again.
echo Destination: %TEST_APP%
echo.
pause
exit /b 1

:copied_low
echo.
echo [AnyFile test] The copied pythonw.exe is still marked Low integrity.
echo Copying must be done by a medium-integrity process. Close this window,
echo then double-click the original file in File Explorer.
echo.
pause
exit /b 1
