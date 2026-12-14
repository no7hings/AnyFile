"""桌面版轻量启动器：先显示加载窗口，再加载 WebEngine 和后端。"""

from __future__ import annotations

import os
import sys


def _configure_ui_scale() -> None:
    from anyfile.desktop_utils import (
        configured_follow_system,
        configured_ui_scale,
        system_scale_factor,
    )

    if "QT_SCALE_FACTOR" in os.environ:
        return
    ui_scale = configured_ui_scale()
    follow_system = configured_follow_system()
    system_scale = system_scale_factor()
    base = ui_scale / 100.0
    factor = base if follow_system else base / system_scale
    if abs(factor - 1.0) > 0.001:
        os.environ["QT_SCALE_FACTOR"] = f"{factor:.4f}"


def launch(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if any(arg in {"-h", "--help", "/?"} for arg in args):
        from anyfile.desktop_help import help_text, show_help_dialog

        # Windowed EXE / pythonw 没有控制台：用窗口显示帮助。
        if getattr(sys, "frozen", False) or sys.stdout is None:
            from PySide6.QtWidgets import QApplication

            from anyfile.desktop_theme import apply_theme_to_app
            from anyfile.desktop_utils import configured_theme

            qt_app = QApplication.instance() or QApplication(sys.argv[:1])
            qt_app.setApplicationName("AnyFile")
            try:
                apply_theme_to_app(qt_app, configured_theme())
            except Exception:  # noqa: BLE001
                pass
            show_help_dialog(None)
            return 0
        print(help_text())
        return 0

    # 截图模式不需要启动窗口，保持原有测试行为。
    if "--screenshot" in args:
        from anyfile.desktop_app import main

        return main(args)

    os.environ.setdefault(
        "QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu"
    )
    os.environ.setdefault("QT_OPENGL", "software")
    _configure_ui_scale()

    from PySide6.QtWidgets import QApplication

    from anyfile.desktop_splash import StartupSplash
    from anyfile.desktop_theme import apply_theme_to_app
    from anyfile.desktop_utils import configured_theme

    qt_app = QApplication(sys.argv[:1])
    qt_app.setApplicationName("AnyFile")
    qt_app.setApplicationDisplayName("")
    qt_app.setStyle("Fusion")
    apply_theme_to_app(qt_app, configured_theme())

    splash = StartupSplash()
    splash.set_progress(5, "正在准备运行环境…")
    splash.show()
    QApplication.processEvents()

    try:
        # QWebEngine、Flask 和数据库都放到启动窗口之后加载。
        from anyfile.desktop_app import main

        code = main(args, qt_app=qt_app, splash=splash)
    finally:
        if splash.isVisible():
            splash.close()
    return code
