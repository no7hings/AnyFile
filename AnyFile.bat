@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

title AnyFile

if not exist "python\python.exe" (
    echo.
    echo [AnyFile] 没有找到内置 Python：python\python.exe
    echo 请确认项目目录完整，不要单独移动 exe。
    echo.
    pause
    exit /b 1
)

rem MCP 客户端可直接用 AnyFile.bat --mcp 拉起 stdio 服务，不需要单独的 bat。
if /I "%~1"=="--mcp" (
    "python\python.exe" -m anyfile.mcp_server
    exit /b %errorlevel%
)

rem 当前机器的 QtWebEngine GPU 初始化会失败，默认走软件渲染。
rem 显卡驱动正常的话，可以删掉下面两行启用硬件加速。
if not defined QTWEBENGINE_CHROMIUM_FLAGS set QTWEBENGINE_CHROMIUM_FLAGS=--no-sandbox --disable-gpu
if not defined QT_OPENGL set QT_OPENGL=software

echo ============================================================
echo   AnyFile · 本地文件工作台
echo   正在启动桌面窗口（PySide6 + WebEngine）...
echo   资源目录：%~dp0资源文件夹
echo   关闭窗口即可退出。
echo ============================================================
echo.

"python\python.exe" desktop.py %*
if errorlevel 1 (
    echo.
    echo AnyFile 运行出错，请把上面的信息发给开发者。
    pause
)
