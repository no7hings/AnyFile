#!/usr/bin/env python
"""AnyFile 桌面版：PySide6 + QWebEngineView 渲染网页，QDockWidget 管理子面板。

用法：
    python desktop.py                 # 默认资源文件夹
    python desktop.py --root D:\\Files
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import re
import socket
import struct
import sys
import threading
import platform
import time
import urllib.error
import urllib.request
from pathlib import Path

# 默认软件渲染；允许外部环境变量覆盖。放在 Qt/PySide6 初始化之前。
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
os.environ.setdefault("QT_OPENGL", "software")

# pythonw.exe 没有控制台：把 stdout/stderr 指向空设备，避免 print 和 Werkzeug 日志报错。
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

try:
    from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRect, QRectF, QSettings, QSize, QSizeF, Qt, QTimer, QUrl
    from PySide6.QtGui import (
        QAction,
        QDesktopServices,
        QDragEnterEvent,
        QDragMoveEvent,
        QDrag,
        QDropEvent,
        QColor,
        QCursor,
        QFont,
        QIcon,
        QKeySequence,
        QLinearGradient,
        QPainter,
        QPalette,
        QPen,
        QPixmap,
        QPolygonF,
        QShortcut,
    )
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import (
        QAbstractButton,
        QAbstractItemView,
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QDockWidget,
        QFileDialog,
        QFrame,
        QGraphicsScene,
        QGraphicsView,
        QGridLayout,
        QHBoxLayout,
        QLineEdit,
        QHeaderView,
        QInputDialog,
        QLabel,
        QLayout,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QMenu,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QStackedWidget,
        QSplitter,
        QSplitterHandle,
        QSlider,
        QStyle,
        QStyledItemDelegate,
        QToolButton,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )
except ImportError:  # pragma: no cover - 仅在依赖缺失时触发
    print("缺少 PySide6，请先运行：python\\python.exe -m pip install PySide6", file=sys.stderr)
    raise SystemExit(1)

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QGraphicsVideoItem, QVideoWidget

    MULTIMEDIA_AVAILABLE = True
except ImportError:  # pragma: no cover - 仅在缺少 QtMultimedia 时触发
    MULTIMEDIA_AVAILABLE = False

from werkzeug.serving import make_server

from anyfile import __version__, create_app
from anyfile.config import EXTENSIONS, KIND_LABELS, data_dir, media_root_from_env
from anyfile.desktop_utils import (
    build_icon,
    configured_follow_system,
    configured_theme,
    configured_ui_scale,
    copy_file_to_clipboard,
    find_subtitle_file,
    fmt_time,
    human_size,
    parse_subtitle_file,
    system_scale_factor,
)
from anyfile.desktop_widgets import CapsuleSwitch
from anyfile.desktop_sidebar import (
    CategoryTree,
    SidebarSplitter,
    SidebarSplitterHandle,
    TagChip,
    TagGroupHeader,
    TagGroupSection,
)
from anyfile.desktop_settings import (
    RootCard,
    RootFilterDialog,
    SettingsDialog,
)
from anyfile.desktop_window import AnyFileWindow
from anyfile.desktop_player import (
    CirclePlayButton,
    LoadingPulse,
    PlayerLoadingOverlay,
    PlayerWindow,
    SeekSlider,
    VolumePopup,
)
from anyfile.desktop_widgets import (
    CategoryDelegate,
    DetailPanel,
    DetailScrollArea,
    DockTitleBar,
    FlowLayout,
    TagEditDialog,
)
from anyfile.desktop_instance import DesktopInstance
from anyfile.logging_setup import configure_logging
from anyfile.desktop_theme import (
    PLAYER_QSS,
    QSS,
    apply_theme_to_app,
    get_ui_theme,
    is_dark,
    theme_color,
    theme_palette,
    themed_qss,
)

APP_NAME = "AnyFile"

APP_VERSION = "1.0"

JS_STATE = "window.anyfileState ? JSON.stringify(window.anyfileState) : ''"






def find_port(preferred: int) -> int:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", preferred))
        return preferred
    except OSError:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])















































































def show_startup_error(message: str) -> None:
    """启动失败时用系统消息框提示，避免 pythonw/控制台一闪而过。"""
    try:
        ctypes.windll.user32.MessageBoxW(None, message, "AnyFile - 启动失败", 0x10)
    except Exception:  # noqa: BLE001
        pass


def main(argv: list[str] | None = None, *, qt_app=None, splash=None) -> int:
    parser = argparse.ArgumentParser(description="AnyFile 桌面版")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--port", type=int, default=8848)
    parser.add_argument(
        "--allow-multiple",
        action="store_true",
        help="仅测试环境生效：允许启动多个主窗口",
    )
    parser.add_argument("--screenshot", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "--screenshot-mode",
        default="grid",
        choices=["grid", "video", "image", "audio", "file", "selected", "settings", "muted", "detailmenu", "sortmenu", "pagemenu", "selectall"],
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args(argv)
    configure_logging()
    logging.getLogger("anyfile").info(
        "桌面版启动：root=%s port=%s", args.root, args.port
    )

    explicit_root = Path(args.root).expanduser().resolve() if args.root else None

    if qt_app is None:
        ui_scale = configured_ui_scale()
        follow_system = configured_follow_system()
        if "QT_SCALE_FACTOR" not in os.environ:
            system_scale = system_scale_factor()
            base = ui_scale / 100.0
            factor = base if follow_system else base / system_scale
            if abs(factor - 1.0) > 0.001:
                os.environ["QT_SCALE_FACTOR"] = f"{factor:.4f}"

        qt_app = QApplication(sys.argv[:1])
        qt_app.setApplicationName(APP_NAME)
        qt_app.setApplicationDisplayName("")
        qt_app.setStyle("Fusion")

    instance = None
    allow_multiple = bool(
        args.allow_multiple and os.environ.get("ANYFILE_TESTING") == "1"
    )
    if not args.screenshot and not allow_multiple:
        instance = DesktopInstance()
        if not instance.primary:
            # 已经有主窗口：通知它到前台，然后立即退出，避免第二个进程碰数据库。
            if splash is not None:
                splash.close()
            return 0

    apply_theme_to_app(qt_app, configured_theme())
    if splash is None and not args.screenshot:
        from anyfile.desktop_splash import StartupSplash

        splash = StartupSplash()
        splash.show()
        QApplication.processEvents()
    if splash is not None:
        splash.set_progress(15, "正在加载本地数据…")

    try:
        if splash is not None:
            splash.set_progress(35, "正在启动本地服务…")
        app = create_app(root=explicit_root)
    except OSError as exc:
        if instance is not None:
            instance.close()
        if splash is not None:
            splash.close()
        logging.getLogger("anyfile").exception("桌面版创建应用失败")
        print(f"[AnyFile] 启动失败：{exc}", file=sys.stderr)
        show_startup_error(str(exc))
        return 1
    library = app.extensions["library"]

    if splash is not None:
        splash.set_progress(50, "正在准备界面…")
    port = find_port(args.port)
    server = make_server("127.0.0.1", port, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    logging.getLogger("anyfile").info("桌面版服务已启动：%s", base_url)
    print(f"[mcp] {base_url}/mcp", flush=True)

    if splash is not None:
        splash.set_progress(62, "正在创建主窗口…")
    window = AnyFileWindow(base_url, library.root)
    window.server = server
    if not args.screenshot:
        window.desktop_bridge = library.desktop_bridge
        library.desktop_bridge.attach()
        bridge_timer = QTimer(window)
        bridge_timer.setInterval(120)
        bridge_timer.timeout.connect(window.poll_desktop_bridge)
        bridge_timer.start()
        window._desktop_bridge_timer = bridge_timer
    if not args.screenshot:
        screen = qt_app.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            max_width = int(available.width() * 0.96)
            max_height = int(available.height() * 0.94)
            if window.width() > max_width or window.height() > max_height:
                window.resize(
                    min(window.width(), max_width),
                    min(window.height(), max_height),
                )
    if args.screenshot:
        # 截图时置顶，避免被其他窗口遮挡导致抓屏失败
        window.setWindowFlag(Qt.WindowStaysOnTopHint, True)

    splash_state = {"done": False}

    def finish_splash(ok: bool = True) -> None:
        if splash is None or splash_state["done"]:
            return
        splash_state["done"] = True
        splash.set_progress(
            100, "加载完成" if ok else "正在进入窗口…"
        )
        QTimer.singleShot(250, splash.close)

    if splash is not None:
        window._startup_splash = splash

        def on_load_progress(value: int) -> None:
            if not splash_state["done"]:
                splash.set_progress(78 + int(value * 0.2), "正在加载界面…")

        window.view.loadProgress.connect(on_load_progress)
        window.view.loadFinished.connect(finish_splash)
        QTimer.singleShot(20000, lambda: finish_splash(False))
        qt_app.aboutToQuit.connect(splash.close)

    def activate_window() -> None:
        if window.isMinimized():
            window.showNormal()
        else:
            window.show()
        window.raise_()
        window.activateWindow()
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.SetForegroundWindow(int(window.winId()))
            except Exception:  # noqa: BLE001
                pass

    if instance is not None:
        instance.activation_requested.connect(activate_window)
        if instance.take_pending_activation():
            QTimer.singleShot(0, activate_window)

    window.show()
    if splash is not None and not splash_state["done"]:
        splash.set_progress(78, "正在加载界面…")

    if args.screenshot:
        target = Path(args.screenshot)
        target.parent.mkdir(parents=True, exist_ok=True)

        if args.screenshot_mode != "grid":
            if args.screenshot_mode == "sortmenu":
                script = "document.querySelector('.sort-trigger')?.click()"
            elif args.screenshot_mode == "pagemenu":
                script = "document.querySelector('.page-select-trigger')?.click()"
            elif args.screenshot_mode == "selectall":
                script = "window.dispatchEvent(new KeyboardEvent('keydown', {key: 'a', ctrlKey: true, bubbles: true, cancelable: true}))"
            elif args.screenshot_mode == "settings":
                script = "window.anyfile && window.anyfile.openSettings()"
            elif args.screenshot_mode == "detailmenu":
                script = "document.querySelector('.card.kind-video')?.click()"
                QTimer.singleShot(
                    4200,
                    lambda: window.detail.menu.popup(
                        window.detail.menu_button.mapToGlobal(window.detail.menu_button.rect().bottomLeft())
                    ),
                )
                QTimer.singleShot(5500, lambda: window.detail.menu.grab().save("docs/detail-menu.png"))
            elif args.screenshot_mode == "muted":
                script = "window.anyfile && window.anyfile.setMuted(true)"
            else:
                selector = {
                    "video": ".card.kind-video",
                    "image": ".card.kind-image",
                    "audio": ".card.kind-audio",
                    "file": ".card.kind-document",
                    "selected": ".card.kind-video",
                }[args.screenshot_mode]
                if args.screenshot_mode == "selected":
                    # 单击选中：验证右侧详情面板
                    script = f"document.querySelector('{selector}')?.click()"
                else:
                    # 双击打开：验证播放器 / 预览弹窗
                    script = (
                        f"const el = document.querySelector('{selector}');"
                        "el && el.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));"
                    )
            QTimer.singleShot(3000, lambda: window.run_js(script))

        def capture() -> None:
            window.raise_()
            window.activateWindow()
            screen = window.screen()
            shot = screen.grabWindow(int(window.winId())) if screen else QPixmap()
            if shot.isNull():
                shot = window.grab()
            saved = shot.save(str(target))
            web_target = target.with_name(f"{target.stem}-web.png")
            window.view.grab().save(str(web_target))
            print(f"[screenshot] {saved} -> {target} / {web_target}", flush=True)
            qt_app.quit()

        QTimer.singleShot(6500, capture)

    exit_code = qt_app.exec()
    if instance is not None:
        instance.close()
    content_search = app.extensions.get("content_search")
    if content_search is not None:
        try:
            content_search.cancel_all()
        except Exception:  # noqa: BLE001
            pass
    server.shutdown()
    thread.join(timeout=3)
    library.close()
    return exit_code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        import traceback

        logging.getLogger("anyfile").exception("AnyFile 启动失败")
        traceback.print_exc()
        show_startup_error(f"AnyFile 启动失败：\n{exc}")
        raise SystemExit(1) from exc

