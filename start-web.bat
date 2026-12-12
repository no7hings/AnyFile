@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

title AnyFile 网页版

if not exist "python\python.exe" (
    echo.
    echo [AnyFile] 没有找到内置 Python：python\python.exe
    echo.
    pause
    exit /b 1
)

echo ============================================================
echo   AnyFile · 网页版
echo   启动后会自动打开浏览器：http://127.0.0.1:8848/
echo   按 Ctrl+C 停止服务。
echo ============================================================
echo.

"python\python.exe" app.py --open %*

echo.
pause
