@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================
echo  AnyFile EXE builder
echo ============================================
echo.

if not exist "desktop.py" goto :no_project
if not exist "templates\index.html" goto :no_project
if not exist "static\js\app.js" goto :no_project

set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY goto :no_python

"%PY%" -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>nul
if errorlevel 1 goto :bad_python

"%PY%" -c "import PyInstaller" >nul 2>nul
if errorlevel 1 (
    echo [1/3] PyInstaller is not installed. Installing...
    "%PY%" -m pip install --disable-pip-version-check --upgrade "pyinstaller>=6.10,<7" -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 goto :pip_failed
) else (
    echo [1/3] PyInstaller found.
)

echo [2/3] Cleaning old build output...
if exist "build" rmdir /s /q "build"
if exist "dist\AnyFile" rmdir /s /q "dist\AnyFile"

set "ICON_ARG="
if exist "AnyFile.ico" set "ICON_ARG=--icon=AnyFile.ico"

echo [3/3] Building AnyFile.exe...
"%PY%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --windowed ^
    --uac-admin ^
    --onedir ^
    --name AnyFile ^
    --distpath "dist" ^
    --workpath "build" ^
    --specpath "build" ^
    --add-data "%CD%\templates;templates" ^
    --add-data "%CD%\static;static" ^
    --collect-all imageio_ffmpeg ^
    --hidden-import anyfile.desktop_launcher ^
    --hidden-import anyfile.desktop_app ^
    --hidden-import anyfile.desktop_splash ^
    --hidden-import anyfile.desktop_help ^
    --hidden-import anyfile.mcp_http ^
    --hidden-import anyfile.mcp_server ^
    --hidden-import PySide6.QtWebEngineCore ^
    --hidden-import PySide6.QtWebEngineWidgets ^
    --hidden-import PySide6.QtMultimedia ^
    --hidden-import PySide6.QtMultimediaWidgets ^
    %ICON_ARG% ^
    "desktop.py"

if errorlevel 1 goto :build_failed

rem build\AnyFile\AnyFile.exe is PyInstaller's intermediate launcher.
rem It has no _internal folder and must never be started by users.
if exist "build\AnyFile\AnyFile.exe" del /q "build\AnyFile\AnyFile.exe" >nul 2>nul

if exist "README.md" copy /y "README.md" "dist\AnyFile\README.md" >nul
if exist "docs" xcopy /E /I /Y /Q "docs" "dist\AnyFile\docs" >nul

echo.
echo ============================================
echo  Build completed
echo ============================================
echo.
echo Output:
echo   %CD%\dist\AnyFile\AnyFile.exe
echo.
echo Run AnyFile.exe from that folder. Keep the whole folder together.
echo User data is stored in %USERPROFILE%\.any-file
echo.
pause
exit /b 0

:no_python
echo ERROR: python\python.exe was not found.
echo Keep build_exe.bat in the AnyFile project folder.
goto :failed
:no_project
echo ERROR: desktop.py, templates or static files were not found.
echo Keep build_exe.bat in the AnyFile project folder.
goto :failed
:bad_python
echo ERROR: the bundled Python is not usable.
goto :failed
:pip_failed
echo ERROR: failed to install PyInstaller.
echo Check the network or install it manually with:
echo   python\python.exe -m pip install "pyinstaller>=6.10,<7"
goto :failed
:build_failed
echo ERROR: PyInstaller failed. See the messages above.
goto :failed
:failed
echo.
pause
exit /b 1
