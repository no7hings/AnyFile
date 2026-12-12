#!/usr/bin/env python
"""AnyFile 桌面版：PySide6 + QWebEngineView 渲染网页，QDockWidget 管理子面板。

用法：
    python desktop.py                 # 默认资源文件夹
    python desktop.py --root D:\\Files
"""

from __future__ import annotations

import argparse
import ctypes
import os
import json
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

APP_NAME = "AnyFile"

UI_THEME = "dark"
DELEGATE_COLORS = {
    "dark": {
        "pill": "#3a3150",
        "folder": "#8f8f96",
        "folder_empty": "#5f5f66",
        "text_sel": "#e9e1fa",
        "text": "#b9b9c0",
        "text_empty": "#7f7f85",
        "group_text": "#a2a2a8",
        "group_empty": "#6f6f75",
        "count": "#8f8f96",
        "count_empty": "#5f5f66",
        "group_count": "#7f7f85",
        "accent": "#b8a9dd",
        "line": "#3a3a3a",
    },
    "light": {
        "pill": "#e6e0f4",
        "folder": "#73737c",
        "folder_empty": "#a3a3ac",
        "text_sel": "#3f3260",
        "text": "#3c3c44",
        "text_empty": "#96969f",
        "group_text": "#4d4d56",
        "group_empty": "#8b8b94",
        "count": "#73737c",
        "count_empty": "#a3a3ac",
        "group_count": "#8b8b94",
        "accent": "#8a76bd",
        "line": "#d9d9e2",
    },
}


def theme_color(key: str) -> str:
    return DELEGATE_COLORS.get(UI_THEME, DELEGATE_COLORS["dark"]).get(
        key, DELEGATE_COLORS["dark"].get(key, "#8f8f96")
    )
APP_VERSION = "1.0"

JS_STATE = "window.anyfileState ? JSON.stringify(window.anyfileState) : ''"

QSS = """
QMainWindow, QDialog { background: #1f1f1f; }
QWidget { color: #f2f2f3; font-family: "Segoe UI", "Microsoft YaHei", sans-serif; font-size: 12px; }

QMenuBar { background: #1f1f1f; border-bottom: 1px solid #333333; padding: 2px 6px; }
QMenuBar::item { padding: 5px 10px; border-radius: 4px; background: transparent; }
QMenuBar::item:selected { background: rgba(184,169,221,0.14); color: #b8a9dd; }
QMenu { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 6px; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: rgba(184,169,221,0.14); color: #ffffff; }
QMenu::separator { height: 1px; background: #3a3a3a; margin: 5px 8px; }

QDockWidget { color: #b9b9c0; font-size: 12px; background: #1f1f1f; titlebar-close-icon: none; titlebar-normal-icon: none; }
QDockWidget::title { background: #1f1f1f; padding: 8px 12px; border-bottom: 1px solid #333333; }
QDockWidget::close-button, QDockWidget::float-button { background: transparent; border: none; padding: 2px; }
QDockWidget::close-button:hover, QDockWidget::float-button:hover { background: rgba(184,169,221,0.16); border-radius: 4px; }

QMainWindow::separator { background: #3a3a3a; width: 1px; height: 2px; border: none; margin: 0; }
QMainWindow::separator:hover { background: #5a5a5e; }

QTreeWidget { background: transparent; border: none; outline: none; padding: 6px 0 6px 0; selection-background-color: transparent; selection-color: #e9e1fa; }
QTreeWidget::item { height: 32px; border-radius: 4px; padding-left: 4px; background: transparent; }
QTreeWidget::item:hover { background: transparent; }
QTreeWidget::item:selected { background: transparent; color: #e9e1fa; }
QTreeWidget::item:selected:active { background: transparent; color: #e9e1fa; }
QTreeWidget::branch { background: transparent; }
QTreeWidget::branch:hover { background: transparent; }
QTreeWidget::branch:selected { background: transparent; }

QLabel#dockHint { color: #8f8f96; font-size: 11px; }
QLabel#spaceContext { background: rgba(184,169,221,0.12); border: 1px solid rgba(184,169,221,0.30); border-radius: 5px; padding: 8px 10px; color: #e9e1fa; font-size: 13px; font-weight: 600; }
QLabel#dockSection { color: #8f8f96; font-size: 11px; padding-left: 4px; }
QToolButton#tagAdd { border: none; background: transparent; color: #8f8f96; font-size: 14px; padding: 0 4px; min-width: 20px; min-height: 20px; border-radius: 4px; }
QToolButton#tagAdd:hover { background: rgba(255,255,255,0.07); color: #ffffff; }
QWidget#tagContainer { background: transparent; }
QLabel#detailThumb { background: #1f1f1f; border: 1px solid #333333; border-radius: 4px; color: #8f8f96; }
QToolButton#detailTag { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 3px 7px; color: #b9b9c0; font-size: 11px; }
QToolButton#detailTag:hover { border-color: rgba(255,120,140,0.45); color: #ffc9d2; }
QLabel#detailTagEmpty { color: #7f7f85; font-size: 11px; }
QToolButton#detailTagAdd { background: transparent; border: 1px dashed #3a3a3a; border-radius: 4px; padding: 1px 7px; color: #a2a2a8; font-size: 12px; }
QToolButton#detailTagAdd:hover { border-color: rgba(184,169,221,0.5); color: #b8a9dd; }
QFrame#rootCard { background: #232323; border: 1px solid #343434; border-radius: 4px; }
QLabel#rootPath { color: #d8d8de; font-size: 12px; }
QToolButton#rootArrow { border: none; color: #b8a9dd; font-size: 14px; }
QPushButton#filterQuick { padding: 2px 8px; font-size: 11px; }
QPushButton#filterQuick:checked { background: #3a3150; border-color: #b8a9dd; color: #ffffff; }
QPlainTextEdit#detailNote { background: #232323; border: 1px solid #3a3a3a; border-radius: 4px; color: #d2d2d6; padding: 6px; selection-background-color: #3a3150; selection-color: #ffffff; font-size: 11px; }
QPlainTextEdit#detailNote:focus { border-color: rgba(184,169,221,0.5); }
QLabel#detailNoteStatus { color: #7f7f85; font-size: 11px; }
QLabel#tagEditHint { color: #9a9aa2; font-size: 11px; }
QListWidget#tagEditList::item { padding: 6px 8px; }
QToolButton#tagChip { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; color: #b9b9c0; padding: 4px 9px; font-size: 11px; }
QToolButton#tagChip:hover { border-color: rgba(184,169,221,0.45); color: #ffffff; }
QToolButton#tagChip:checked { background: rgba(184,169,221,0.14); border-color: rgba(184,169,221,0.4); color: #b8a9dd; }
QToolButton#tagChip[empty="true"] { color: #6f6f75; border-color: #2e2e2e; }
QToolButton#tagGroupHeader { border: none; background: transparent; color: #8f8f96; font-size: 11px; font-weight: 600; padding: 4px 5px 2px; text-align: left; }
QToolButton#tagGroupHeader:hover { color: #ffffff; background: rgba(184,169,221,0.08); border-radius: 3px; }
QToolButton#tagGroupHeader[dragActive="true"] { color: #b8a9dd; background: rgba(184,169,221,0.16); border: 1px dashed #b8a9dd; border-radius: 4px; }
QWidget#tagGroupSection, QWidget#tagGroupBody { background: transparent; }
QLabel#tagToggleLabel { color: #8f8f96; font-size: 11px; }
QLabel#detailName { font-size: 14px; font-weight: 600; color: #f2f2f3; }
QLabel#detailKind { color: #b8a9dd; font-size: 11px; }
QLabel#detailMeta { color: #a2a2a8; font-size: 11px; }
QLabel#detailPath { color: #b9b9c0; font-size: 11px; }
QLabel#detailEmpty { color: #8f8f96; font-size: 12px; }
QWidget#dockTitleBar { background: #1f1f1f; }
QLabel#dockTitleLabel { color: #b9b9c0; font-size: 12px; }
QToolButton#spaceSwitcher { background: transparent; border: none; color: #d2d2d6; font-size: 12px; padding: 2px 8px; border-radius: 4px; }
QToolButton#spaceSwitcher:hover { background: rgba(184,169,221,0.12); color: #ffffff; }
QToolButton#spaceSwitcher::menu-indicator { image: none; width: 0; height: 0; }
QToolButton#dockTitleButton { border: none; background: transparent; color: #8f8f96; font-size: 13px; min-width: 20px; min-height: 20px; border-radius: 4px; }
QToolButton#dockTitleButton:hover { background: rgba(255,255,255,0.07); color: #ffffff; }
QToolButton#detailMenu, QToolButton#dockMenu { background: transparent; border: none; border-radius: 4px; color: #b9b9c0; font-size: 16px; padding: 0 6px; min-width: 24px; min-height: 22px; }
QToolButton#detailMenu:hover, QToolButton#dockMenu:hover { background: rgba(255,255,255,0.07); color: #ffffff; }
QToolButton#detailMenu::menu-indicator, QToolButton#dockMenu::menu-indicator { image: none; width: 0; height: 0; }
QToolButton::menu-indicator { image: none; width: 0; height: 0; }
QListWidget { background: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 4px; outline: none; padding: 4px; }
QListWidget::item { padding: 8px 10px; border-radius: 4px; }
QListWidget::item:selected { background: #3a3150; color: #e9e1fa; }
QListWidget#settingsNav { background: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 4px; padding: 6px; }
QStackedWidget { background: #1f1f1f; }
QLineEdit { background: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 4px; padding: 5px 8px; color: #f2f2f3; }
QLineEdit:focus { border-color: rgba(184,169,221,0.45); }
QCheckBox { color: #c9c9cf; font-size: 12px; spacing: 6px; }
QComboBox { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 4px 28px 4px 9px; color: #e6e6ea; min-width: 90px; min-height: 22px; }
QComboBox:hover { border-color: #4a4a4a; }
QComboBox:focus { border-color: rgba(184,169,221,0.55); }
QComboBox:disabled { color: #6f6f75; border-color: #333333; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 24px; border: none; border-left: 1px solid #3a3a3a; background: transparent; }
QComboBox::down-arrow { image: url("__CHEVRON__"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 4px; outline: 0; selection-background-color: #3a3150; selection-color: #ffffff; color: #d2d2d6; }
QComboBox QAbstractItemView::item { min-height: 26px; padding: 4px 8px; border-radius: 3px; }
QSplitter::handle { background: #1f1f1f; height: 3px; }
QSplitter::handle:hover { background: #3a3a3a; }
QSplitter#sidebarSplitter::handle:vertical { background: #1f1f1f; border-top: 1px solid #333333; }
QSplitter#sidebarSplitter::handle:vertical:hover { background: #242424; border-top-color: #4a415f; }
QLabel#sectionTitle { color: #8f8f96; font-size: 11px; letter-spacing: 1px; }

QPushButton { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 7px 10px; color: #d2d2d6; }
QPushButton:hover { border-color: rgba(184,169,221,0.45); color: #ffffff; }
QPushButton:pressed { background: #2f2f2f; }
QPushButton#primary { background: #9783c6; border-color: #a895d2; color: #140d20; font-weight: 600; }
QPushButton#primary:hover { background: #a895d2; }
QPushButton#primary:disabled { background: #241d31; border-color: #3a3a3a; color: #8f8f96; }

QStatusBar { background: #1f1f1f; border-top: 1px solid #333333; color: #8f8f96; font-size: 11px; }
QStatusBar::item { border: none; }

QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 2px 2px 0; }
QScrollBar::handle:vertical { background: #3f3f3f; border-radius: 3px; min-height: 24px; margin: 1px 0; }
QScrollBar::handle:vertical:hover { background: #505050; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""

KIND_TABS = [
    ("all", "全部"),
    ("video", "视频"),
    ("image", "图片"),
    ("audio", "音频"),
    ("document", "文档"),
    ("other", "其他"),
]


def human_size(size: float) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size or 0)
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024
        index += 1
    digits = 0 if value >= 100 or index == 0 else 1
    return f"{value:.{digits}f} {units[index]}"


def find_port(preferred: int) -> int:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", preferred))
        return preferred
    except OSError:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])


def build_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    gradient = QLinearGradient(0, 0, 64, 64)
    gradient.setColorAt(0, QColor("#d3c7e6"))
    gradient.setColorAt(0.5, QColor("#a58fd6"))
    gradient.setColorAt(1, QColor("#8b74c0"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(2, 2, 60, 60, 4, 4)
    painter.setPen(QPen(QColor("#1a1026"), 4))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(20, 16, 24, 32, 4, 4)
    painter.drawLine(25, 26, 39, 26)
    painter.drawLine(25, 34, 35, 34)
    painter.end()
    return QIcon(pixmap)


def copy_file_to_clipboard(path: str) -> bool:
    """把文件以 CF_HDROP 放进 Windows 剪贴板，可在资源管理器里直接粘贴。"""
    if sys.platform != "win32":
        return False
    try:
        header = struct.pack("<IiiII", 20, 0, 0, 0, 1)
        payload = path.encode("utf-16-le") + b"\x00\x00"
        total = len(header) + len(payload)
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]

        handle = kernel32.GlobalAlloc(0x0042, total)
        if not handle:
            return False
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            kernel32.GlobalFree(handle)
            return False
        ctypes.memmove(pointer, header, len(header))
        ctypes.memmove(pointer + len(header), payload, len(payload))
        kernel32.GlobalUnlock(handle)

        if not user32.OpenClipboard(None):
            kernel32.GlobalFree(handle)
            return False
        user32.EmptyClipboard()
        if not user32.SetClipboardData(15, handle):
            user32.CloseClipboard()
            kernel32.GlobalFree(handle)
            return False
        user32.CloseClipboard()
        return True
    except Exception:  # noqa: BLE001
        return False


class FlowLayout(QLayout):
    """会自动换行的瀑布式布局，用于标签 chip。"""

    def __init__(self, parent=None, margin: int = 0, spacing: int = 6):
        super().__init__(parent)
        self._items = []
        self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing)

    def addItem(self, item) -> None:  # noqa: N802 - Qt 命名
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):  # noqa: N802 - Qt 命名
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):  # noqa: N802 - Qt 命名
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # noqa: N802 - Qt 命名
        return Qt.Orientations(0)

    def hasHeightForWidth(self):  # noqa: N802 - Qt 命名
        return True

    def heightForWidth(self, width):  # noqa: N802 - Qt 命名
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):  # noqa: N802 - Qt 命名
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):  # noqa: N802 - Qt 命名
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802 - Qt 命名
        size = QSize()
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.property("tagHidden"):
                continue
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect, test_only: bool):
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y = effective.x(), effective.y()
        line_height = 0
        spacing = self.spacing()
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.property("tagHidden"):
                continue
            hint = item.sizeHint()
            next_x = x + hint.width() + spacing
            if next_x - spacing > effective.right() and line_height > 0:
                x = effective.x()
                y = y + line_height + spacing
                next_x = x + hint.width() + spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class CategoryDelegate(QStyledItemDelegate):
    """单列绘制分类行：左侧名称、右侧数量，选中背景是一整条圆角背景。"""

    @staticmethod
    def _draw_category_icon(painter, left: int, top: int, color: str) -> None:
        pen = QPen(QColor(color))
        pen.setWidthF(1.3)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.save()
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(
            QPolygonF([
                QPointF(left + 1, top + 3),
                QPointF(left + 8, top + 3),
                QPointF(left + 13, top + 6.5),
                QPointF(left + 8, top + 10),
                QPointF(left + 1, top + 10),
                QPointF(left + 1, top + 3),
            ])
        )
        painter.drawEllipse(QPointF(left + 4.2, top + 6.5), 0.9, 0.9)
        painter.restore()

    @staticmethod
    def _draw_folder(painter, left: int, top: int, color: str) -> None:
        pen = QPen(QColor(color))
        pen.setWidthF(1.3)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.save()
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(
            QPolygonF([
                QPointF(left, top + 11),
                QPointF(left, top + 3.5),
                QPointF(left + 5.5, top + 3.5),
                QPointF(left + 7, top + 2),
                QPointF(left + 13, top + 2),
                QPointF(left + 13, top + 11),
                QPointF(left, top + 11),
            ])
        )
        painter.restore()

    def paint(self, painter, option, index):  # noqa: N802 - Qt 命名
        painter.save()
        rect = option.rect.adjusted(2, 1, -2, -1)
        level = int(index.data(Qt.UserRole + 3) or 0)
        indent = level * 14
        is_group = index.data(Qt.UserRole + 4) == "group"
        has_children = bool(index.data(Qt.UserRole + 2))
        name = str(index.data(Qt.DisplayRole) or "")
        count = index.data(Qt.UserRole + 1)
        empty = count is not None and int(count) == 0
        selected = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)

        pill = QRect(rect.left(), rect.top(), rect.width(), rect.height())
        if not is_group:
            pill = QRect(
                rect.left() + indent,
                rect.top(),
                max(0, rect.width() - indent),
                rect.height(),
            )
        if selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme_color("pill")))
            painter.drawRoundedRect(pill, 4, 4)
        elif hovered:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 10))
            painter.drawRoundedRect(pill, 4, 4)

        if has_children:
            view = option.widget
            expanded = view.isExpanded(index) if hasattr(view, "isExpanded") else True
            cx = rect.left() + 11 + indent
            cy = rect.center().y()
            if expanded:
                triangle = QPolygonF([
                    QPointF(cx - 5, cy - 3.5),
                    QPointF(cx + 5, cy - 3.5),
                    QPointF(cx, cy + 3.5),
                ])
            else:
                triangle = QPolygonF([
                    QPointF(cx - 3.5, cy - 5),
                    QPointF(cx - 3.5, cy + 5),
                    QPointF(cx + 3.5, cy),
                ])
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme_color("folder_empty") if empty else theme_color("folder")))
            painter.drawPolygon(triangle)

        if index.data(Qt.UserRole + 4) == "tag":
            painter.setFont(option.font)
            painter.setPen(QColor(theme_color("accent")) if selected else QColor(theme_color("folder")))
            painter.drawText(
                QRect(pill.left() + 16, pill.top(), 12, pill.height()),
                Qt.AlignVCenter | Qt.AlignLeft,
                "#",
            )
            painter.setPen(QColor(theme_color("text_sel")) if selected else QColor(theme_color("text")))
            painter.drawText(
                QRect(pill.left() + 32, pill.top(), pill.width() - 80, pill.height()),
                Qt.AlignVCenter | Qt.AlignLeft,
                name,
            )
            if count is not None:
                painter.setPen(QColor(theme_color("accent")) if selected else QColor(theme_color("folder")))
                painter.drawText(
                    QRect(rect.right() - 44, rect.top(), 34, rect.height()),
                    Qt.AlignVCenter | Qt.AlignRight,
                    str(count),
                )
            painter.restore()
            return

        if is_group:
            painter.setFont(option.font)
            self._draw_folder(
                painter,
                rect.left() + 21 + indent,
                rect.top() + (rect.height() - 13) // 2,
                theme_color("folder_empty") if empty else theme_color("folder"),
            )
            painter.setPen(
                QColor(theme_color("text_sel")) if selected else QColor(theme_color("group_empty") if empty else theme_color("group_text"))
            )
            text_left = rect.left() + 39 + indent
            painter.drawText(
                QRect(text_left, rect.top(), rect.width() - (text_left - rect.left()) - 48, rect.height()),
                Qt.AlignVCenter | Qt.AlignLeft,
                name,
            )
            if count is not None:
                painter.setPen(QColor(theme_color("folder_empty") if empty else theme_color("text_empty")))
                painter.drawText(
                    QRect(rect.right() - 44, rect.top(), 34, rect.height()),
                    Qt.AlignVCenter | Qt.AlignRight,
                    str(count),
                )
            painter.restore()
            return

        self._draw_category_icon(
            painter,
            pill.left() + 18,
            pill.top() + (pill.height() - 13) // 2,
            theme_color("accent") if selected else (theme_color("folder_empty") if empty else theme_color("folder")),
        )
        painter.setFont(option.font)
        painter.setPen(
            QColor(theme_color("text_sel"))
            if selected
            else (QColor(theme_color("text_empty")) if empty else QColor(theme_color("text")))
        )
        text_left = pill.left() + 36
        painter.drawText(
            QRect(text_left, pill.top(), pill.width() - 84, pill.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            name,
        )
        if count is not None:
            painter.setPen(
                QColor(theme_color("accent"))
                if selected
                else (QColor(theme_color("folder_empty")) if empty else QColor(theme_color("folder")))
            )
            painter.drawText(
                QRect(rect.right() - 44, rect.top(), 34, rect.height()),
                Qt.AlignVCenter | Qt.AlignRight,
                str(count),
            )
        painter.restore()

    def sizeHint(self, option, index):  # noqa: N802 - Qt 命名
        return QSize(0, 32)


class DockTitleBar(QWidget):
    """详情面板的自定义标题栏：标题、更多操作、关闭按钮。"""

    def __init__(
        self,
        dock: QDockWidget,
        title: str,
        menu_button: QToolButton | None = None,
        title_button: QToolButton | None = None,
        extra_widget: QWidget | None = None,
    ):
        super().__init__()
        self.setObjectName("dockTitleBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(28)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 2, 10, 2)
        layout.setSpacing(4)

        if title_button is not None:
            layout.addWidget(title_button)
        else:
            label = QLabel(title)
            label.setObjectName("dockTitleLabel")
            layout.addWidget(label)
        layout.addStretch(1)
        if extra_widget is not None:
            layout.addWidget(extra_widget)
        if menu_button is not None:
            layout.addWidget(menu_button)

        close_button = QToolButton(self)
        close_button.setObjectName("dockTitleButton")
        close_button.setText("×")
        close_button.setToolTip("关闭面板")
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.clicked.connect(dock.close)
        layout.addWidget(close_button)

class TagEditDialog(QDialog):
    """编辑当前文件的标签：勾选关联、重命名/删除/新建标签。"""

    def __init__(self, panel: "DetailPanel", tags: list[dict], assigned_ids: list[int]):
        super().__init__(panel)
        self.panel = panel
        self.owner = panel.window
        self.setWindowTitle("编辑标签")
        self.resize(420, 460)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        hint = QLabel("勾选要添加到当前文件的标签：")
        hint.setObjectName("tagEditHint")
        layout.addWidget(hint)

        self.list = QListWidget()
        self.list.setObjectName("tagEditList")
        layout.addWidget(self.list, 1)
        self._fill(tags, set(int(value) for value in assigned_ids))

        actions = QHBoxLayout()
        actions.setSpacing(8)
        new_button = QPushButton("新建")
        rename_button = QPushButton("重命名")
        delete_button = QPushButton("删除")
        new_button.clicked.connect(self._new_tag)
        rename_button.clicked.connect(self._rename_tag)
        delete_button.clicked.connect(self._delete_tag)
        actions.addWidget(new_button)
        actions.addWidget(rename_button)
        actions.addWidget(delete_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton("取消")
        save = QPushButton("保存")
        save.setObjectName("primary")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(save)
        layout.addLayout(footer)

    def _fill(self, tags: list[dict], checked: set[int]) -> None:
        self.list.clear()
        for tag in tags:
            item = QListWidgetItem(str(tag.get("name", "")))
            item.setData(Qt.UserRole, int(tag["id"]))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if int(tag["id"]) in checked else Qt.Unchecked)
            self.list.addItem(item)
        if not tags:
            item = QListWidgetItem("还没有标签，点“新建”添加")
            item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)

    def _reload(self) -> None:
        checked = set(self.values())
        tags = self.owner._fetch_tags()
        self._fill(tags, checked)

    def _current_tag(self) -> dict | None:
        item = self.list.currentItem()
        if item is None:
            return None
        tag_id = item.data(Qt.UserRole)
        if tag_id is None:
            return None
        for tag in self.owner._fetch_tags():
            if int(tag["id"]) == int(tag_id):
                return tag
        return None

    def _new_tag(self) -> None:
        self.owner.add_tag_dialog()
        self._reload()

    def _rename_tag(self) -> None:
        tag = self._current_tag()
        if tag is None:
            return
        self.owner.rename_tag(tag)
        self._reload()

    def _delete_tag(self) -> None:
        tag = self._current_tag()
        if tag is None:
            return
        self.owner.delete_tag(tag)
        self._reload()

    def values(self) -> list[int]:
        result = []
        for index in range(self.list.count()):
            item = self.list.item(index)
            tag_id = item.data(Qt.UserRole)
            if tag_id is not None and item.checkState() == Qt.Checked:
                result.append(int(tag_id))
        return result


class DetailScrollArea(QScrollArea):
    """让详情内容始终跟随视口宽度，避免详情栏变宽后内部仍保持旧宽度。"""

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        widget = self.widget()
        if widget is None:
            return
        width = max(1, self.viewport().width())
        if widget.width() != width:
            widget.setMinimumWidth(width)
            widget.setMaximumWidth(width)


class DetailPanel(QWidget):
    """右侧“详情”子面板的内容。"""

    def __init__(self, window: "AnyFileWindow"):
        super().__init__()
        self.window = window
        self._current: dict | None = None
        self._thumb_id = ""
        self._note_file_id = ""
        self._note_saved_text = ""
        self._nam = QNetworkAccessManager(self)
        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.setInterval(650)
        self._note_timer.timeout.connect(self._save_note_now)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        self.menu_button = QToolButton(self)
        self.menu_button.setObjectName("detailMenu")
        self.menu_button.setText("⋯")
        self.menu_button.setToolTip("更多操作")
        self.menu_button.setCursor(Qt.PointingHandCursor)
        self.menu_button.setPopupMode(QToolButton.InstantPopup)

        self.menu = QMenu(self.menu_button)
        self.open_action = self.menu.addAction("用默认程序打开")
        self.open_action.triggered.connect(window.open_current)
        self.reveal_action = self.menu.addAction("在资源管理器中显示")
        self.reveal_action.triggered.connect(window.reveal_current)
        self.copy_action = self.menu.addAction("复制完整路径")
        self.copy_action.triggered.connect(window.copy_current_path)
        self.menu_button.setMenu(self.menu)

        self.thumb = QLabel()
        self.thumb.setObjectName("detailThumb")
        self.thumb.setFixedHeight(126)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.thumb.setText("暂无预览")
        layout.addWidget(self.thumb)

        self.name = QLabel("未选择文件")
        self.name.setObjectName("detailName")
        self.name.setWordWrap(True)
        layout.addWidget(self.name)

        self.original_name = QLabel("")
        self.original_name.setObjectName("detailPath")
        self.original_name.setWordWrap(True)
        self.original_name.setVisible(False)
        layout.addWidget(self.original_name)

        self.kind = QLabel("")
        self.kind.setObjectName("detailKind")
        layout.addWidget(self.kind)

        self.meta = QLabel("")
        self.meta.setObjectName("detailMeta")
        self.meta.setWordWrap(True)
        layout.addWidget(self.meta)

        self.path = QLabel("")
        self.path.setObjectName("detailPath")
        self.path.setWordWrap(True)
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.path)

        tags_header = QHBoxLayout()
        tags_header.setContentsMargins(0, 0, 0, 0)
        self.tags_title = QLabel("标签")
        self.tags_title.setObjectName("dockSection")
        tags_header.addWidget(self.tags_title)
        tags_header.addStretch(1)
        self.tag_edit_button = QToolButton()
        self.tag_edit_button.setObjectName("detailTagAdd")
        self.tag_edit_button.setText("编辑")
        self.tag_edit_button.setToolTip("编辑当前文件的标签")
        self.tag_edit_button.setCursor(Qt.PointingHandCursor)
        self.tag_edit_button.clicked.connect(self._open_tag_editor)
        tags_header.addWidget(self.tag_edit_button)

        self.tag_add_button = QToolButton()
        self.tag_add_button.setObjectName("detailTagAdd")
        self.tag_add_button.setText("+")
        self.tag_add_button.setToolTip("添加/移除标签")
        self.tag_add_button.setCursor(Qt.PointingHandCursor)
        self.tag_add_button.setPopupMode(QToolButton.InstantPopup)
        self.tag_menu = QMenu(self.tag_add_button)
        self.tag_menu.aboutToShow.connect(self._build_tag_menu)
        self.tag_add_button.setMenu(self.tag_menu)
        tags_header.addWidget(self.tag_add_button)
        layout.addLayout(tags_header)

        self.tags_box = QWidget()
        self.tags_flow = FlowLayout(self.tags_box, margin=0, spacing=6)
        layout.addWidget(self.tags_box)
        self._tag_names: tuple[str, ...] = ()

        note_header = QHBoxLayout()
        note_header.setContentsMargins(0, 2, 0, 0)
        note_title = QLabel("备注")
        note_title.setObjectName("dockSection")
        note_header.addWidget(note_title)
        note_header.addStretch(1)
        self.note_status = QLabel("")
        self.note_status.setObjectName("detailNoteStatus")
        note_header.addWidget(self.note_status)
        layout.addLayout(note_header)

        self.note_edit = QPlainTextEdit()
        self.note_edit.setObjectName("detailNote")
        self.note_edit.setPlaceholderText("给这个文件加一条备注…")
        self.note_edit.setFixedHeight(86)
        self.note_edit.setTabChangesFocus(True)
        self.note_edit.textChanged.connect(self._schedule_note_save)
        layout.addWidget(self.note_edit)

        self.hint = QLabel("在网格中点击文件查看详情")
        self.hint.setObjectName("detailEmpty")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        layout.addStretch(1)
        self._set_enabled(False)

    def _set_enabled(self, enabled: bool) -> None:
        self.menu_button.setEnabled(enabled)
        self.tag_edit_button.setEnabled(enabled)
        self.tag_add_button.setEnabled(enabled)
        self.note_edit.setEnabled(enabled)
        for action in (self.open_action, self.reveal_action, self.copy_action):
            action.setEnabled(enabled)

    def clear(self) -> None:
        self._flush_note()
        self._note_file_id = ""
        self._note_saved_text = ""
        self.note_edit.blockSignals(True)
        self.note_edit.clear()
        self.note_edit.blockSignals(False)
        self.note_status.setText("")
        self._current = None
        self._thumb_id = ""
        self.thumb.setPixmap(QPixmap())
        self.thumb.setText("暂无预览")
        self.name.setText("未选择文件")
        self.original_name.setText("")
        self.original_name.setVisible(False)
        self.kind.setText("")
        self.meta.setText("")
        self.path.setText("")
        self._tag_names = ()
        self._render_tags([])
        self.hint.setVisible(True)
        self._set_enabled(False)

    def show_selection(self, count: int) -> None:
        self._flush_note()
        self._note_file_id = ""
        self._note_saved_text = ""
        self.note_edit.blockSignals(True)
        self.note_edit.clear()
        self.note_edit.blockSignals(False)
        self.note_status.setText("")
        self._current = None
        self._thumb_id = ""
        self.thumb.setPixmap(QPixmap())
        self.thumb.setText("多选")
        self.name.setText(f"已选择 {count} 个文件")
        self.original_name.setText("")
        self.original_name.setVisible(False)
        self.kind.setText("")
        self.meta.setText("")
        self.path.setText("")
        self._tag_names = ()
        self._render_tags([])
        self.hint.setVisible(False)
        self._set_enabled(False)

    def show_file(self, item: dict) -> None:
        self._flush_note()
        self._current = item
        self._note_file_id = str(item.get("id") or "")
        self._note_saved_text = str(item.get("note") or "")
        self.note_edit.blockSignals(True)
        self.note_edit.setPlainText(self._note_saved_text)
        self.note_edit.blockSignals(False)
        self.note_status.setText("")
        self.hint.setVisible(False)
        self._set_enabled(True)

        self.name.setText(item.get("name", ""))
        original_name = item.get("original_name") or ""
        if original_name and original_name != item.get("name"):
            self.original_name.setText(f"原名：{original_name}")
            self.original_name.setVisible(True)
        else:
            self.original_name.setText("")
            self.original_name.setVisible(False)
        kind_label = item.get("kind_label", "文件")
        detail_bits = [kind_label]
        if item.get("duration"):
            detail_bits.append(self._duration(item["duration"]))
        if item.get("width"):
            detail_bits.append(f'{item["width"]}×{item["height"]}')
        self.kind.setText(" · ".join(detail_bits))

        meta_bits = [human_size(item.get("size", 0))]
        if item.get("mtime_text"):
            meta_bits.append(f"修改 {item['mtime_text']}")
        if item.get("ctime_text"):
            meta_bits.append(f"创建 {item['ctime_text']}")
        if item.get("folder"):
            meta_bits.append("根目录" if item["folder"] == "." else item["folder"])
        self.meta.setText(" · ".join(b for b in meta_bits if b))
        self.path.setText(item.get("path", ""))

        self._render_tags(item.get("tags") or [])

        thumb_url = item.get("thumb")
        if thumb_url and item.get("id") != self._thumb_id:
            self._thumb_id = item["id"]
            self._load_thumb(thumb_url)

    def _schedule_note_save(self) -> None:
        if not self._note_file_id:
            return
        self.note_status.setText("编辑中…")
        self._note_timer.start()

    def _save_note_now(self) -> None:
        self._note_timer.stop()
        file_id = self._note_file_id
        if not file_id:
            return
        text = self.note_edit.toPlainText().strip()
        if text == self._note_saved_text:
            self.note_status.setText("")
            return
        try:
            request = urllib.request.Request(
                f"{self.window.base_url}/api/file/{file_id}/note",
                data=json.dumps({"note": text}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            with urllib.request.urlopen(request, timeout=6) as response:
                data = json.loads(response.read().decode("utf-8"))
            if data.get("ok"):
                self._note_saved_text = str(data.get("note") or text)
                run_js = getattr(self.window, "run_js", None)
                if callable(run_js):
                    run_js(
                        "window.anyfile && window.anyfile.setNote("
                        f"{json.dumps(file_id)}, {json.dumps(self._note_saved_text)})"
                    )
                if self._note_file_id == file_id:
                    self.note_status.setText("已保存")
            else:
                self.note_status.setText("保存失败")
        except Exception:  # noqa: BLE001
            self.note_status.setText("保存失败")

    def _flush_note(self) -> None:
        if self._note_timer.isActive():
            self._note_timer.stop()
        if self._note_file_id:
            self._save_note_now()

    def _tag_chip_menu(self, tag: dict, button: QToolButton, position) -> None:
        menu = QMenu(self)
        menu.addAction("重命名标签", lambda: self.window.rename_tag(dict(tag)))
        menu.addAction("删除标签", lambda: self.window.delete_tag(dict(tag)))
        menu.exec(button.mapToGlobal(position))

    def _open_tag_editor(self) -> None:
        current = self._current
        if not current:
            return
        tags = self.window._fetch_tags()
        assigned = [int(value) for value in (current.get("tag_ids") or [])]
        dialog = TagEditDialog(self, tags, assigned)
        if dialog.exec() != QDialog.Accepted:
            return
        before = set(assigned)
        after = set(dialog.values())
        file_id = str(current.get("id") or "")
        if not file_id:
            return
        for tag_id in before - after:
            self.window._update_file_tags([file_id], tag_id, False)
        for tag_id in after - before:
            self.window._update_file_tags([file_id], tag_id, True)
        current["tag_ids"] = sorted(after)
        by_id = {int(tag["id"]): tag for tag in self.window._fetch_tags()}
        current["tags"] = [dict(by_id[tag_id]) for tag_id in sorted(after) if tag_id in by_id]
        self._render_tags(current.get("tags") or [])

    def _render_tags(self, tags: list[dict]) -> None:
        while self.tags_flow.count():
            layout_item = self.tags_flow.takeAt(0)
            widget = layout_item.widget()
            if widget is not None:
                widget.deleteLater()
        names = tuple(tag.get("name", "") for tag in tags)
        self._tag_names = names
        if not tags:
            empty = QLabel("暂无标签")
            empty.setObjectName("detailTagEmpty")
            self.tags_flow.addWidget(empty)
            return
        for tag in tags:
            chip = QToolButton()
            chip.setObjectName("detailTag")
            chip.setText(f"# {tag.get('name', '')}  ×")
            chip.setToolTip("点击移除标签")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setToolTip("点击移除；右键编辑标签")
            chip.clicked.connect(
                lambda checked=False, tag_id=tag.get("id"): self._assign_tag(
                    int(tag_id), False
                )
            )
            chip.setContextMenuPolicy(Qt.CustomContextMenu)
            chip.customContextMenuRequested.connect(
                lambda position, tag=dict(tag), button=chip: self._tag_chip_menu(
                    tag, button, position
                )
            )
            self.tags_flow.addWidget(chip)

    def _build_tag_menu(self) -> None:
        self.tag_menu.clear()
        tags = self.window._fetch_tags()
        current = set((self._current or {}).get("tag_ids") or [])
        if not tags:
            empty = self.tag_menu.addAction("还没有标签")
            empty.setEnabled(False)
        else:
            for tag in tags:
                action = self.tag_menu.addAction(str(tag.get("name", "")))
                action.setCheckable(True)
                action.setChecked(int(tag["id"]) in current)
                action.triggered.connect(
                    lambda checked, tag_id=int(tag["id"]): self._assign_tag(
                        tag_id, checked
                    )
                )
        self.tag_menu.addSeparator()
        create = self.tag_menu.addAction("新建标签…")
        create.triggered.connect(self.window.add_tag_dialog)

    def _assign_tag(self, tag_id: int, checked: bool) -> None:
        current = self._current
        if not current:
            return
        tags = [dict(tag) for tag in (current.get("tags") or [])]
        ids = [int(value) for value in (current.get("tag_ids") or [])]
        if checked:
            if tag_id not in ids:
                ids.append(tag_id)
                tag = next(
                    (entry for entry in self.window._fetch_tags() if int(entry["id"]) == tag_id),
                    None,
                )
                if tag:
                    tags.append({"id": tag["id"], "name": tag.get("name", "")})
        else:
            ids = [value for value in ids if value != tag_id]
            tags = [tag for tag in tags if int(tag.get("id", 0)) != tag_id]
        current["tag_ids"] = ids
        current["tags"] = tags
        self._render_tags(tags)
        self.window._update_file_tags([current["id"]], tag_id, checked)

    def sync_tags(self, tags: list[dict]) -> None:
        names = tuple(tag.get("name", "") for tag in tags)
        if names != self._tag_names:
            self._render_tags(tags)

    @staticmethod
    def _duration(seconds: float) -> str:
        total = int(round(float(seconds)))
        hours, minutes, secs = total // 3600, (total % 3600) // 60, total % 60
        if hours:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes}:{secs:02d}"

    def _load_thumb(self, url: str) -> None:
        absolute = QUrl(url if url.startswith("http") else f"{self.window.base_url}/{url.lstrip('/')}")
        request = QNetworkRequest(absolute)
        request.setAttribute(QNetworkRequest.CacheLoadControlAttribute, QNetworkRequest.PreferCache)
        reply = self._nam.get(request)
        reply.finished.connect(lambda: self._on_thumb(reply))

    def _on_thumb(self, reply) -> None:  # noqa: ANN001 - Qt 回调
        data = reply.readAll()
        reply.deleteLater()
        pixmap = QPixmap()
        if not pixmap.loadFromData(data) or pixmap.isNull():
            self.thumb.setText("暂无预览")
            return
        width = max(120, self.thumb.width())
        height = max(80, self.thumb.height())
        self.thumb.setPixmap(pixmap.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))


PLAYER_QSS = """
QDialog#playerWindow { background: #141414; }
QWidget#playerHeader { background: #141414; border: none; }
QWidget#playerControls { background: #141414; border-top: 1px solid #2a2a2a; }
QLabel#playerTitle { font-size: 13px; font-weight: 600; color: #e6e6ea; }
QLabel#playerTime { color: #8a8a90; font-size: 11px; }
QLabel#playerStatus { color: #ffd3a3; background: rgba(255,168,76,0.08); padding: 8px 16px; }
QWidget#playerLoading { background: rgba(0,0,0,0.55); }
QWidget#playerLoadingPanel { background: #262626; border: 1px solid #3a3a3a; border-radius: 8px; }
QLabel#playerLoadingText { color: #d2d2d6; font-size: 12px; }
QLabel#playerSubtitle { color: #ffffff; font-size: 18px; background: rgba(0,0,0,0.62); padding: 4px 10px; border-radius: 4px; }
QLabel#playerCover { color: #b8a9dd; font-size: 20px; background: #141414; padding: 24px; }
QPushButton#playerPlay { background: #b8a9dd; border: none; border-radius: 20px; padding: 0; }
QPushButton#playerPlay:hover { background: #c7bbe5; }
QToolButton#playerClose { background: transparent; border: none; border-radius: 4px; padding: 5px; }
QToolButton#playerClose:hover { background: #333333; }
QToolButton#playerTool { background: transparent; border: none; border-radius: 4px; padding: 5px; }
QToolButton#playerTool:hover { background: rgba(255,255,255,0.07); }
QToolButton#playerTool:disabled { color: #55555c; }
QToolButton#playerSpeed { background: rgba(255,255,255,0.06); border: none; border-radius: 4px; color: #d2d2d6; font-size: 11px; padding: 4px 7px; }
QToolButton#playerSpeed:hover { background: rgba(255,255,255,0.12); color: #ffffff; }
QToolButton#playerSpeed::menu-indicator { image: none; width: 0; height: 0; }
QToolButton#playerMore { background: transparent; border: none; border-radius: 4px; padding: 4px; }
QToolButton#playerMore:hover { background: rgba(255,255,255,0.08); color: #ffffff; }
QToolButton#playerMore::menu-indicator { image: none; width: 0; height: 0; }
QPushButton#playerCenterPlay { background: transparent; border: none; padding: 0; }
QSlider#playerSeek::groove:horizontal { height: 3px; background: #3a3a3a; border-radius: 1px; }
QSlider#playerSeek::sub-page:horizontal { background: #b8a9dd; border-radius: 1px; }
QSlider#playerSeek::handle:horizontal { width: 10px; height: 10px; margin: -4px 0; border-radius: 5px; background: #e9e1fa; }
QWidget#volumePanel { background: #262626; border: 1px solid #3a3a3a; border-radius: 8px; }
QLabel#volumeValue { color: #d2d2d6; font-size: 11px; }
QSlider#playerVolume::groove:vertical { width: 4px; background: #3a3a3a; border-radius: 2px; }
QSlider#playerVolume::sub-page:vertical { background: #b8a9dd; border-radius: 2px; }
QSlider#playerVolume::add-page:vertical { background: #3a3a3a; border-radius: 2px; }
QSlider#playerVolume::handle:vertical { height: 10px; width: 10px; margin: 0 -3px; border-radius: 5px; background: #e9e1fa; }
QMenu { background: #262626; color: #d2d2d6; border: 1px solid #3a3a3a; padding: 5px; }
QMenu::item { padding: 6px 22px 6px 12px; border-radius: 3px; }
QMenu::item:selected { background: #3a3150; color: #ffffff; }
QMenu::separator { height: 1px; background: #333333; margin: 5px 8px; }
"""


QSS_LIGHT_MAP = {
    "#171021": "#ffffff",
    "#e9e1fa": "#3f3260",
    "#ffffff": "#111114",
    "#fff": "#111114",
    "#f4f4f5": "#26262c",
    "#f2f2f3": "#26262c",
    "#e6e6ea": "#26262c",
    "#c7bbe5": "#9d8bc9",
    "#55555c": "#b6b6be",
    "#f0f0f2": "#26262c",
    "#d2d2d6": "#4d4d56",
    "#c9c9cf": "#4d4d56",
    "#b9b9c0": "#4d4d56",
    "#a2a2a8": "#73737c",
    "#8f8f96": "#73737c",
    "#8a8a90": "#8b8b94",
    "#7f7f85": "#8b8b94",
    "#6f6f75": "#8b8b94",
    "#66666c": "#9a9aa3",
    "#5f5f66": "#a3a3ac",
    "#5a5a5e": "#8b8b94",
    "#4a415f": "#c4b6df",
    "#3f3f3f": "#dcdce4",
    "#3a3150": "#e6e0f4",
    "#3a3a3a": "#d9d9e2",
    "#333333": "#d1d1da",
    "#2f2f2f": "#dcdce4",
    "#2e2e2e": "#dcdce4",
    "#2b2b2b": "#e5e5ec",
    "#2a2a2a": "#ececf2",
    "#262626": "#ffffff",
    "#242424": "#ededf2",
    "#232323": "#f7f7fa",
    "#222222": "#f0f0f4",
    "#1f1f1f": "#f4f4f7",
    "#1b1b1b": "#ececf1",
    "#1a1a1a": "#f4f4f7",
    "#141414": "#e6e6ed",
    "#4a4a4a": "#c4c4d0",
    "#b8a9dd": "#8a76bd",
    "#9783c6": "#8a76bd",
    "#a895d2": "#7864aa",
    "#8f7fb5": "#8a76bd",
    "#ffd3a3": "#9a5b16",
}


def themed_qss(base: str, theme: str) -> str:
    icon_path = (Path(__file__).resolve().parent / "static" / "icons" / "chevron-down.svg").as_posix()
    text = base.replace("__CHEVRON__", icon_path)
    if theme != "light":
        return text
    for old, new in sorted(QSS_LIGHT_MAP.items(), key=lambda item: -len(item[0])):
        text = text.replace(old, new)
    text = re.sub(r"rgba\(255,\s*255,\s*255,\s*([0-9.]+)\)", r"rgba(0,0,0,\1)", text)
    text = text.replace("rgba(184,169,221,", "rgba(138,118,189,")
    text = text.replace("rgba(184, 169, 221,", "rgba(138, 118, 189,")
    # 视频字幕始终使用白字黑底
    text += "\nQLabel#playerSubtitle { color: #ffffff; }\n"
    text += """
QToolButton#tagChip { background: #ffffff; border-color: #d9d9e2; color: #4d4d56; }
QToolButton#tagChip:hover { border-color: #b8a9dd; color: #26262c; }
QToolButton#tagChip:checked { background: #eee8f8; border-color: #b8a9dd; color: #6f5a9e; }
QToolButton#tagChip[empty="true"] { color: #9a9aa3; border-color: #e2e2e9; }
QToolButton#tagGroupHeader { color: #77707f; }
QToolButton#tagGroupHeader:hover { color: #26262c; background: rgba(109,90,156,0.08); }
QToolButton#tagGroupHeader[dragActive="true"] { color: #6d5a9c; background: rgba(109,90,156,0.12); border: 1px dashed #b8a9dd; }
QLabel#detailName { color: #26262c; }
"""
    return text


def theme_palette(theme: str) -> QPalette:
    palette = QPalette()
    if theme == "light":
        palette.setColor(QPalette.Window, QColor("#f4f4f7"))
        palette.setColor(QPalette.WindowText, QColor("#26262c"))
        palette.setColor(QPalette.Base, QColor("#ffffff"))
        palette.setColor(QPalette.Text, QColor("#26262c"))
        palette.setColor(QPalette.Button, QColor("#ececf2"))
        palette.setColor(QPalette.ButtonText, QColor("#26262c"))
        palette.setColor(QPalette.Highlight, QColor("#8a76bd"))
        palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        palette.setColor(QPalette.ToolTipBase, QColor("#ffffff"))
        palette.setColor(QPalette.ToolTipText, QColor("#26262c"))
        palette.setColor(QPalette.PlaceholderText, QColor("#8b8b94"))
    else:
        palette.setColor(QPalette.Window, QColor("#1f1f1f"))
        palette.setColor(QPalette.WindowText, QColor("#f2f2f3"))
        palette.setColor(QPalette.Base, QColor("#232323"))
        palette.setColor(QPalette.Text, QColor("#f2f2f3"))
        palette.setColor(QPalette.Button, QColor("#2a2a2a"))
        palette.setColor(QPalette.ButtonText, QColor("#d2d2d6"))
        palette.setColor(QPalette.Highlight, QColor("#9783c6"))
        palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        palette.setColor(QPalette.ToolTipBase, QColor("#2a2a2a"))
        palette.setColor(QPalette.ToolTipText, QColor("#f2f2f3"))
        palette.setColor(QPalette.PlaceholderText, QColor("#8a8a90"))
    return palette


def apply_theme_to_app(app: QApplication, theme: str) -> None:
    global UI_THEME
    UI_THEME = "light" if theme == "light" else "dark"
    app.setPalette(theme_palette(UI_THEME))
    app.setStyleSheet(themed_qss(QSS, UI_THEME))


def fmt_time(milliseconds: int) -> str:
    total = max(0, int(milliseconds // 1000))
    hours, minutes, seconds = total // 3600, (total % 3600) // 60, total % 60
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def _subtitle_millis(value: str) -> int:
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    if len(parts) == 2:
        hours = 0
        minutes, seconds = parts
    elif len(parts) >= 3:
        hours, minutes, seconds = parts[-3], parts[-2], parts[-1]
    else:
        return 0
    try:
        return int(float(hours) * 3600000 + float(minutes) * 60000 + float(seconds) * 1000)
    except ValueError:
        return 0


def _clean_subtitle_text(text: str) -> str:
    text = re.sub(r"\{[^}]*\}", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("\\N", "\n").replace("\\n", "\n")
    return text.strip()


def parse_subtitle_file(path: Path) -> list[tuple[int, int, str]]:
    try:
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    cues: list[tuple[int, int, str]] = []
    if path.suffix.lower() in {".ass", ".ssa"}:
        for line in raw.splitlines():
            if not line.startswith("Dialogue:"):
                continue
            parts = line.split(",", 9)
            if len(parts) != 10:
                continue
            start = _subtitle_millis(parts[1])
            end = _subtitle_millis(parts[2])
            text = _clean_subtitle_text(parts[9])
            if text and end > start:
                cues.append((start, end, text))
    else:
        for block in re.split(r"\n\s*\n", raw):
            lines = [line for line in block.splitlines() if line.strip()]
            if not lines:
                continue
            time_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
            if time_index is None:
                continue
            left, _, right = lines[time_index].partition("-->")
            start = _subtitle_millis(left)
            end = _subtitle_millis(right.split()[0] if right.split() else "")
            text = _clean_subtitle_text("\n".join(lines[time_index + 1:]))
            if text and end > start:
                cues.append((start, end, text))
    cues.sort(key=lambda cue: cue[0])
    return cues


def find_subtitle_file(video_path: str) -> Path | None:
    if not video_path:
        return None
    path = Path(video_path)
    if not path.parent.is_dir():
        return None
    candidates: list[Path] = []
    for suffix in (".srt", ".ass", ".ssa", ".vtt"):
        exact = path.with_suffix(suffix)
        if exact.is_file():
            candidates.append(exact)
        candidates.extend(sorted(path.parent.glob(f"{path.stem}.*{suffix}")))
    unique = []
    for candidate in candidates:
        if candidate not in unique and candidate.is_file():
            unique.append(candidate)
    return unique[0] if unique else None


def configured_theme() -> str:
    try:
        settings = QSettings(str(data_dir() / "settings.ini"), QSettings.IniFormat)
        value = str(settings.value("ui/theme", "dark"))
    except (TypeError, ValueError, OSError):
        return "dark"
    return "light" if value == "light" else "dark"


def configured_follow_system() -> bool:
    try:
        settings = QSettings(str(data_dir() / "settings.ini"), QSettings.IniFormat)
        return bool(settings.value("ui/followSystem", True, type=bool))
    except (TypeError, ValueError, OSError):
        return True


def system_scale_factor() -> float:
    """Windows 系统 DPI 缩放，例如 125% 返回 1.25。"""
    if sys.platform != "win32":
        return 1.0
    try:
        dpi = int(ctypes.windll.user32.GetDpiForSystem())
    except Exception:  # noqa: BLE001
        try:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = int(ctypes.windll.gdi32.GetDeviceCaps(hdc, 88))
            ctypes.windll.user32.ReleaseDC(0, hdc)
        except Exception:  # noqa: BLE001
            dpi = 96
    return max(0.5, dpi / 96.0)


def configured_ui_scale() -> int:
    """读取 UI 缩放（50–200，步进 25），默认 100。"""
    try:
        settings = QSettings(str(data_dir() / "settings.ini"), QSettings.IniFormat)
        value = int(settings.value("ui/scale", 100))
    except (TypeError, ValueError, OSError):
        return 100
    value = max(50, min(200, value))
    return int(round(value / 25.0) * 25)


class LoadingPulse(QWidget):
    """不确定进度的循环加载条。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._phase = 0.0
        self.setFixedHeight(4)
        self.setMinimumWidth(160)
        self._timer = QTimer(self)
        self._timer.setInterval(32)
        self._timer.timeout.connect(self._tick)

    def _tick(self) -> None:
        self._phase = (self._phase + 0.035) % 1.0
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        track = QRectF(0, 0, self.width(), 4)
        painter.setBrush(QColor(theme_color("line")))
        painter.drawRoundedRect(track, 2, 2)
        width = self.width()
        chunk = max(36.0, width * 0.34)
        x = (width + chunk) * self._phase - chunk
        painter.setClipRect(track.toRect())
        painter.setBrush(QColor(theme_color("accent")))
        painter.drawRoundedRect(QRectF(x, 0, chunk, 4), 2, 2)


class PlayerLoadingOverlay(QWidget):
    """播放器加载遮罩：加载/缓冲时显示动画。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("playerLoading")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setAlignment(Qt.AlignCenter)
        panel = QWidget()
        panel.setObjectName("playerLoadingPanel")
        panel.setFixedWidth(240)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(18, 14, 18, 14)
        panel_layout.setSpacing(9)
        self.label = QLabel("正在加载…")
        self.label.setObjectName("playerLoadingText")
        self.label.setAlignment(Qt.AlignCenter)
        panel_layout.addWidget(self.label)
        panel_layout.addWidget(LoadingPulse())
        outer.addWidget(panel, 0, Qt.AlignCenter)
        self.hide()

    def set_message(self, text: str) -> None:
        self.label.setText(text)


class VolumePopup(QWidget):
    """点击音量图标弹出的竖向音量面板。"""

    def __init__(self, parent, slider: QSlider):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        panel = QWidget(self)
        panel.setObjectName("volumePanel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(9, 9, 9, 8)
        layout.setSpacing(6)
        self.slider = slider
        slider.setParent(panel)
        slider.setObjectName("playerVolume")
        slider.setRange(0, 100)
        slider.setFixedSize(24, 104)
        self.value_label = QLabel("90%")
        self.value_label.setObjectName("volumeValue")
        self.value_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(slider, 0, Qt.AlignHCenter)
        layout.addWidget(self.value_label)
        self.setFixedWidth(60)
        self.adjustSize()

    def set_value(self, value: int) -> None:
        self.value_label.setText(f"{value}%")

    def show_at(self, button: QWidget) -> None:
        self.adjustSize()
        position = button.mapToGlobal(QPoint(button.width() // 2, 0))
        self.move(
            position.x() - self.width() // 2,
            position.y() - self.height() - 6,
        )
        self.show()


class SeekSlider(QSlider):
    """点击轨道直接跳转的进度条。"""

    def mousePressEvent(self, event) -> None:  # noqa: N802
        super().mousePressEvent(event)
        if event.button() == Qt.LeftButton and self.maximum() > self.minimum():
            value = QStyle.sliderValueFromPosition(
                self.minimum(),
                self.maximum(),
                int(event.position().x()),
                max(1, self.width()),
            )
            self.setValue(value)
            self.sliderMoved.emit(value)


class CirclePlayButton(QPushButton):
    """抗锯齿的圆形播放按钮，避免 QSS 圆角边框出现锯齿。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(58, 58)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_Hover, True)

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        hovered = self.underMouse()
        if hovered:
            fill = QColor(184, 169, 221, 82)
            border = QColor(184, 169, 221, 153)
        else:
            fill = QColor(0, 0, 0, 107)
            border = QColor(255, 255, 255, 56)
        if self.isDown():
            fill = QColor(184, 169, 221, 128)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(border, 1))
        painter.setBrush(fill)
        painter.drawEllipse(rect)
        icon = self.icon()
        if not icon.isNull():
            icon.paint(
                painter,
                QRect(0, 0, self.width(), self.height()),
                Qt.AlignCenter,
                QIcon.Normal,
                QIcon.Off,
            )


class PlayerWindow(QDialog):
    """桌面原生播放器：全屏、速度、音轨/字幕、画面比例、上下集。"""

    def __init__(
        self,
        base_url: str,
        item: dict,
        parent: QWidget | None = None,
        muted: bool = False,
        adjacent_callback=None,
        select_callback=None,
    ):
        super().__init__(parent)
        self.base_url = base_url
        self.item = item
        self.adjacent_callback = adjacent_callback
        self.select_callback = select_callback
        self._has_prev = bool(item.get("hasPrev"))
        self._has_next = bool(item.get("hasNext"))
        self._fullscreen = False
        self._normal_geometry = None
        self._settings_store = parent._settings() if parent is not None and hasattr(parent, "_settings") else QSettings()
        self._speed = 1.0
        self._cover_widget = None
        try:
            self._loop_mode = int(self._settings_store.value("player/loop", 0))
        except (TypeError, ValueError):
            self._loop_mode = 0
        if self._loop_mode not in (0, 1, 2):
            self._loop_mode = 0
        try:
            self._subtitle_delay = int(self._settings_store.value("player/subDelay", 0))
        except (TypeError, ValueError):
            self._subtitle_delay = 0
        self._resume_pending = True
        remember_value = self._settings_store.value("player/remember", True)
        if isinstance(remember_value, str):
            self._remember_playback = remember_value.strip().lower() in {"1", "true", "yes", "on"}
        else:
            self._remember_playback = bool(remember_value)

        self.setObjectName("playerWindow")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(item.get("name", "播放"))
        self.resize(1080, 660)
        self.setMinimumSize(720, 460)
        self.setStyleSheet(themed_qss(PLAYER_QSS, UI_THEME))
        self.setMouseTracking(True)
        self.installEventFilter(self)

        self.player = QMediaPlayer(self)
        self.player.metaDataChanged.connect(self._update_video_fps)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(self._saved_volume() / 100)
        self.audio.setMuted(bool(muted))
        self.player.setAudioOutput(self.audio)

        self._hide_controls_timer = QTimer(self)
        self._hide_controls_timer.setSingleShot(True)
        self._hide_controls_timer.timeout.connect(self._hide_fullscreen_controls)
        self._cursor_watch_timer = QTimer(self)
        self._cursor_watch_timer.setInterval(100)
        self._cursor_watch_timer.timeout.connect(self._watch_fullscreen_cursor)
        self._last_cursor_pos = QCursor.pos()
        self._loading_started_at = 0.0
        self._loading_min_until = 0.0
        self._loading_message = ""
        self._first_frame_ready = False
        self._loading_timer = QTimer(self)
        self._loading_timer.setInterval(400)
        self._loading_timer.timeout.connect(self._update_loading_label)
        self._source_pending = True
        self._autoplay_waiting = False
        self._video_fps = 25.0
        self._video_zoom = 1.0
        self._video_pan = QPointF(0, 0)
        self._video_panning = False
        self._video_pan_start = QPoint()
        self._video_pan_origin = QPointF(0, 0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.more_button = QToolButton()
        self.more_button.setObjectName("playerMore")
        self.more_button.setIcon(self._dots_icon())
        self.more_button.setIconSize(QSize(18, 18))
        self.more_button.setToolTip("更多设置")
        self.more_button.setPopupMode(QToolButton.InstantPopup)

        self.fullscreen_button = QToolButton()
        self.fullscreen_button.setObjectName("playerTool")
        self.fullscreen_button.setIcon(self._fullscreen_icon())
        self.fullscreen_button.setToolTip("退出全屏" if self._fullscreen else "全屏")
        self.fullscreen_button.setIconSize(QSize(16, 16))
        self.fullscreen_button.setToolTip("全屏")
        self.fullscreen_button.clicked.connect(self.toggle_fullscreen)
        self.play_shortcut = QShortcut(QKeySequence(Qt.Key_Space), self)
        self.play_shortcut.activated.connect(self.toggle)
        self.maximize_shortcut = QShortcut(QKeySequence(Qt.Key_F), self)
        self.maximize_shortcut.activated.connect(self.toggle_maximized)


        self.queue = [dict(entry) for entry in (item.get("queue") or [item])]
        if not any(entry.get("id") == item.get("id") for entry in self.queue):
            self.queue.insert(0, dict(item))
        self.queue_index = next(
            (index for index, entry in enumerate(self.queue) if entry.get("id") == item.get("id")),
            0,
        )

        self.body = QWidget()
        self.body_layout = QHBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(0)
        layout.addWidget(self.body, 1)

        self.video_stage = QWidget()
        self.video_stage.setObjectName("playerVideoStage")
        self.video_stage.setStyleSheet("background: #000000;")
        self.video_stage.setMouseTracking(True)
        # 用 QGraphicsVideoItem 做缩放，避免直接 resize 原生 QVideoWidget 造成黑闪；
        # 画面始终被裁切在 video_stage 内，不会盖住下方工具条。
        self.video_scene = QGraphicsScene(self)
        self.video = QGraphicsView(self.video_scene, self.video_stage)
        self.video.setObjectName("playerVideoSurface")
        self.video.setStyleSheet("background: #000000; border: none;")
        self.video.setFrameShape(QFrame.NoFrame)
        self.video.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.video.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.video.setAlignment(Qt.AlignCenter)
        self.video.setMouseTracking(True)
        self.video.setFocusPolicy(Qt.NoFocus)
        self.video_scene.setBackgroundBrush(QColor("#000000"))
        self.video_item = QGraphicsVideoItem()
        self.video_item.setAspectRatioMode(Qt.KeepAspectRatio)
        self.video_scene.addItem(self.video_item)
        self.video_surface = self.video
        self.video.installEventFilter(self)
        self.video.viewport().installEventFilter(self)
        self.video_stage.installEventFilter(self)
        self.player.setVideoOutput(self.video_item)
        video_sink = self.player.videoSink()
        if video_sink is not None:
            video_sink.videoFrameChanged.connect(self._on_video_frame)
        self.body_layout.addWidget(self.video_stage, 1)

        # 透明输入层：确保在原生视频窗口上也能收到滚轮/中键事件
        self.video_input = QWidget(self.video_stage)
        self.video_input.setObjectName("playerVideoInput")
        self.video_input.setAttribute(Qt.WA_NoSystemBackground, True)
        self.video_input.setAttribute(Qt.WA_TranslucentBackground, True)
        self.video_input.setAutoFillBackground(False)
        self.video_input.setStyleSheet("background: transparent;")
        self.video_input.setMouseTracking(True)
        self.video_input.setFocusPolicy(Qt.NoFocus)
        self.video_input.installEventFilter(self)

        self.center_play = CirclePlayButton(self.video_stage)
        self.center_play.setObjectName("playerCenterPlay")
        self.center_play.setIcon(self._icon(QStyle.SP_MediaPlay, "#ffffff"))
        self.center_play.setIconSize(QSize(26, 26))
        self.center_play.setToolTip("播放")
        self.center_play.setFocusPolicy(Qt.NoFocus)
        self.center_play.clicked.connect(self.toggle)
        self.center_play.installEventFilter(self)
        self.center_play.hide()

        self.playlist = QListWidget()
        self.playlist.setObjectName("playerPlaylist")
        self.playlist.setFixedWidth(260)
        self.playlist.itemClicked.connect(self._on_playlist_activated)
        self.playlist.hide()
        self.body_layout.addWidget(self.playlist)

        self.cover = QLabel("")
        self.cover.setObjectName("playerCover")
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setWordWrap(True)
        self.cover.setMouseTracking(True)
        self.cover.installEventFilter(self)
        self.cover.hide()
        self.body_layout.addWidget(self.cover, 1)
        self._cover_widget = self.cover

        self.loading_overlay = PlayerLoadingOverlay(self.body)
        self.loading_overlay.hide()

        self.subtitle_overlay = QLabel(self.video_stage)
        self.subtitle_overlay.installEventFilter(self)
        self.subtitle_overlay.setObjectName("playerSubtitle")
        self.subtitle_overlay.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
        self.subtitle_overlay.setWordWrap(True)
        self.subtitle_overlay.setTextFormat(Qt.PlainText)
        self.subtitle_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.subtitle_overlay.hide()
        self._cues: list[tuple[int, int, str]] = []
        self._external_subtitle_enabled = False
        self._external_subtitle_name = ""

        self.status = QLabel("")
        self.status.setObjectName("playerStatus")
        self.status.hide()
        layout.addWidget(self.status)

        self.controls = QWidget()
        self.controls.setObjectName("playerControls")
        controls_layout = QVBoxLayout(self.controls)
        controls_layout.setContentsMargins(18, 7, 18, 10)
        controls_layout.setSpacing(2)

        seek_row = QHBoxLayout()
        seek_row.setSpacing(10)
        self.elapsed_label = QLabel("0:00")
        self.elapsed_label.setObjectName("playerTime")
        self.elapsed_label.setMinimumWidth(42)
        self.elapsed_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        seek_row.addWidget(self.elapsed_label)

        self.position = SeekSlider(Qt.Horizontal)
        self.position.setObjectName("playerSeek")
        self.position.setRange(0, 0)
        self.position.setSingleStep(1000)
        self.position.setPageStep(10000)
        self.position.setFocusPolicy(Qt.NoFocus)
        self.position.sliderMoved.connect(self.player.setPosition)
        seek_row.addWidget(self.position, 1)

        self.duration_label = QLabel("0:00")
        self.duration_label.setObjectName("playerTime")
        self.duration_label.setMinimumWidth(42)
        seek_row.addWidget(self.duration_label)
        controls_layout.addLayout(seek_row)

        self.back_button = QToolButton()
        self.back_button.setObjectName("playerTool")
        self.back_button.setIcon(self._icon(QStyle.SP_MediaSeekBackward))
        self.back_button.setIconSize(QSize(16, 16))
        self.back_button.setToolTip("后退 10 秒")
        self.back_button.clicked.connect(lambda: self._seek_relative(-10))

        self.prev_button = QToolButton()
        self.prev_button.setObjectName("playerTool")
        self.prev_button.setIcon(self._icon(QStyle.SP_MediaSkipBackward))
        self.prev_button.setIconSize(QSize(17, 17))
        self.prev_button.setToolTip("上一个")
        self.prev_button.setEnabled(self._has_prev)
        self.prev_button.clicked.connect(lambda: self._adjacent(-1))

        self.play_button = QPushButton()
        self.play_button.setObjectName("playerPlay")
        self.play_button.setIcon(self._icon(QStyle.SP_MediaPlay))
        self.play_button.setIconSize(QSize(20, 20))
        self.play_button.setFixedSize(40, 40)
        self.play_button.setToolTip("播放/暂停 (空格)")
        self.play_button.clicked.connect(self.toggle)

        self.next_button = QToolButton()
        self.next_button.setObjectName("playerTool")
        self.next_button.setIcon(self._icon(QStyle.SP_MediaSkipForward))
        self.next_button.setIconSize(QSize(17, 17))
        self.next_button.setToolTip("下一个")
        self.next_button.setEnabled(self._has_next)
        self.next_button.clicked.connect(lambda: self._adjacent(1))

        self.forward_button = QToolButton()
        self.forward_button.setObjectName("playerTool")
        self.forward_button.setIcon(self._icon(QStyle.SP_MediaSeekForward))
        self.forward_button.setIconSize(QSize(16, 16))
        self.forward_button.setToolTip("前进 10 秒")
        self.forward_button.clicked.connect(lambda: self._seek_relative(10))

        self.speed_button = QToolButton()
        self.speed_button.setObjectName("playerSpeed")
        self.speed_button.setText("1×")
        self.speed_button.setToolTip("播放速度")
        self.speed_button.setPopupMode(QToolButton.InstantPopup)
        self.speed_menu = QMenu(self)
        for rate in (0.5, 0.75, 1.0, 1.25, 1.5, 2.0):
            action = self.speed_menu.addAction(f"{rate:g}×")
            action.setCheckable(True)
            action.triggered.connect(lambda checked, value=rate: self._set_speed(value))
        self.speed_button.setMenu(self.speed_menu)

        self.mute_button = QToolButton()
        self.mute_button.setObjectName("playerTool")
        self.mute_button.setIcon(self._icon(QStyle.SP_MediaVolume))
        self.mute_button.setIconSize(QSize(17, 17))
        self.mute_button.setToolTip("音量")
        self.mute_button.clicked.connect(self._toggle_volume_popup)

        self.volume = QSlider(Qt.Vertical)
        self.volume.setObjectName("playerVolume")
        self.volume.setRange(0, 100)
        self.volume.setValue(self._saved_volume())
        self.volume.valueChanged.connect(self._on_volume)
        self.volume_popup = VolumePopup(self, self.volume)
        self.volume.valueChanged.connect(self.volume_popup.set_value)
        self.volume_popup.set_value(self.volume.value())

        left_group = QWidget()
        left_layout = QHBoxLayout(left_group)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)
        left_layout.addWidget(self.speed_button)
        left_layout.addStretch(1)
        left_group.setFixedWidth(142)

        center_group = QWidget()
        center_layout = QHBoxLayout(center_group)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(2)
        center_layout.addWidget(self.back_button)
        center_layout.addWidget(self.prev_button)
        center_layout.addWidget(self.play_button)
        center_layout.addWidget(self.next_button)
        center_layout.addWidget(self.forward_button)

        right_group = QWidget()
        right_layout = QHBoxLayout(right_group)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(2)
        right_layout.addStretch(1)
        right_layout.addWidget(self.mute_button)
        right_layout.addWidget(self.more_button)
        right_layout.addWidget(self.fullscreen_button)
        right_group.setFixedWidth(142)

        toolbar = QGridLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setHorizontalSpacing(0)
        toolbar.addWidget(left_group, 0, 0)
        toolbar.addWidget(center_group, 0, 1, Qt.AlignCenter)
        toolbar.addWidget(right_group, 0, 2)
        toolbar.setColumnStretch(0, 1)
        toolbar.setColumnStretch(2, 1)
        controls_layout.addLayout(toolbar)

        # 隐藏的旧按钮保留给状态更新使用，真正的入口在“更多”菜单
        self.subtitle_button = QToolButton(self)
        self.subtitle_button.hide()
        self.subtitle_menu = QMenu("字幕", self)
        self.subtitle_button.setMenu(self.subtitle_menu)

        self.audio_button = QToolButton(self)
        self.audio_button.hide()
        self.audio_menu = QMenu("音轨", self)
        self.audio_button.setMenu(self.audio_menu)

        self.aspect_button = QToolButton(self)
        self.aspect_button.hide()
        self.aspect_menu = QMenu("画面", self)
        for label, mode in (
            ("适应窗口", Qt.KeepAspectRatio),
            ("拉伸填充", Qt.IgnoreAspectRatio),
            ("裁剪填充", Qt.KeepAspectRatioByExpanding),
        ):
            action = self.aspect_menu.addAction(label)
            action.triggered.connect(
                lambda checked, value=mode: self.video_item.setAspectRatioMode(value)
            )
        self.aspect_button.setMenu(self.aspect_menu)

        self.playlist_button = QToolButton(self)
        self.playlist_button.hide()
        self.playlist_button.setCheckable(True)
        self.playlist_button.clicked.connect(self._toggle_playlist)

        self.loop_button = QToolButton(self)
        self.loop_button.hide()
        self.loop_button.clicked.connect(self._cycle_loop)

        self.snapshot_button = QToolButton(self)
        self.snapshot_button.hide()
        self.snapshot_button.clicked.connect(self.save_snapshot)

        self.settings_menu = QMenu(self)
        self.playlist_action = self.settings_menu.addAction(
            self._icon(QStyle.SP_FileDialogListView), "播放列表"
        )
        self.playlist_action.setCheckable(True)
        self.playlist_action.triggered.connect(self._toggle_playlist)
        self.snapshot_action = self.settings_menu.addAction(
            self._icon(QStyle.SP_DialogSaveButton),
            "保存当前帧",
            self.save_snapshot,
        )

        loop_menu = self.settings_menu.addMenu("循环")
        self.loop_actions: list[QAction] = []
        for mode, label in ((0, "关闭循环"), (1, "列表循环"), (2, "单集循环")):
            action = loop_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(mode == self._loop_mode)
            action.triggered.connect(
                lambda checked, value=mode: self._set_loop_mode(value)
            )
            self.loop_actions.append(action)

        self.settings_menu.addSeparator()
        self.settings_menu.addMenu(self.subtitle_menu)
        self.settings_menu.addMenu(self.audio_menu)
        self.settings_menu.addMenu(self.aspect_menu)
        self.settings_menu.addAction("重置画面缩放", self._reset_video_zoom)
        self.settings_menu.addSeparator()
        self.system_action = self.settings_menu.addAction(
            self._icon(QStyle.SP_ComputerIcon),
            "使用系统播放器",
            self.open_with_system,
        )
        shortcut_hint = self.settings_menu.addAction(
            "空格 播放/暂停 · ←/→ 单帧 · Ctrl+←/→ 5 秒 · 滚轮缩放画面 · 中键拖动画布 · Ctrl+0 复位 · F 最大化 · Esc 退出"
        )
        shortcut_hint.setEnabled(False)
        self.more_button.setMenu(self.settings_menu)
        self._refresh_icons()

        layout.addWidget(self.controls)
        for widget in (
            self.more_button,
            self.fullscreen_button,
            self.prev_button,
            self.play_button,
            self.center_play,
            self.next_button,
            self.back_button,
            self.forward_button,
            self.speed_button,
            self.mute_button,
            self.volume,
            self.subtitle_button,
            self.audio_button,
            self.aspect_button,
            self.playlist_button,
            self.loop_button,
            self.snapshot_button,
        ):
            widget.setFocusPolicy(Qt.NoFocus)

        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.errorOccurred.connect(self._on_error)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        self.player.tracksChanged.connect(self._refresh_track_menus)
        self.player.bufferProgressChanged.connect(self._on_buffer_progress)

        self._apply_speed(self._saved_speed())
        self._update_mute_button()
        if item.get("kind") == "audio":
            self.resize(760, 460)
            self.setMinimumSize(560, 380)
        self._apply_media_kind(item.get("kind", "video"))
        self._show_loading()
        self._populate_playlist()
        self._load_external_subtitles()
        self._resume_timer = QTimer(self)
        self._resume_timer.setInterval(5000)
        self._resume_timer.timeout.connect(self._save_resume)
        self._resume_timer.start()
        self.setFocusPolicy(Qt.StrongFocus)
        # 先让窗口和加载遮罩显示出来，再开始读取大文件
        QTimer.singleShot(0, self._start_playback)

    # -------------------------------------------------------------- 状态/来源

    def _fullscreen_icon(self) -> QIcon:
        color = QColor("#d2d2d6" if UI_THEME == "dark" else "#3c3c44")
        pixmap = QPixmap(40, 40)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(color)
        pen.setWidthF(2.2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        # 四个向外展开的角，简洁的全屏标识
        painter.drawLine(9, 15, 9, 9)
        painter.drawLine(9, 9, 15, 9)
        painter.drawLine(25, 9, 31, 9)
        painter.drawLine(31, 9, 31, 15)
        painter.drawLine(31, 25, 31, 31)
        painter.drawLine(31, 31, 25, 31)
        painter.drawLine(15, 31, 9, 31)
        painter.drawLine(9, 31, 9, 25)
        painter.end()
        return QIcon(pixmap)

    def _dots_icon(self) -> QIcon:
        color = QColor("#d2d2d6" if UI_THEME == "dark" else "#3c3c44")
        pixmap = QPixmap(36, 36)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        for x in (8, 18, 28):
            painter.drawEllipse(QPointF(x, 18), 2.2, 2.2)
        painter.end()
        return QIcon(pixmap)

    def _icon(self, standard, color: str | None = None) -> QIcon:
        color = color or ("#d2d2d6" if UI_THEME == "dark" else "#3c3c44")
        if color in ("#d2d2d6", "#3c3c44") and standard in (
            QStyle.SP_MediaPlay,
            QStyle.SP_MediaPause,
        ):
            color = "#171021"
        pixmap = self.style().standardIcon(standard).pixmap(QSize(48, 48))
        if pixmap.isNull():
            return QIcon()
        tinted = QPixmap(pixmap.size())
        tinted.fill(Qt.transparent)
        painter = QPainter(tinted)
        painter.drawPixmap(0, 0, pixmap)
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(tinted.rect(), QColor(color))
        painter.end()
        return QIcon(tinted)

    def _refresh_icons(self) -> None:
        self.more_button.setIcon(self._dots_icon())
        self.fullscreen_button.setIcon(self._fullscreen_icon())
        self.fullscreen_button.setToolTip("退出全屏" if self._fullscreen else "全屏")
        self.prev_button.setIcon(self._icon(QStyle.SP_MediaSkipBackward))
        self.next_button.setIcon(self._icon(QStyle.SP_MediaSkipForward))
        self.back_button.setIcon(self._icon(QStyle.SP_MediaSeekBackward))
        self.forward_button.setIcon(self._icon(QStyle.SP_MediaSeekForward))
        self.mute_button.setIcon(
            self._icon(
                QStyle.SP_MediaVolumeMuted
                if self.audio.isMuted()
                else QStyle.SP_MediaVolume
            )
        )
        self.play_button.setIcon(
            self._icon(
                QStyle.SP_MediaPause
                if self.player.playbackState() == QMediaPlayer.PlayingState
                else QStyle.SP_MediaPlay
            )
        )
        self.center_play.setIcon(self._icon(QStyle.SP_MediaPlay, "#ffffff"))
        self.playlist_action.setIcon(self._icon(QStyle.SP_FileDialogListView))
        self.snapshot_action.setIcon(self._icon(QStyle.SP_DialogSaveButton))
        self.system_action.setIcon(self._icon(QStyle.SP_ComputerIcon))

    def apply_theme(self, theme: str) -> None:
        self.setStyleSheet(themed_qss(PLAYER_QSS, theme))
        self._refresh_icons()
        self.update()

    def _saved_volume(self) -> int:
        try:
            value = int(self._settings_store.value("player/volume", 90))
        except (TypeError, ValueError):
            value = 90
        return max(0, min(100, value))

    def _saved_speed(self) -> float:
        try:
            value = float(self._settings_store.value("player/speed", 1.0))
        except (TypeError, ValueError):
            value = 1.0
        return value if value in {0.5, 0.75, 1.0, 1.25, 1.5, 2.0} else 1.0

    def _start_playback(self) -> None:
        # 先置等待标记，避免 setSource 同步发出 Loaded 时错过自动播放
        self._autoplay_waiting = True
        if self._source_pending:
            self._set_source()
        if self.player.mediaStatus() in (
            QMediaPlayer.LoadedMedia,
            QMediaPlayer.BufferedMedia,
        ) and self._autoplay_waiting:
            self._autoplay_waiting = False
            self.player.play()

    def _set_source(self) -> None:
        stream = self.item.get("stream")
        local_path = self.item.get("path")
        source = None
        if local_path and Path(local_path).is_file():
            # 桌面端直接读本地文件，避免 HTTP Range/FFmpeg 流式读取导致
            # “File ended prematurely” 和首帧加载慢
            source = QUrl.fromLocalFile(str(Path(local_path)))
        elif stream:
            source = QUrl(f"{self.base_url}{stream}")
        if source is None:
            self._autoplay_waiting = False
            self.status.setText("该文件没有可播放的流。")
            self.status.show()
            return
        self._source_pending = False
        self._show_loading("正在打开音频…" if self.item.get("kind") == "audio" else "正在打开视频…")
        self.player.setSource(source)

    def _set_speed(self, rate: float) -> None:
        self._speed = rate
        self.player.setPlaybackRate(rate)
        self.speed_button.setText(f"{rate:g}×")
        try:
            self._settings_store.setValue("player/speed", rate)
        except Exception:  # noqa: BLE001
            pass
        for action in self.speed_menu.actions():
            action.setChecked(action.text() == f"{rate:g}×")

    def _apply_speed(self, rate: float) -> None:
        self._speed = rate
        self.player.setPlaybackRate(rate)
        self.speed_button.setText(f"{rate:g}×")
        for action in self.speed_menu.actions():
            action.setChecked(action.text() == f"{rate:g}×")

    def _on_volume(self, value: int) -> None:
        self.audio.setVolume(value / 100)
        if value > 0 and self.audio.isMuted():
            self.audio.setMuted(False)
        self._update_mute_button()

    def _update_mute_button(self) -> None:
        muted = self.audio.isMuted() or self.volume.value() == 0
        self.mute_button.setIcon(
            self._icon(QStyle.SP_MediaVolumeMuted if muted else QStyle.SP_MediaVolume)
        )
        self.mute_button.setToolTip("音量")

    def _toggle_volume_popup(self) -> None:
        if self.volume_popup.isVisible():
            self.volume_popup.hide()
        else:
            self.volume_popup.show_at(self.mute_button)

    def _toggle_mute(self) -> None:
        if self.audio.isMuted():
            self.audio.setMuted(False)
            if self.volume.value() == 0:
                self.volume.setValue(50)
        else:
            self.audio.setMuted(True)
        self._update_mute_button()

    def set_muted(self, muted: bool) -> None:
        self.audio.setMuted(bool(muted))
        self._update_mute_button()

    # -------------------------------------------------------------- 播放控制

    def _update_video_fps(self) -> None:
        try:
            value = self.player.metaData().value(QMediaMetaData.VideoFrameRate)
            fps = float(value)
            if 1.0 < fps < 240.0:
                self._video_fps = fps
        except (TypeError, ValueError):
            pass

    def _step_frame(self, direction: int) -> None:
        if self.item.get("kind") != "video":
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        fps = max(1.0, min(240.0, self._video_fps or 25.0))
        frame_ms = 1000.0 / fps
        position = self.player.position()
        target = int(round((round(position / frame_ms) + direction) * frame_ms))
        duration = self.player.duration()
        if duration > 0:
            target = min(duration - int(frame_ms), target)
        target = max(0, target)
        self.player.setPosition(target)

    def toggle(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self._autoplay_waiting = False
            self.player.play()

    def _seek_relative(self, seconds: int) -> None:
        target = max(0, min(self.player.duration(), self.player.position() + seconds * 1000))
        self.player.setPosition(target)

    def _on_position(self, position: int) -> None:
        if not self.position.isSliderDown():
            self.position.setValue(position)
        self._update_time()
        self._render_subtitle(position)
        if self.loading_overlay.isVisible():
            self._maybe_finish_loading()

    def _on_duration(self, duration: int) -> None:
        self.position.setRange(0, max(duration, 0))
        self._update_time()
        self._try_resume()

    def _update_time(self) -> None:
        self.elapsed_label.setText(fmt_time(self.player.position()))
        self.duration_label.setText(fmt_time(self.player.duration()))

    def _on_state(self, state) -> None:  # noqa: ANN001
        playing = state == QMediaPlayer.PlayingState
        self.play_button.setIcon(
            self._icon(QStyle.SP_MediaPause if playing else QStyle.SP_MediaPlay)
        )
        self.play_button.setToolTip("暂停 (空格)" if playing else "播放 (空格)")
        self._maybe_finish_loading()
        self._update_center_play()

    def _on_media_status(self, status) -> None:  # noqa: ANN001
        if status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            self._update_video_fps()
            self._refresh_track_menus()
            self._try_resume()
            if self._autoplay_waiting:
                self._autoplay_waiting = False
                self.player.play()
            self._maybe_finish_loading()
        elif status in (QMediaPlayer.LoadingMedia, QMediaPlayer.BufferingMedia):
            self._show_loading("正在缓冲…" if status == QMediaPlayer.BufferingMedia else None)
        elif status == QMediaPlayer.StalledMedia:
            self._show_loading("连接较慢，正在等待…")
        elif status in (QMediaPlayer.EndOfMedia, QMediaPlayer.InvalidMedia):
            self._hide_loading()
            if status == QMediaPlayer.EndOfMedia:
                self._handle_end()

    def _on_error(self, error, message: str) -> None:  # noqa: ANN001
        self._autoplay_waiting = False
        # 解码/解封装失败后不要继续播放残帧，避免看起来像“没加载完就开始播”
        if self.player.playbackState() != QMediaPlayer.StoppedState:
            self.player.pause()
        self._hide_loading()
        self.status.setText(
            f"原生播放失败（{message or error}），已暂停；可在更多菜单改用系统播放器。"
        )
        self.status.show()

    def _adjacent(self, delta: int) -> None:
        if self.queue:
            target = self.queue_index + delta
            if target < 0 or target >= len(self.queue):
                if self._loop_mode == 1:
                    target %= len(self.queue)
                else:
                    return
            self._load_queue_index(target)
            return
        if self.adjacent_callback is None:
            return
        callback = self.adjacent_callback
        self.close()
        callback(delta)

    def _handle_end(self) -> None:
        self._save_resume()
        if self._loop_mode == 2:
            self.player.setPosition(0)
            self.player.play()
            return
        if self.queue_index + 1 < len(self.queue):
            self._load_queue_index(self.queue_index + 1)
            return
        if self._loop_mode == 1 and self.queue:
            self._load_queue_index(0)
            return
        self._clear_resume()
        self.status.setText("播放结束")
        self.status.show()

    def _loop_label(self) -> str:
        return {0: "循环：关", 1: "循环：列表", 2: "循环：单集"}.get(self._loop_mode, "循环：关")

    def _set_loop_mode(self, mode: int) -> None:
        self._loop_mode = mode if mode in (0, 1, 2) else 0
        self.loop_button.setText(self._loop_label())
        self._settings_store.setValue("player/loop", self._loop_mode)
        for index, action in enumerate(getattr(self, "loop_actions", [])):
            action.blockSignals(True)
            action.setChecked(index == self._loop_mode)
            action.blockSignals(False)
        self._sync_adjacent_buttons()

    def _cycle_loop(self) -> None:
        self._set_loop_mode((self._loop_mode + 1) % 3)

    def _resume_key(self) -> str:
        return f"player/pos/{self.item.get('id', '')}"

    def _try_resume(self) -> None:
        if not self._resume_pending:
            return
        if not self._remember_playback:
            self._resume_pending = False
            self._clear_resume()
            return
        if self.player.mediaStatus() not in (
            QMediaPlayer.LoadedMedia,
            QMediaPlayer.BufferedMedia,
            QMediaPlayer.BufferingMedia,
        ):
            return
        duration = self.player.duration()
        if duration <= 0:
            return
        self._resume_pending = False
        try:
            saved = int(self._settings_store.value(self._resume_key(), 0))
        except (TypeError, ValueError):
            saved = 0
        if 5000 < saved < duration - 10000:
            self.player.setPosition(saved)
            self.status.setText(f"已从 {fmt_time(saved)} 继续播放")
            self.status.show()
            QTimer.singleShot(3200, self.status.hide)

    def _save_resume(self) -> None:
        if not self._remember_playback:
            return
        duration = self.player.duration()
        position = self.player.position()
        if duration <= 0:
            return
        if position < 3000 or position > duration - 3000:
            return
        self._settings_store.setValue(self._resume_key(), position)

    def _clear_resume(self) -> None:
        self._settings_store.remove(self._resume_key())

    def _show_loading(self, message: str | None = None) -> None:
        if not hasattr(self, "loading_overlay"):
            return
        self._loading_message = message or (
            "正在加载音频…" if self.item.get("kind") == "audio" else "正在加载视频…"
        )
        if not self.loading_overlay.isVisible():
            self._loading_started_at = time.monotonic()
            self._loading_min_until = self._loading_started_at + 0.8
        self.loading_overlay.set_message(self._loading_message)
        self._position_loading_overlay()
        self.loading_overlay.show()
        self.loading_overlay.raise_()
        self.center_play.hide()
        self._loading_timer.start()

    def _hide_loading(self) -> None:
        if hasattr(self, "loading_overlay"):
            self.loading_overlay.hide()
        if hasattr(self, "_loading_timer"):
            self._loading_timer.stop()
        self._update_center_play()

    def _update_loading_label(self) -> None:
        if not self.loading_overlay.isVisible():
            self._loading_timer.stop()
            return
        elapsed = max(0, int(time.monotonic() - self._loading_started_at))
        progress = self.player.bufferProgress()
        if 0 < progress < 100:
            text = f"正在缓冲 {progress}%  ·  {elapsed}s"
        elif elapsed >= 12:
            text = f"文件较大或读取较慢，仍在加载…  ·  {elapsed}s"
        elif elapsed >= 2:
            text = f"{self._loading_message}  ·  {elapsed}s"
        else:
            text = self._loading_message
        self.loading_overlay.set_message(text)

    def _on_buffer_progress(self, progress: int) -> None:
        if self.loading_overlay.isVisible() and 0 < progress < 100:
            self._update_loading_label()

    def _on_video_frame(self, frame) -> None:  # noqa: ANN001
        if frame.isValid():
            self._first_frame_ready = True
            self._maybe_finish_loading()

    def _maybe_finish_loading(self) -> None:
        if not self.loading_overlay.isVisible():
            return
        if time.monotonic() < self._loading_min_until:
            return
        if self.player.mediaStatus() not in (
            QMediaPlayer.LoadedMedia,
            QMediaPlayer.BufferedMedia,
        ):
            return
        if self.player.playbackState() != QMediaPlayer.PlayingState:
            return
        position = self.player.position()
        if self.item.get("kind") == "audio":
            if position > 0:
                self._hide_loading()
            return
        if self._first_frame_ready:
            if position >= 500:
                self._hide_loading()
            return
        # 没有视频帧信号时，至少等播放进度真正开始后再收起，避免黑屏空等
        if position >= 1200 and time.monotonic() - self._loading_started_at >= 3.0:
            self._hide_loading()

    def _update_center_play(self) -> None:
        if not hasattr(self, "center_play"):
            return
        if self.item.get("kind") == "audio" or self.loading_overlay.isVisible():
            self.center_play.hide()
            return
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.center_play.setVisible(not playing)
        if not playing:
            self.center_play.raise_()

    def _position_center_play(self) -> None:
        if not hasattr(self, "center_play"):
            return
        self.center_play.move(
            max(0, (self.video_stage.width() - self.center_play.width()) // 2),
            max(0, (self.video_stage.height() - self.center_play.height()) // 2),
        )

    def _position_loading_overlay(self) -> None:
        if not hasattr(self, "loading_overlay"):
            return
        target = self.cover if not self.cover.isHidden() else self.video_stage
        if target.isHidden():
            target = self.video_stage
        self.loading_overlay.setGeometry(target.geometry())
        self.loading_overlay.raise_()

    def _apply_media_kind(self, kind: str) -> None:
        is_audio = kind == "audio"
        self.video_stage.setVisible(not is_audio)
        self.cover.setVisible(is_audio)
        self.center_play.setVisible(not is_audio)
        self._position_center_play()
        self.cover.setText(f"♪  {self.item.get('name', '')}")
        self.snapshot_button.setEnabled(not is_audio)
        self.aspect_button.setEnabled(not is_audio)
        self.subtitle_button.setEnabled((not is_audio) and bool(self._cues))
        if is_audio:
            self.subtitle_overlay.hide()
        else:
            self._position_subtitle_overlay()
        self._position_loading_overlay()

    def _populate_playlist(self) -> None:
        self.playlist.clear()
        for index, entry in enumerate(self.queue):
            name = str(entry.get("name") or entry.get("id") or "")
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, index)
            item.setToolTip(name)
            self.playlist.addItem(item)
        if self.queue:
            self.playlist.setCurrentRow(self.queue_index)
        self.playlist_button.setEnabled(len(self.queue) > 1)
        self._sync_adjacent_buttons()

    def _sync_adjacent_buttons(self) -> None:
        count = len(self.queue)
        wrap = self._loop_mode == 1 and count > 1
        self.prev_button.setEnabled(self.queue_index > 0 or wrap)
        self.next_button.setEnabled(self.queue_index < count - 1 or wrap)

    def _on_playlist_activated(self, item: QListWidgetItem) -> None:
        index = item.data(Qt.UserRole)
        if isinstance(index, int):
            self._load_queue_index(index)

    def _toggle_playlist(self, checked: bool) -> None:
        visible = bool(checked)
        self.playlist.setVisible(visible)
        for widget in (getattr(self, "playlist_action", None), getattr(self, "playlist_button", None)):
            if widget is not None:
                widget.blockSignals(True)
                widget.setChecked(visible)
                widget.blockSignals(False)

    def _load_queue_index(self, index: int, autoplay: bool = True) -> None:
        if not (0 <= index < len(self.queue)):
            return
        self._save_resume()
        self.queue_index = index
        self.item = dict(self.queue[index])
        self._resume_pending = True
        self._first_frame_ready = False
        self._cues = []
        self._external_subtitle_enabled = False
        self._external_subtitle_name = ""
        self.subtitle_overlay.hide()
        self._reset_video_zoom()
        self.player.stop()
        self.setWindowTitle(self.item.get("name", ""))
        self.playlist.setCurrentRow(index)
        self.status.hide()
        self._apply_media_kind(self.item.get("kind", "video"))
        self._show_loading()
        self._sync_adjacent_buttons()
        if self.select_callback is not None:
            self.select_callback(self.item.get("id", ""))
        self._load_external_subtitles()
        self._refresh_track_menus()
        self._source_pending = True
        self._autoplay_waiting = False
        self._video_fps = 25.0
        self._video_zoom = 1.0
        self._video_pan = QPointF(0, 0)
        self._video_panning = False
        self._video_pan_start = QPoint()
        self._video_pan_origin = QPointF(0, 0)
        if autoplay:
            QTimer.singleShot(0, self._start_playback)

    # -------------------------------------------------------------- 轨道菜单

    @staticmethod
    def _track_label(track, index: int, prefix: str) -> str:
        for key in (QMediaMetaData.Key.Language, QMediaMetaData.Key.Title):
            try:
                value = track.stringValue(key)
            except Exception:  # noqa: BLE001
                value = ""
            if value:
                return value
        return f"{prefix} {index + 1}"

    def _refresh_track_menus(self) -> None:
        try:
            subtitles = self.player.subtitleTracks() or []
            audio_tracks = self.player.audioTracks() or []
        except Exception:  # noqa: BLE001
            return

        self.subtitle_menu.clear()
        active_subtitle = self.player.activeSubtitleTrack()
        close_sub = self.subtitle_menu.addAction("关闭字幕")
        close_sub.setCheckable(True)
        close_sub.setChecked(active_subtitle < 0 and not self._external_subtitle_enabled)
        close_sub.triggered.connect(lambda checked=False: self._disable_subtitles())
        for index, track in enumerate(subtitles):
            label = self._track_label(track, index, "字幕")
            action = self.subtitle_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(active_subtitle == index and not self._external_subtitle_enabled)
            action.triggered.connect(
                lambda checked, value=index: self._use_embedded_subtitle(value)
            )
        if self._cues:
            self.subtitle_menu.addSeparator()
            external = self.subtitle_menu.addAction(
                f"外挂字幕：{self._external_subtitle_name}"
            )
            external.setCheckable(True)
            external.setChecked(self._external_subtitle_enabled)
            external.triggered.connect(self._toggle_external_subtitles)
            self.subtitle_menu.addSeparator()
            for label, delta in (("-0.5s", -500), ("+0.5s", 500)):
                action = self.subtitle_menu.addAction(f"字幕延迟 {label}")
                action.triggered.connect(
                    lambda checked=False, value=delta: self._adjust_subtitle_delay(value)
                )
            reset = self.subtitle_menu.addAction("字幕延迟重置")
            reset.triggered.connect(
                lambda checked=False: self._adjust_subtitle_delay(-self._subtitle_delay)
            )
        self.subtitle_button.setEnabled(
            self.item.get("kind") != "audio" and (bool(subtitles) or bool(self._cues))
        )

        self.audio_menu.clear()
        for index, track in enumerate(audio_tracks):
            label = self._track_label(track, index, "音轨")
            action = self.audio_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self.player.activeAudioTrack() == index)
            action.triggered.connect(
                lambda checked, value=index: self.player.setActiveAudioTrack(value)
            )
        self.audio_button.setEnabled(len(audio_tracks) > 1)

    # -------------------------------------------------------------- 外挂字幕

    def _load_external_subtitles(self) -> None:
        if self.item.get("kind") == "audio":
            return
        path = find_subtitle_file(str(self.item.get("path") or ""))
        if path is None:
            return
        cues = parse_subtitle_file(path)
        if not cues:
            return
        self._cues = cues
        self._external_subtitle_name = path.name
        self._external_subtitle_enabled = True
        self._render_subtitle(self.player.position())

    def _disable_subtitles(self) -> None:
        self._external_subtitle_enabled = False
        self.player.setActiveSubtitleTrack(-1)
        self.subtitle_overlay.hide()
        self._refresh_track_menus()

    def _use_embedded_subtitle(self, index: int) -> None:
        self._external_subtitle_enabled = False
        self.subtitle_overlay.hide()
        self.player.setActiveSubtitleTrack(index)
        self._refresh_track_menus()

    def _toggle_external_subtitles(self, checked: bool) -> None:
        self._external_subtitle_enabled = bool(checked)
        if self._external_subtitle_enabled:
            self.player.setActiveSubtitleTrack(-1)
            self._render_subtitle(self.player.position())
        else:
            self.subtitle_overlay.hide()
        self._refresh_track_menus()

    def _render_subtitle(self, position: int) -> None:
        if not self._cues or not self._external_subtitle_enabled:
            self.subtitle_overlay.hide()
            return
        text = ""
        position -= self._subtitle_delay
        for start, end, cue_text in self._cues:
            if start <= position <= end:
                text = cue_text
                break
            if start > position:
                break
        if not text:
            self.subtitle_overlay.hide()
            return
        self.subtitle_overlay.setText(text)
        self._position_subtitle_overlay()
        self.subtitle_overlay.show()
        self.subtitle_overlay.raise_()

    def _adjust_subtitle_delay(self, delta: int) -> None:
        self._subtitle_delay += delta
        self._settings_store.setValue("player/subDelay", self._subtitle_delay)
        self.status.setText(f"字幕延迟 {self._subtitle_delay / 1000:+.1f}s")
        self.status.show()
        QTimer.singleShot(2200, self.status.hide)
        self._render_subtitle(self.player.position())

    def save_snapshot(self) -> None:
        if self.item.get("kind") != "video":
            return
        try:
            image = self.player.videoSink().videoFrame().toImage()
        except Exception:  # noqa: BLE001
            image = None
        if image is None or image.isNull():
            self.status.setText("当前还没有可截取的画面")
            self.status.show()
            QTimer.singleShot(2500, self.status.hide)
            return
        folder = Path.home() / "Pictures" / "AnyFile"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            folder = Path.home()
        stem = re.sub(r'[<>:"/\\|?*]', "_", Path(self.item.get("path") or "snapshot").stem)[:80]
        default = folder / f"{stem}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        target, _ = QFileDialog.getSaveFileName(
            self, "保存截图", str(default), "PNG 图片 (*.png)"
        )
        if not target:
            return
        if image.save(target, "PNG"):
            self.status.setText(f"截图已保存：{target}")
            self.status.show()
            QTimer.singleShot(3200, self.status.hide)
        else:
            self.status.setText("截图保存失败")
            self.status.show()

    def _position_subtitle_overlay(self) -> None:
        if not hasattr(self, "subtitle_overlay") or self.video_stage.isHidden():
            return
        width = max(100, self.video_stage.width() - 32)
        height = min(96, max(48, self.video_stage.height() // 6))
        self.subtitle_overlay.setGeometry(
            16,
            max(0, self.video_stage.height() - height - 20),
            width,
            height,
        )

    def _layout_video_surface(self) -> None:
        if not hasattr(self, "video_item"):
            return
        stage_w = max(1, self.video_stage.width())
        stage_h = max(1, self.video_stage.height())
        zoom = min(5.0, max(0.25, self._video_zoom))
        self.video.setGeometry(0, 0, stage_w, stage_h)
        # 场景四周留出一屏余量，100% 缩放时中键也能真正移动画面。
        self.video.setSceneRect(-stage_w, -stage_h, stage_w * 3, stage_h * 3)
        self.video_item.setSize(QSizeF(stage_w, stage_h))
        self.video.resetTransform()
        self.video.scale(zoom, zoom)
        self.video.centerOn(
            stage_w / 2 + self._video_pan.x(),
            stage_h / 2 + self._video_pan.y(),
        )
        if hasattr(self, "video_input"):
            self.video_input.setGeometry(0, 0, stage_w, stage_h)

    def _reset_video_zoom(self) -> None:
        self._video_zoom = 1.0
        self._video_pan = QPointF(0, 0)
        self._video_panning = False
        self._layout_video_surface()

    def _video_event_position(self, obj, event) -> QPoint:
        point = event.position().toPoint()
        if obj is self.video_stage:
            return point
        return self.video_stage.mapFromGlobal(obj.mapToGlobal(point))

    def _on_video_wheel(self, obj, event) -> bool:
        if self.item.get("kind") == "audio":
            return False
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if not delta:
            return False
        old_zoom = self._video_zoom
        factor = 1.12 if delta > 0 else 1 / 1.12
        new_zoom = min(5.0, max(0.25, old_zoom * factor))
        if abs(new_zoom - old_zoom) < 0.001:
            return True
        position = self._video_event_position(obj, event)
        scene_pos = self.video.mapToScene(position)
        self._video_zoom = new_zoom
        # 先按新的缩放重绘，再补偿中心点，保证鼠标位置下的画面不跳。
        self._layout_video_surface()
        new_scene_pos = self.video.mapToScene(position)
        self._video_pan += scene_pos - new_scene_pos
        self._layout_video_surface()
        event.accept()
        return True

    def _start_video_pan(self, event) -> bool:
        if event.button() != Qt.MiddleButton:
            return False
        self._video_panning = True
        self._video_pan_start = event.globalPosition().toPoint()
        self._video_pan_origin = QPointF(self._video_pan)
        self._hide_controls_timer.stop()
        self.video_stage.setCursor(Qt.ClosedHandCursor)
        event.accept()
        return True

    def _move_video_pan(self, event) -> bool:
        if not self._video_panning:
            return False
        delta = event.globalPosition().toPoint() - self._video_pan_start
        zoom = max(0.25, self._video_zoom)
        self._video_pan = QPointF(
            self._video_pan_origin.x() - delta.x() / zoom,
            self._video_pan_origin.y() - delta.y() / zoom,
        )
        self._layout_video_surface()
        event.accept()
        return True

    def _stop_video_pan(self, event) -> bool:
        if not self._video_panning:
            return False
        self._video_panning = False
        self.video_stage.unsetCursor()
        if self._fullscreen:
            self._hide_controls_timer.start(2600)
        event.accept()
        return True

    # -------------------------------------------------------------- 全屏/窗口

    def toggle_maximized(self) -> None:
        """F/双击让播放器窗口最大化；真正的全屏只由工具栏按钮进入。"""
        if self._fullscreen:
            self.set_fullscreen(False)
            return
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def toggle_fullscreen(self) -> None:
        self.set_fullscreen(not self._fullscreen)

    def set_fullscreen(self, enabled: bool) -> None:
        if enabled == self._fullscreen:
            return
        self._fullscreen = enabled
        if enabled:
            if self.volume_popup.isVisible():
                self.volume_popup.hide()
            self._normal_geometry = self.geometry()
            self._playlist_was_visible = self.playlist.isVisible()
            self._toggle_playlist(False)
            # 全屏回到适配画面：去掉窗口里的缩放和偏移，退出全屏时再恢复。
            self._window_zoom_before_fullscreen = float(self._video_zoom)
            self._window_pan_before_fullscreen = QPointF(self._video_pan)
            self._video_zoom = 1.0
            self._video_pan = QPointF(0, 0)
            self._video_panning = False
            self.showFullScreen()
            self._layout_video_surface()
            self.controls.hide()
            self.setCursor(Qt.BlankCursor)
            self._show_fullscreen_controls()
        else:
            self.showNormal()
            if self._normal_geometry is not None:
                self.setGeometry(self._normal_geometry)
            self.controls.show()
            if getattr(self, "_playlist_was_visible", False):
                self._toggle_playlist(True)
            self.unsetCursor()
            self._hide_controls_timer.stop()
            self._cursor_watch_timer.stop()
            self._video_zoom = float(
                getattr(self, "_window_zoom_before_fullscreen", 1.0)
            )
            self._video_pan = QPointF(
                getattr(self, "_window_pan_before_fullscreen", QPointF(0, 0))
            )
            self._layout_video_surface()
        self._refresh_icons()

    def _show_fullscreen_controls(self) -> None:
        if not self._fullscreen:
            return
        position = QCursor.pos()
        moved = position != self._last_cursor_pos
        self._last_cursor_pos = position
        if self.controls.isVisible() and not moved:
            return
        self._cursor_watch_timer.stop()
        self.controls.show()
        self.unsetCursor()
        self._hide_controls_timer.start(2600)

    def _hide_fullscreen_controls(self) -> None:
        if not self._fullscreen:
            return
        if self.controls.underMouse():
            self._hide_controls_timer.start(2600)
            return
        self.controls.hide()
        self.setCursor(Qt.BlankCursor)
        self._last_cursor_pos = QCursor.pos()
        self._cursor_watch_timer.start()

    def _watch_fullscreen_cursor(self) -> None:
        if not self._fullscreen or self.controls.isVisible():
            self._cursor_watch_timer.stop()
            return
        position = QCursor.pos()
        if position != self._last_cursor_pos:
            self._show_fullscreen_controls()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Wheel and obj in (
            self.video,
            self.video_surface,
            self.video_stage,
            self.video_input,
        ):
            if self._on_video_wheel(obj, event):
                return True
        if event.type() == QEvent.MouseButtonPress:
            if self._start_video_pan(event):
                return True
        if event.type() == QEvent.MouseMove:
            if self._move_video_pan(event):
                return True
            if self._fullscreen:
                self._show_fullscreen_controls()
        if event.type() == QEvent.MouseButtonRelease:
            if self._stop_video_pan(event):
                return True
        if event.type() == QEvent.Resize and obj in (
            self.video,
            self.video_stage,
            self.video_surface,
            self.cover,
        ):
            if obj is self.video_stage:
                self._layout_video_surface()
            self._position_subtitle_overlay()
            self._position_loading_overlay()
            self._position_center_play()
        if event.type() == QEvent.MouseButtonDblClick and obj in (
            self.video,
            self.video_surface,
            self.video_stage,
            self.video_input,
            self._cover_widget,
        ):
            self.toggle_maximized()
            return True
        return super().eventFilter(obj, event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and not self.isFullScreen() and self._fullscreen:
            self.set_fullscreen(False)

    # -------------------------------------------------------------- 事件/关闭

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        parent = self.parent()
        if parent is not None and not getattr(self, "_centered", False):
            geometry = self.frameGeometry()
            geometry.moveCenter(parent.frameGeometry().center())
            self.move(geometry.topLeft())
            self._centered = True
        self._position_subtitle_overlay()
        self._layout_video_surface()
        self.setFocus()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key_Escape:
            if self._fullscreen:
                self.set_fullscreen(False)
            else:
                self.close()
        elif key == Qt.Key_Left:
            if event.modifiers() & Qt.ControlModifier:
                self._seek_relative(-5)
            else:
                self._step_frame(-1)
        elif key == Qt.Key_Right:
            if event.modifiers() & Qt.ControlModifier:
                self._seek_relative(5)
            else:
                self._step_frame(1)
        elif key == Qt.Key_J:
            self._seek_relative(-10)
        elif key == Qt.Key_L:
            self._seek_relative(10)
        elif key == Qt.Key_Up:
            self.volume.setValue(min(100, self.volume.value() + 5))
        elif key == Qt.Key_Down:
            self.volume.setValue(max(0, self.volume.value() - 5))
        elif key == Qt.Key_M:
            self._toggle_mute()
        elif key == Qt.Key_S:
            self.save_snapshot()
        elif key == Qt.Key_0 and event.modifiers() & Qt.ControlModifier:
            self._reset_video_zoom()
        elif key == Qt.Key_N:
            self._adjacent(1)
        elif key == Qt.Key_P:
            self._adjacent(-1)
        elif key == Qt.Key_BracketLeft:
            self._set_speed(max(0.5, self._speed - 0.25))
        elif key == Qt.Key_BracketRight:
            self._set_speed(min(2.0, self._speed + 0.25))
        else:
            super().keyPressEvent(event)

    def open_with_system(self) -> None:
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/open/{self.item['id']}?system=1", method="POST", data=b""
            )
            urllib.request.urlopen(request, timeout=4).read()
        except Exception:  # noqa: BLE001
            pass
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_resume()
        try:
            self._settings_store.setValue("player/volume", self.volume.value())
        except Exception:  # noqa: BLE001
            pass
        self._resume_timer.stop()
        self.player.stop()
        event.accept()


class RootFilterDialog(QDialog):
    """按扩展名过滤单个资源目录。"""

    def __init__(self, parent, path: str, extensions: list[str]):
        super().__init__(parent)
        self.setWindowTitle("资源目录过滤")
        self.resize(520, 260)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        label = QLabel(f"目录：{path}")
        label.setWordWrap(True)
        layout.addWidget(label)
        hint = QLabel("只列出这些扩展名；类型按钮可多选，留空表示全部。")
        hint.setObjectName("dockHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.input = QLineEdit(", ".join(extensions))
        self.input.setPlaceholderText("例如 mkv, mp4, avi")
        layout.addWidget(self.input)
        quick = QHBoxLayout()
        quick.setSpacing(6)
        self.kind_buttons: dict[str, QPushButton] = {}
        for kind in ("video", "image", "audio", "document", "code", "archive"):
            button = QPushButton(KIND_LABELS.get(kind, kind))
            button.setObjectName("filterQuick")
            button.setCheckable(True)
            button.toggled.connect(
                lambda checked, k=kind: self._toggle_kind(k, checked)
            )
            quick.addWidget(button)
            self.kind_buttons[kind] = button
        clear = QPushButton("全部")
        clear.setObjectName("filterQuick")
        clear.clicked.connect(self._clear_kinds)
        quick.addWidget(clear)
        quick.addStretch(1)
        layout.addLayout(quick)
        self.input.textChanged.connect(self._sync_kind_buttons)
        self._sync_kind_buttons()
        layout.addStretch(1)
        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton("取消")
        save = QPushButton("保存并扫描")
        save.setObjectName("primary")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(save)
        layout.addLayout(footer)

    def _selected_extensions(self) -> set[str]:
        return {
            part.strip().lower().lstrip(".")
            for part in self.input.text().split(",")
            if part.strip()
        }

    def _toggle_kind(self, kind: str, checked: bool) -> None:
        selected = self._selected_extensions()
        target = {str(value).strip().lower().lstrip(".") for value in EXTENSIONS.get(kind, set())}
        if checked:
            selected |= target
        else:
            selected -= target
        self.input.setText(", ".join(sorted(selected)))
        self._sync_kind_buttons()

    def _clear_kinds(self) -> None:
        self.input.clear()
        self._sync_kind_buttons()

    def _sync_kind_buttons(self) -> None:
        selected = self._selected_extensions()
        for kind, button in getattr(self, "kind_buttons", {}).items():
            target = {str(value).strip().lower().lstrip(".") for value in EXTENSIONS.get(kind, set())}
            button.blockSignals(True)
            button.setChecked(bool(target) and target <= selected)
            button.blockSignals(False)

    def values(self) -> list[str]:
        result = []
        for part in self.input.text().split(","):
            ext = part.strip().lower().lstrip(".")
            if ext and ext not in result:
                result.append(ext)
        return result


class SettingsDialog(QDialog):
    """设置面板：左侧分区，右侧内容，方便继续扩展新的设置页。"""

    def __init__(self, window: "AnyFileWindow"):
        super().__init__(window)
        self.window = window
        self.setWindowTitle("AnyFile 设置")
        self.resize(760, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        body = QHBoxLayout()
        body.setSpacing(14)

        self.nav = QListWidget()
        self.nav.setObjectName("settingsNav")
        self.nav.setFixedWidth(150)
        body.addWidget(self.nav)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)

        self.spaces_page_index = self._add_page("空间管理", self._build_spaces_page())
        roots_page = self._build_roots_page()
        self.roots_page_index = self._add_page("资源目录", roots_page)
        self._add_page("基础分类", self._build_categories_page())
        self._add_page("默认程序", self._build_default_apps_page())
        self._add_page("界面", self._build_interface_page())
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.currentRowChanged.connect(self._on_settings_page_changed)
        self.nav.setCurrentRow(self.spaces_page_index)

        layout.addLayout(body, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)
        bottom.addWidget(close_button)
        layout.addLayout(bottom)

        self.refresh_spaces()
        self.refresh_roots()
        self.load_categories()

    def _add_page(self, title: str, widget: QWidget) -> int:
        self.nav.addItem(title)
        self.stack.addWidget(widget)
        return self.nav.count() - 1

    def _on_settings_page_changed(self, index: int) -> None:
        if index == getattr(self, "spaces_page_index", -1):
            self.refresh_spaces()
        elif index == getattr(self, "roots_page_index", -1):
            self.refresh_roots()

    # ------------------------------------------------------------ 空间

    def _build_spaces_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        hint = QLabel(
            "每个空间使用独立数据库，拥有自己的资源目录、分类和标签；切换空间不会移动或删除任何文件。"
        )
        hint.setObjectName("dockHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.spaces_list = QListWidget()
        self.spaces_list.setObjectName("settingsSpaces")
        self.spaces_list.itemDoubleClicked.connect(lambda _item: self.manage_selected_space_roots())
        layout.addWidget(self.spaces_list, 1)

        first_row = QHBoxLayout()
        create_button = QPushButton("新建空间…")
        create_button.clicked.connect(self.create_space_from_settings)
        first_row.addWidget(create_button)
        rename_button = QPushButton("重命名…")
        rename_button.clicked.connect(self.rename_selected_space)
        first_row.addWidget(rename_button)
        first_row.addStretch(1)
        layout.addLayout(first_row)

        second_row = QHBoxLayout()
        activate_button = QPushButton("设为当前空间")
        activate_button.clicked.connect(self.activate_selected_space)
        second_row.addWidget(activate_button)
        roots_button = QPushButton("管理资源目录")
        roots_button.clicked.connect(self.manage_selected_space_roots)
        second_row.addWidget(roots_button)
        second_row.addStretch(1)
        delete_button = QPushButton("删除空间…")
        delete_button.clicked.connect(self.delete_selected_space)
        second_row.addWidget(delete_button)
        layout.addLayout(second_row)
        return page

    def _selected_space(self) -> dict | None:
        item = self.spaces_list.currentItem() if hasattr(self, "spaces_list") else None
        if item is None:
            return None
        return {
            "id": str(item.data(Qt.UserRole) or ""),
            "name": item.text().replace("（当前）", "").strip(),
        }

    def refresh_spaces(self) -> None:
        try:
            with urllib.request.urlopen(
                f"{self.window.base_url}/api/spaces", timeout=6
            ) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return
        active = str(data.get("active") or "default")
        active_name = str(data.get("active_name") or "默认空间")
        self.setWindowTitle(f"AnyFile 设置 · 当前空间：{active_name}")
        current = self._selected_space()
        self.spaces_list.blockSignals(True)
        self.spaces_list.clear()
        selected_row = 0
        for index, space in enumerate(data.get("spaces") or []):
            label = str(space.get("name") or "")
            if space.get("id") == active:
                label += "（当前）"
                selected_row = index
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, str(space.get("id") or ""))
            self.spaces_list.addItem(item)
            if current and current.get("id") == space.get("id"):
                selected_row = index
            elif current and current.get("id") and space.get("id") == active:
                pass
        self.spaces_list.blockSignals(False)
        if self.spaces_list.count():
            self.spaces_list.setCurrentRow(min(selected_row, self.spaces_list.count() - 1))
        self._update_roots_space_hint()

    def create_space_from_settings(self) -> None:
        name, ok = QInputDialog.getText(self, "新建空间", "空间名称：")
        if not ok or not name.strip():
            return
        try:
            request = urllib.request.Request(
                f"{self.window.base_url}/api/spaces",
                data=json.dumps({"name": name.strip()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "新建空间失败", str(exc))
            return
        space = data.get("space") or {}
        self.refresh_spaces()
        if space.get("id"):
            self.window.activate_space(str(space["id"]))
        self.refresh_spaces()
        self.nav.setCurrentRow(self.roots_page_index)

    def rename_selected_space(self) -> None:
        space = self._selected_space()
        if not space or not space.get("id"):
            return
        name, ok = QInputDialog.getText(
            self, "重命名空间", "空间名称：", text=space.get("name", "")
        )
        if not ok or not name.strip():
            return
        try:
            request = urllib.request.Request(
                f"{self.window.base_url}/api/spaces/{space['id']}",
                data=json.dumps({"name": name.strip()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=8).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "重命名失败", str(exc))
            return
        self.refresh_spaces()
        if space.get("name") == self.window._space_name:
            self.window.activate_space(space["id"])

    def activate_selected_space(self) -> None:
        space = self._selected_space()
        if not space or not space.get("id"):
            return
        self.window.activate_space(space["id"])
        self.refresh_spaces()

    def manage_selected_space_roots(self) -> None:
        space = self._selected_space()
        if not space or not space.get("id"):
            return
        self.window.activate_space(space["id"])
        self.refresh_spaces()
        self.refresh_roots()
        self.nav.setCurrentRow(self.roots_page_index)

    def delete_selected_space(self) -> None:
        space = self._selected_space()
        if not space or not space.get("id"):
            return
        if space["id"] == "default":
            QMessageBox.information(self, "无法删除", "默认空间不能删除。")
            return
        answer = QMessageBox.question(
            self,
            "删除空间",
            f"确定删除空间「{space.get('name', '')}」吗？\n\n"
            "空间的数据库和缓存会移到回收目录，分类和标签会一起删除；"
            "不会删除任何磁盘资源文件。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        active = space.get("name") == self.window._space_name
        try:
            request = urllib.request.Request(
                f"{self.window.base_url}/api/spaces/{space['id']}",
                method="DELETE",
            )
            urllib.request.urlopen(request, timeout=10).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "删除空间失败", str(exc))
            return
        if active:
            self.window.activate_space("default")
        self.refresh_spaces()

    # ------------------------------------------------------------ 资源目录

    def _build_roots_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.roots_space_hint = QLabel("当前正在配置空间：默认空间")
        self.roots_space_hint.setObjectName("spaceContext")
        self.roots_space_hint.setAttribute(Qt.WA_StyledBackground, True)
        self.roots_space_hint.setWordWrap(True)
        self.roots_space_hint.setStyleSheet(
            "background: rgba(184,169,221,0.16);"
            "border: 1px solid rgba(184,169,221,0.45);"
            "border-radius: 5px;"
            "padding: 8px 10px;"
            "color: #e9e1fa;"
            "font-size: 13px;"
            "font-weight: 600;"
        )
        layout.addWidget(self.roots_space_hint)

        hint = QLabel("每个目录是一张可折叠卡片：右侧开关控制显示/扫描，展开后可直接配置扩展名过滤。要切换配置目标，请回到「空间管理」。")
        hint.setObjectName("dockHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.roots_scroll = QScrollArea()
        self.roots_scroll.setWidgetResizable(True)
        self.roots_scroll.setFrameShape(QFrame.NoFrame)
        self.roots_host = QWidget()
        self.roots_layout = QVBoxLayout(self.roots_host)
        self.roots_layout.setContentsMargins(0, 0, 2, 0)
        self.roots_layout.setSpacing(8)
        self.roots_layout.addStretch(1)
        self.roots_scroll.setWidget(self.roots_host)
        layout.addWidget(self.roots_scroll, 1)

        row = QHBoxLayout()
        add_button = QPushButton("添加目录…")
        add_button.clicked.connect(self.add_root)
        row.addWidget(add_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.root_cards: list[RootCard] = []
        return page

    @staticmethod
    def _root_label(root: dict) -> str:
        label = str(root.get("path", ""))
        if not root.get("exists"):
            label += "（不可用）"
        if root.get("hidden"):
            label += "（已隐藏）"
        extensions = (root.get("filter") or {}).get("include_ext") or []
        if extensions:
            preview = ", ".join(extensions[:5])
            if len(extensions) > 5:
                preview += f" 等 {len(extensions)} 项"
            label += f"（仅 {preview}）"
        if root.get("dedupe"):
            label += "（去重）"
        return label

    def refresh_roots(self) -> None:
        for card in getattr(self, "root_cards", []):
            card.deleteLater()
        self.root_cards = []
        try:
            with urllib.request.urlopen(f"{self.window.base_url}/api/roots", timeout=6) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return
        for root in data.get("roots") or []:
            card = RootCard(self, root)
            self.roots_layout.insertWidget(self.roots_layout.count() - 1, card)
            self.root_cards.append(card)
        self._update_roots_space_hint()

    def _update_roots_space_hint(self) -> None:
        if not hasattr(self, "roots_space_hint"):
            return
        try:
            with urllib.request.urlopen(
                f"{self.window.base_url}/api/spaces", timeout=5
            ) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            data = {}
        name = str(data.get("active_name") or "默认空间")
        self.roots_space_hint.setText(
            f"当前正在配置空间：{name}\n资源目录只属于这个空间。"
        )
        self.setWindowTitle(f"AnyFile 设置 · 当前空间：{name}")

    def add_root(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择资源目录", str(self.window.root))
        if not folder:
            return
        try:
            request = urllib.request.Request(
                f"{self.window.base_url}/api/roots",
                data=json.dumps({"path": folder}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(request, timeout=10).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "添加失败", str(exc))
            return
        self.refresh_roots()
        self.window.run_js("window.anyfile && window.anyfile.refresh()")

    def _build_default_apps_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        hint = QLabel(
            "为每个基础分类指定默认打开程序；留空或程序失效时使用系统默认程序。"
        )
        hint.setObjectName("dockHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        container.setObjectName("settingsApps")
        self.app_form = QVBoxLayout(container)
        self.app_form.setContentsMargins(0, 0, 4, 0)
        self.app_form.setSpacing(8)
        self.app_form.addStretch(1)
        scroll.setWidget(container)
        layout.addWidget(scroll, 1)

        actions = QHBoxLayout()
        self.app_status = QLabel("")
        self.app_status.setObjectName("dockHint")
        actions.addWidget(self.app_status, 1)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.load_default_apps)
        actions.addWidget(refresh)
        save = QPushButton("保存")
        save.clicked.connect(self.save_default_apps)
        actions.addWidget(save)
        layout.addLayout(actions)

        self.app_rows: dict[str, QLineEdit] = {}
        self.load_default_apps()
        return page

    def load_default_apps(self) -> None:
        while self.app_form.count():
            item = self.app_form.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            child = item.layout()
            if child is not None:
                while child.count():
                    sub = child.takeAt(0)
                    if sub.widget() is not None:
                        sub.widget().deleteLater()
                child.deleteLater()
        try:
            with urllib.request.urlopen(
                f"{self.window.base_url}/api/default-apps", timeout=6
            ) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            self.app_status.setText("读取默认程序失败")
            self.app_form.addStretch(1)
            return
        apps = data.get("apps") or {}
        categories = data.get("categories") or []
        self.app_rows = {}
        for category in categories:
            key = str(category.get("key") or "")
            if not key:
                continue
            row = QHBoxLayout()
            row.setSpacing(8)
            name = QLabel(str(category.get("name") or key))
            name.setMinimumWidth(90)
            name.setObjectName("appCategory")
            row.addWidget(name)
            extensions = category.get("extensions") or []
            ext_text = ", ".join(str(ext) for ext in extensions[:7])
            ext = QLabel(ext_text)
            ext.setObjectName("dockHint")
            ext.setMinimumWidth(160)
            ext.setMaximumWidth(160)
            ext.setToolTip(ext_text)
            row.addWidget(ext)
            edit = QLineEdit()
            edit.setPlaceholderText("系统默认")
            edit.setText(str(apps.get(key) or ""))
            edit.setClearButtonEnabled(True)
            row.addWidget(edit, 1)
            browse = QPushButton("浏览…")
            browse.clicked.connect(
                lambda checked=False, field=edit, label=name.text(): self._browse_default_app(
                    field, label
                )
            )
            row.addWidget(browse)
            clear = QPushButton("清除")
            clear.clicked.connect(edit.clear)
            row.addWidget(clear)
            self.app_form.addLayout(row)
            self.app_rows[key] = edit
        self.app_form.addStretch(1)
        self.app_status.setText(
            "已配置的分类会优先使用指定程序，其余使用系统默认。"
            if apps
            else "全部使用系统默认程序。"
        )

    def _browse_default_app(self, field: QLineEdit, label: str) -> None:
        if sys.platform == "win32":
            file_filter = "程序 (*.exe);;所有文件 (*.*)"
        else:
            file_filter = "所有文件 (*)"
        path, _ = QFileDialog.getOpenFileName(
            self, f"选择「{label}」的默认程序", field.text(), file_filter
        )
        if path:
            field.setText(path)

    def save_default_apps(self) -> None:
        apps = {
            key: field.text().strip()
            for key, field in self.app_rows.items()
            if field.text().strip()
        }
        try:
            request = urllib.request.Request(
                f"{self.window.base_url}/api/default-apps",
                data=json.dumps({"apps": apps}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            self.app_status.setText("保存失败")
            return
        if data.get("ok"):
            self.app_status.setText("已保存，未配置的分类继续使用系统默认程序。")
        else:
            self.app_status.setText("保存失败")

    # ------------------------------------------------------------ 界面

    def _build_interface_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        hint = QLabel("调整整个 AnyFile 界面的缩放比例。保存后需要重启 AnyFile 才会完整生效。")
        hint.setObjectName("dockHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        theme_row = QHBoxLayout()
        theme_label = QLabel("配色方案")
        theme_label.setObjectName("dockHint")
        theme_row.addWidget(theme_label)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("深色", "dark")
        self.theme_combo.addItem("浅色", "light")
        current_theme = str(self.window._settings().value("ui/theme", "dark"))
        theme_index = self.theme_combo.findData(current_theme)
        if theme_index >= 0:
            self.theme_combo.setCurrentIndex(theme_index)
        theme_row.addWidget(self.theme_combo)
        theme_row.addStretch(1)
        layout.addLayout(theme_row)

        self.follow_scale = QCheckBox("跟随系统缩放")
        self.follow_scale.setChecked(
            self.window._settings().value("ui/followSystem", True, type=bool)
        )
        layout.addWidget(self.follow_scale)

        row = QHBoxLayout()
        label = QLabel("UI 缩放")
        label.setObjectName("dockHint")
        row.addWidget(label)
        self.scale_combo = QComboBox()
        for value in range(50, 201, 25):
            self.scale_combo.addItem(f"{value}%", value)
        try:
            current = int(self.window._settings().value("ui/scale", 100))
        except (TypeError, ValueError):
            current = 100
        index = self.scale_combo.findData(current)
        if index >= 0:
            self.scale_combo.setCurrentIndex(index)
        row.addWidget(self.scale_combo)
        row.addStretch(1)
        save_button = QPushButton("保存")
        save_button.clicked.connect(self.save_interface)
        row.addWidget(save_button)
        layout.addLayout(row)

        system_percent = round(system_scale_factor() * 100)
        system_hint = QLabel(
            f"当前系统缩放约 {system_percent}%。勾选时 UI 缩放叠加在系统缩放上；"
            "取消后按所选比例绝对缩放。重启 AnyFile 后生效。"
        )
        system_hint.setObjectName("dockHint")
        system_hint.setWordWrap(True)
        layout.addWidget(system_hint)

        self.interface_status = QLabel("")
        self.interface_status.setObjectName("dockHint")
        layout.addWidget(self.interface_status)
        layout.addStretch(1)
        return page

    def save_interface(self) -> None:
        value = int(self.scale_combo.currentData() or 100)
        follow = self.follow_scale.isChecked()
        theme = str(self.theme_combo.currentData() or "dark")
        settings = self.window._settings()
        settings.setValue("ui/scale", value)
        settings.setValue("ui/followSystem", follow)
        settings.setValue("ui/theme", theme)
        self.window.apply_theme(theme)
        mode = f"跟随系统 + {value}%" if follow else f"绝对 {value}%"
        theme_name = "浅色" if theme == "light" else "深色"
        self.interface_status.setText(
            f"配色已切换为{theme_name}；缩放：{mode}，重启 AnyFile 后生效"
        )

    # ------------------------------------------------------------ 基础分类

    def _build_categories_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        hint = QLabel("基础分类决定文件归入哪一类；扩展名逗号分隔、不带点。自定义分类可以选择预览类型。")
        hint.setObjectName("dockHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        header = QHBoxLayout()
        for text_value, stretch in (("名称", 2), ("扩展名", 4), ("类型", 2), ("显示", 0), ("", 0)):
            label = QLabel(text_value)
            label.setObjectName("dockHint")
            header.addWidget(label, stretch)
        header.addSpacing(26)
        layout.addLayout(header)

        self.category_scroll = QScrollArea()
        self.category_scroll.setWidgetResizable(True)
        self.category_scroll.setFrameShape(QFrame.NoFrame)
        self.category_rows_host = QWidget()
        self.category_rows_layout = QVBoxLayout(self.category_rows_host)
        self.category_rows_layout.setContentsMargins(0, 0, 0, 0)
        self.category_rows_layout.setSpacing(6)
        self.category_rows_layout.addStretch(1)
        self.category_scroll.setWidget(self.category_rows_host)
        layout.addWidget(self.category_scroll, 1)

        self.category_rows: list[dict] = []

        row = QHBoxLayout()
        add_button = QPushButton("新增分类")
        add_button.clicked.connect(lambda: self._add_category_row(None))
        row.addWidget(add_button)
        row.addStretch(1)
        self.categories_status = QLabel("")
        self.categories_status.setObjectName("dockHint")
        row.addWidget(self.categories_status)
        save_button = QPushButton("保存并重新分类")
        save_button.clicked.connect(self.save_categories)
        row.addWidget(save_button)
        layout.addLayout(row)
        return page

    def _clear_category_rows(self) -> None:
        for entry in self.category_rows:
            entry["widget"].deleteLater()
        self.category_rows = []

    def _add_category_row(self, category: dict | None) -> None:
        builtin = bool(category and category.get("builtin"))
        key = category["key"] if category else f"custom_{time.time_ns()}"
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        name_input = QLineEdit(category.get("name", "") if category else "")
        name_input.setPlaceholderText("分类名称")
        ext_input = QLineEdit(", ".join(category.get("extensions", [])) if category else "")
        ext_input.setPlaceholderText("例如 srt, ass, vtt")
        base_input = QComboBox()
        for base_key, base_label in (
            ("video", "视频"),
            ("image", "图片"),
            ("audio", "音频"),
            ("document", "文档"),
            ("archive", "压缩包"),
            ("code", "代码"),
            ("other", "其他"),
        ):
            base_input.addItem(base_label, base_key)
        base = category.get("base", "document") if category else "document"
        index = base_input.findData(base)
        if index >= 0:
            base_input.setCurrentIndex(index)

        visible = CapsuleSwitch()
        visible.setToolTip("显示/隐藏这个基础分类")
        visible.setChecked(not bool(category.get("hidden")) if category else True)
        row.addWidget(name_input, 2)
        row.addWidget(ext_input, 4)
        row.addWidget(base_input, 2)
        row.addWidget(visible, 0, Qt.AlignCenter)

        if builtin:
            row.addSpacing(26)
        else:
            remove_button = QToolButton()
            remove_button.setObjectName("tagAdd")
            remove_button.setText("✕")
            remove_button.setToolTip("删除这个分类")
            remove_button.clicked.connect(lambda: self._remove_category_row(entry))
            row.addWidget(remove_button)

        entry = {
            "key": key,
            "builtin": builtin,
            "widget": widget,
            "name": name_input,
            "extensions": ext_input,
            "base": base_input,
            "visible": visible,
        }
        self.category_rows.append(entry)
        self.category_rows_layout.insertWidget(self.category_rows_layout.count() - 1, widget)

    def _remove_category_row(self, entry: dict) -> None:
        if entry in self.category_rows:
            self.category_rows.remove(entry)
            entry["widget"].deleteLater()

    def load_categories(self) -> None:
        try:
            with urllib.request.urlopen(
                f"{self.window.base_url}/api/basic-categories", timeout=6
            ) as response:
                categories = json.loads(response.read().decode("utf-8")).get("categories") or []
        except Exception:  # noqa: BLE001
            return
        self._clear_category_rows()
        for category in categories:
            self._add_category_row(category)
        self.categories_status.setText("")

    def save_categories(self) -> None:
        categories = []
        for entry in self.category_rows:
            name = entry["name"].text().strip()
            if not name:
                if entry["builtin"]:
                    QMessageBox.warning(self, "保存失败", "基础分类名称不能为空。")
                    return
                continue
            categories.append(
                {
                    "key": entry["key"],
                    "name": name,
                    "extensions": [
                        part.strip().lower().lstrip(".")
                        for part in entry["extensions"].text().split(",")
                        if part.strip()
                    ],
                    "base": entry["base"].currentData(),
                    "builtin": entry["builtin"],
                    "hidden": not entry["visible"].isChecked(),
                }
            )
        try:
            request = urllib.request.Request(
                f"{self.window.base_url}/api/basic-categories",
                data=json.dumps({"categories": categories}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=15).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(exc))
            return
        self.categories_status.setText("已保存，文件正在重新分类")
        self.load_categories()
        if hasattr(self.window, "_rebuild_categories"):
            self.window._rebuild_categories()
        self.window.run_js(
            "window.anyfile && (window.anyfile.reloadBasicLabels(), window.anyfile.refresh())"
        )


class CapsuleSwitch(QAbstractButton):
    """紧凑的胶囊开关，checked 表示开启。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(32, 18)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        checked = self.isChecked()
        track = QRectF(1, 3, 30, 12)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme_color("accent") if checked else theme_color("line")))
        painter.drawRoundedRect(track, 6, 6)
        if self.underMouse():
            painter.setPen(QPen(QColor(theme_color("accent")), 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(track, 6, 6)
        knob_x = 18 if checked else 4
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#f2f2f3" if checked else theme_color("folder")))
        painter.drawEllipse(QRectF(knob_x, 4, 10, 10))


class RootCard(QFrame):
    """资源目录卡片：折叠后只显示路径，展开后直接编辑扩展名过滤。"""

    def __init__(self, settings: "SettingsDialog", root: dict):
        super().__init__(settings)
        self.settings = settings
        self.root = dict(root)
        self.setObjectName("rootCard")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        self.arrow = QToolButton()
        self.arrow.setObjectName("rootArrow")
        self.arrow.setAutoRaise(True)
        self.arrow.setFixedWidth(20)
        self.arrow.setCursor(Qt.PointingHandCursor)
        self.arrow.clicked.connect(self._toggle_expanded)
        header.addWidget(self.arrow)

        self.path_label = QLabel(self._label())
        self.path_label.setObjectName("rootPath")
        self.path_label.setToolTip(str(self.root.get("path", "")))
        self.path_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        header.addWidget(self.path_label, 1)

        self.visible = CapsuleSwitch()
        self.visible.setToolTip("显示/隐藏该目录")
        self.visible.blockSignals(True)
        self.visible.setChecked(not self.root.get("hidden"))
        self.visible.blockSignals(False)
        self.visible.toggled.connect(self._toggle_visible)
        header.addWidget(self.visible, 0, Qt.AlignRight | Qt.AlignVCenter)
        outer.addLayout(header)

        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(26, 2, 0, 0)
        body.setSpacing(6)
        hint = QLabel("只列出这些扩展名；类型按钮可多选，留空表示全部。")
        hint.setObjectName("dockHint")
        hint.setWordWrap(True)
        body.addWidget(hint)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.filter_input = QLineEdit(", ".join((self.root.get("filter") or {}).get("include_ext") or []))
        self.filter_input.setPlaceholderText("例如 mkv, mp4, avi")
        filter_row.addWidget(self.filter_input, 1)
        save = QPushButton("保存并扫描")
        save.clicked.connect(self._save_filter)
        filter_row.addWidget(save)
        body.addLayout(filter_row)

        quick = QHBoxLayout()
        quick.setSpacing(6)
        self.kind_buttons: dict[str, QPushButton] = {}
        for kind in ("video", "image", "audio", "document", "code", "archive"):
            button = QPushButton(KIND_LABELS.get(kind, kind))
            button.setObjectName("filterQuick")
            button.setCheckable(True)
            button.toggled.connect(
                lambda checked, k=kind: self._toggle_kind(k, checked)
            )
            quick.addWidget(button)
            self.kind_buttons[kind] = button
        clear = QPushButton("全部")
        clear.setObjectName("filterQuick")
        clear.clicked.connect(self._clear_kinds)
        quick.addWidget(clear)
        quick.addStretch(1)
        body.addLayout(quick)
        self.filter_input.textChanged.connect(self._sync_kind_buttons)
        self._sync_kind_buttons()

        dedupe_row = QHBoxLayout()
        dedupe_label = QLabel("相同内容只保留一份")
        dedupe_label.setObjectName("dockHint")
        dedupe_row.addWidget(dedupe_label)
        dedupe_row.addStretch(1)
        self.dedupe = CapsuleSwitch()
        self.dedupe.setToolTip("开启后，相同内容的文件只保留一条索引")
        self.dedupe.blockSignals(True)
        self.dedupe.setChecked(bool(self.root.get("dedupe")))
        self.dedupe.blockSignals(False)
        self.dedupe.toggled.connect(self._toggle_dedupe)
        dedupe_row.addWidget(self.dedupe)
        body.addLayout(dedupe_row)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.status = QLabel("")
        self.status.setObjectName("dockHint")
        actions.addWidget(self.status, 1)
        open_button = QPushButton("打开目录")
        open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.root.get("path", ""))))
        actions.addWidget(open_button)
        remove_button = QPushButton("移除目录")
        remove_button.clicked.connect(self._remove)
        actions.addWidget(remove_button)
        body.addLayout(actions)
        outer.addWidget(self.body)

        self._expanded = True
        self._apply_expanded()

    def _label(self) -> str:
        return SettingsDialog._root_label(self.root)

    def _toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        self._apply_expanded()

    def _apply_expanded(self) -> None:
        self.body.setVisible(self._expanded)
        self.arrow.setArrowType(Qt.DownArrow if self._expanded else Qt.RightArrow)

    def _selected_extensions(self) -> set[str]:
        return {
            part.strip().lower().lstrip(".")
            for part in self.filter_input.text().split(",")
            if part.strip()
        }

    def _toggle_kind(self, kind: str, checked: bool) -> None:
        selected = self._selected_extensions()
        target = {str(value).strip().lower().lstrip(".") for value in EXTENSIONS.get(kind, set())}
        if checked:
            selected |= target
        else:
            selected -= target
        self.filter_input.setText(", ".join(sorted(selected)))
        self._sync_kind_buttons()

    def _clear_kinds(self) -> None:
        self.filter_input.clear()
        self._sync_kind_buttons()

    def _sync_kind_buttons(self) -> None:
        selected = self._selected_extensions()
        for kind, button in getattr(self, "kind_buttons", {}).items():
            target = {str(value).strip().lower().lstrip(".") for value in EXTENSIONS.get(kind, set())}
            button.blockSignals(True)
            button.setChecked(bool(target) and target <= selected)
            button.blockSignals(False)

    def _filter_values(self) -> list[str]:
        result = []
        for part in self.filter_input.text().split(","):
            ext = part.strip().lower().lstrip(".")
            if ext and ext not in result:
                result.append(ext)
        return result

    def _toggle_dedupe(self, checked: bool) -> None:
        try:
            request = urllib.request.Request(
                f"{self.settings.window.base_url}/api/roots/{self.root.get('id')}",
                data=json.dumps({"dedupe": bool(checked)}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=10).read()
        except Exception as exc:  # noqa: BLE001
            self.dedupe.blockSignals(True)
            self.dedupe.setChecked(not checked)
            self.dedupe.blockSignals(False)
            QMessageBox.warning(self, "切换去重失败", str(exc))
            return
        self.root["dedupe"] = bool(checked)
        self.path_label.setText(self._label())
        self.status.setText("已开启去重，正在扫描" if checked else "已关闭去重，正在扫描")
        self.settings.window.run_js("window.anyfile && window.anyfile.refresh()")

    def _save_filter(self) -> None:
        extensions = self._filter_values()
        try:
            request = urllib.request.Request(
                f"{self.settings.window.base_url}/api/roots/{self.root.get('id')}",
                data=json.dumps({"filter": {"include_ext": extensions}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=10).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存过滤规则失败", str(exc))
            return
        self.root["filter"] = {"include_ext": extensions} if extensions else {}
        self.filter_input.setText(", ".join(extensions))
        self.status.setText("已保存，正在扫描")
        self.settings.window.run_js("window.anyfile && window.anyfile.refresh()")

    def _toggle_visible(self, checked: bool) -> None:
        hidden = not checked
        try:
            request = urllib.request.Request(
                f"{self.settings.window.base_url}/api/roots/{self.root.get('id')}",
                data=json.dumps({"hidden": hidden}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=8).read()
        except Exception as exc:  # noqa: BLE001
            self.visible.blockSignals(True)
            self.visible.setChecked(not hidden)
            self.visible.blockSignals(False)
            QMessageBox.warning(self, "切换失败", str(exc))
            return
        self.root["hidden"] = hidden
        self.path_label.setText(self._label())
        self.settings.window.run_js("window.anyfile && window.anyfile.refresh()")

    def _remove(self) -> None:
        answer = QMessageBox.question(
            self,
            "移除资源目录",
            f"从 AnyFile 中移除「{self.root.get('path', '')}」？\n不会删除磁盘上的文件。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            request = urllib.request.Request(
                f"{self.settings.window.base_url}/api/roots/{self.root.get('id')}", method="DELETE"
            )
            urllib.request.urlopen(request, timeout=10).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "移除失败", str(exc))
            return
        self.settings.refresh_roots()
        self.settings.window.run_js("window.anyfile && window.anyfile.refresh()")


class TagChip(QToolButton):
    """可勾选筛选、可拖到标签分组的标签胶囊。"""

    TAG_MIME = "application/x-anyfile-tag"

    def __init__(self, tag: dict, parent=None):
        super().__init__(parent)
        self.tag = dict(tag)
        self.setObjectName("tagChip")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setText(f"# {tag.get('name', '')}  0")
        self.setToolTip("点击筛选；双击重命名；拖动可移动到其他分组；右键管理标签")
        self._press_pos = None
        self._dragged = False
        self.rename_handler = None

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self.rename_handler is not None:
            handler = self.rename_handler
            tag = dict(self.tag)
            event.accept()
            QTimer.singleShot(0, lambda: handler(tag))
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
            self._dragged = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if (
            self._press_pos is None
            or not (event.buttons() & Qt.LeftButton)
            or (event.position().toPoint() - self._press_pos).manhattanLength()
            < QApplication.startDragDistance()
        ):
            super().mouseMoveEvent(event)
            return
        self._dragged = True
        mime = QMimeData()
        mime.setData(self.TAG_MIME, str(self.tag.get("id")).encode("ascii"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        pixmap = self.grab()
        if not pixmap.isNull():
            drag.setPixmap(pixmap)
        self.setDown(False)
        drag.exec(Qt.MoveAction)
        self._press_pos = None

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dragged:
            self._dragged = False
            self.setDown(False)
            return
        super().mouseReleaseEvent(event)


class TagGroupHeader(QToolButton):
    """标签分组标题，也是标签拖放目标。"""

    def __init__(self, group: dict | None, text: str, drop_handler, parent=None):
        super().__init__(parent)
        self.group = dict(group) if group else None
        self.drop_handler = drop_handler
        self.setObjectName("tagGroupHeader")
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAcceptDrops(True)
        self.setToolTip("把标签拖到这里可以移动到该分组")
        self.setContextMenuPolicy(Qt.CustomContextMenu)

    def _set_drag_active(self, active: bool) -> None:
        if bool(self.property("dragActive")) == active:
            return
        self.setProperty("dragActive", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(TagChip.TAG_MIME):
            self._set_drag_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(TagChip.TAG_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._set_drag_active(False)
        if not event.mimeData().hasFormat(TagChip.TAG_MIME):
            event.ignore()
            return
        raw = bytes(event.mimeData().data(TagChip.TAG_MIME)).decode("ascii", "ignore")
        try:
            tag_id = int(raw)
        except ValueError:
            event.ignore()
            return
        event.acceptProposedAction()
        self.drop_handler(tag_id, (self.group or {}).get("id"))


class TagGroupSection(QWidget):
    def __init__(self, group: dict | None, drop_handler, parent=None):
        super().__init__(parent)
        self.group = dict(group) if group else None
        self.drop_handler = drop_handler
        self.setObjectName("tagGroupSection")
        self.setAcceptDrops(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 1, 0, 2)
        layout.setSpacing(2)
        name = (group or {}).get("name") or "未分组"
        self.header = TagGroupHeader(group, name, drop_handler, self)
        layout.addWidget(self.header)
        self.body = QWidget(self)
        self.body.setObjectName("tagGroupBody")
        self.flow = FlowLayout(self.body, margin=2, spacing=6)
        layout.addWidget(self.body)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(TagChip.TAG_MIME):
            self.header._set_drag_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(TagChip.TAG_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self.header._set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self.header._set_drag_active(False)
        if not event.mimeData().hasFormat(TagChip.TAG_MIME):
            event.ignore()
            return
        raw = bytes(event.mimeData().data(TagChip.TAG_MIME)).decode("ascii", "ignore")
        try:
            tag_id = int(raw)
        except ValueError:
            event.ignore()
            return
        event.acceptProposedAction()
        self.drop_handler(tag_id, (self.group or {}).get("id"))


class CategoryTree(QTreeWidget):
    """支持把网页里拖出的文件投放到左侧自定义分类上。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.drop_handler = None
        self.category_move_handler = None
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)

    CATEGORY_MIME = "application/x-anyfile-category"

    @classmethod
    def _category_ids(cls, mime) -> list[int]:
        raw = bytes(mime.data(cls.CATEGORY_MIME)).decode("utf-8", "ignore").strip()
        if not raw:
            return []
        if raw.isdigit():
            return [int(raw)]
        try:
            values = json.loads(raw)
        except ValueError:
            return []
        if not isinstance(values, list):
            return []
        result = []
        for value in values:
            try:
                node_id = int(value)
            except (TypeError, ValueError):
                continue
            if node_id not in result:
                result.append(node_id)
        return result

    @staticmethod
    def _file_ids(mime) -> list[str]:
        text = mime.text().strip()
        if text.startswith("anyfile-files:"):
            return [part.strip() for part in text[len("anyfile-files:"):].split(",") if part.strip()]
        raw = bytes(mime.data("application/x-anyfile-files")).decode("utf-8", "ignore")
        if raw:
            try:
                values = json.loads(raw)
            except ValueError:
                values = []
            if isinstance(values, list):
                return [str(value) for value in values if str(value)]
        return []

    def _target(self, event):
        item = self.itemAt(event.position().toPoint())
        if item is None:
            return None
        key = item.data(0, Qt.UserRole)
        is_group = item.data(0, Qt.UserRole + 4) == "group"
        node_id = item.data(0, Qt.UserRole + 5)
        return item, key, is_group, node_id

    def selected_category_ids(self) -> list[int]:
        selected = self.selectedItems()
        node_ids = []
        for selected_item in selected:
            key = str(selected_item.data(0, Qt.UserRole) or "")
            node_id = selected_item.data(0, Qt.UserRole + 5)
            if key.startswith("custom:") and node_id is not None:
                value = int(node_id)
                if value not in node_ids:
                    node_ids.append(value)
        return node_ids

    def startDrag(self, supported_actions) -> None:  # noqa: N802
        position = self.viewport().mapFromGlobal(QCursor.pos())
        item = self.itemAt(position) or self.currentItem()
        if item is None:
            return
        node_ids = self.selected_category_ids()
        if not node_ids:
            return
        mime = QMimeData()
        mime.setData(self.CATEGORY_MIME, json.dumps(node_ids).encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        pixmap = self.viewport().grab(self.visualItemRect(item))
        if not pixmap.isNull():
            drag.setPixmap(pixmap)
        drag.exec(Qt.MoveAction)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if self._file_ids(event.mimeData()) or self._category_ids(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # noqa: N802
        target = self._target(event)
        if self._category_ids(event.mimeData()):
            group_key = str(target[1] or "") if target else ""
            if target and group_key.startswith("custom_group:") and target[2] and target[3]:
                event.acceptProposedAction()
            else:
                event.ignore()
            return
        if self._file_ids(event.mimeData()) and target and target[1]:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        target = self._target(event)
        category_ids = self._category_ids(event.mimeData())
        if category_ids:
            group_key = str(target[1] or "") if target else ""
            parent_id = int(target[3]) if target and target[3] is not None else None
            movable = [
                node_id for node_id in category_ids
                if parent_id is None or node_id != parent_id
            ]
            if (
                target
                and group_key.startswith("custom_group:")
                and target[2]
                and parent_id is not None
                and movable
                and self.category_move_handler is not None
            ):
                event.acceptProposedAction()
                self.category_move_handler(movable, parent_id)
            else:
                event.ignore()
            return

        file_ids = self._file_ids(event.mimeData())
        if not file_ids or not target or self.drop_handler is None:
            event.ignore()
            return
        _item, key, is_group, node_id = target
        event.acceptProposedAction()
        self.drop_handler(file_ids, str(key or ""), bool(is_group), node_id)


class SidebarSplitterHandle(QSplitterHandle):
    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        palette = self.palette()
        hovered = self.underMouse()
        background = (
            palette.color(QPalette.Button) if hovered else palette.color(QPalette.Window)
        )
        line = (
            palette.color(QPalette.Highlight) if hovered else palette.color(QPalette.Mid)
        )
        painter.fillRect(self.rect(), background)
        painter.fillRect(QRect(0, 0, self.width(), 1), line)


class SidebarSplitter(QSplitter):
    def createHandle(self) -> QSplitterHandle:  # noqa: N802
        return SidebarSplitterHandle(self.orientation(), self)


class AnyFileWindow(QMainWindow):
    def __init__(self, base_url: str, root: Path):
        super().__init__()
        self.base_url = base_url.rstrip("/")
        self.root = root
        self.theme = UI_THEME
        self._last_selected = ""
        self._last_mode = ""
        self._content_revision: int | None = None
        self._category_revision: str | None = None
        self._tag_revision: str | None = None
        self._mode_candidate = ""
        self._mode_candidate_count = 0
        self._pending_mode: str | None = None
        self._pending_at = 0.0
        self._last_play_nonce = None
        self._last_settings_nonce = None
        self._settings_open = False
        self._pending_space_id: str | None = None
        self._pending_space_at = 0.0
        self._players: list[PlayerWindow] = []
        self._root_count = 0
        self._muted = False
        self._last_group_id = None
        self._building_categories = False
        self.data_root = data_dir()
        remember_value = self._settings().value("player/remember", True)
        if isinstance(remember_value, str):
            self._remember_playback = remember_value.strip().lower() in {"1", "true", "yes", "on"}
        else:
            self._remember_playback = bool(remember_value)

        self.setWindowTitle(
            f"{APP_NAME}-{__version__}-Py-{platform.python_version()}-{self.base_url}"
        )
        self.setWindowIcon(build_icon())
        self.resize(1420, 900)
        self.setMinimumSize(980, 620)

        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._on_view_context_menu)

        profile = QWebEngineProfile("AnyFile", self)
        profile.setPersistentStoragePath(str(self.data_root / "webview"))
        profile.setCachePath(str(self.data_root / "webview-cache"))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.AllowPersistentCookies)
        page = QWebEnginePage(profile, self.view)
        self.view.setPage(page)
        self.view.page().setBackgroundColor(
            QColor("#f4f4f7" if self.theme == "light" else "#1f1f1f")
        )
        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, True)
        self.setCentralWidget(self.view)
        self.view.loadFinished.connect(self._on_load_finished)

        self._build_sidebar()
        self._refresh_space_name()
        self._build_detail()
        self._build_menus()
        self._attach_space_switcher()
        self._build_statusbar()
        self._prime_revision_hashes()

        self._restore_layout()
        self.view.load(QUrl(self.base_url + "/"))

        self._timer = QTimer(self)
        self._timer.setInterval(450)
        self._timer.timeout.connect(self._poll_state)
        self._timer.start()
        QTimer.singleShot(900, self._prewarm_multimedia)

    def _prewarm_multimedia(self) -> None:
        """提前初始化 QtMultimedia 后端，避免第一次点视频等好几秒。"""
        if not MULTIMEDIA_AVAILABLE or getattr(self, "_warm_player", None) is not None:
            return
        try:
            self._warm_audio = QAudioOutput(self)
            self._warm_audio.setVolume(0)
            self._warm_player = QMediaPlayer(self)
            self._warm_player.setAudioOutput(self._warm_audio)
            self._warm_video = QVideoWidget(self)
            self._warm_video.setFixedSize(2, 2)
            self._warm_video.hide()
            self._warm_player.setVideoOutput(self._warm_video)
        except Exception:  # noqa: BLE001
            self._warm_player = None

    # ---------------------------------------------------------------- 侧栏

    def _build_sidebar(self) -> None:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        # splitter 本身铺满侧栏；内容缩进放到 tree 包装层和标签面板里。
        layout.setContentsMargins(0, 10, 0, 10)
        layout.setSpacing(8)

        self.tree = CategoryTree()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(0)
        self.tree.setIndentation(0)
        self.tree.setUniformRowHeights(True)
        self.tree.setMouseTracking(True)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tree.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.tree.setItemDelegate(CategoryDelegate(self.tree))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_category_context_menu)
        self.tree.drop_handler = self._handle_category_drop
        self.tree.category_move_handler = self._handle_category_move
        self.tree.itemClicked.connect(self._on_category_clicked)
        self.tree.itemPressed.connect(self._on_category_pressed)
        self.tree.itemExpanded.connect(self._on_category_expansion_changed)
        self.tree.itemCollapsed.connect(self._on_category_expansion_changed)
        self._rebuild_categories()

        splitter = SidebarSplitter(Qt.Vertical)
        splitter.setObjectName("sidebarSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(5)
        self.sidebar_splitter = splitter
        splitter.splitterMoved.connect(self._save_sidebar_splitter)
        self.tree_container = QWidget()
        tree_layout = QVBoxLayout(self.tree_container)
        tree_layout.setContentsMargins(18, 0, 2, 0)
        tree_layout.setSpacing(0)
        self.category_controls = QWidget()
        category_controls = QHBoxLayout(self.category_controls)
        category_controls.setContentsMargins(0, 0, 0, 0)
        category_controls.setSpacing(4)
        empty_category_label = QLabel("空分类")
        empty_category_label.setObjectName("tagToggleLabel")
        category_controls.addWidget(empty_category_label)
        self.show_empty_categories = CapsuleSwitch()
        self.show_empty_categories.setAccessibleName("显示空分类")
        self.show_empty_categories.setToolTip("开启时显示没有文件的分类；关闭后隐藏空分类和空分组")
        self.show_empty_categories.setChecked(
            self._settings().value("ui/showEmptyCategories", True, type=bool)
        )
        self.show_empty_categories.toggled.connect(self._toggle_show_empty_categories)
        category_controls.addWidget(self.show_empty_categories)
        tree_layout.addWidget(self.tree)
        splitter.addWidget(self.tree_container)

        self.tag_panel = QWidget()
        tag_layout = QVBoxLayout(self.tag_panel)
        tag_layout.setContentsMargins(18, 0, 0, 0)
        tag_layout.setSpacing(2)

        tag_title_row = QHBoxLayout()
        tag_title_row.setContentsMargins(0, 0, 0, 2)
        tag_title = QLabel("标签")
        tag_title.setObjectName("dockTitleLabel")
        tag_title.setFixedHeight(28)
        tag_title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        tag_title_row.addWidget(tag_title)
        tag_title_row.addStretch(1)
        self.tag_controls = QWidget()
        tag_controls = QHBoxLayout(self.tag_controls)
        tag_controls.setContentsMargins(0, 0, 0, 0)
        tag_controls.setSpacing(4)
        empty_label = QLabel("空标签")
        empty_label.setObjectName("tagToggleLabel")
        empty_label.setToolTip("开启时显示当前分类下数量为 0 的标签")
        tag_controls.addWidget(empty_label)
        self.show_empty_tags = CapsuleSwitch()
        self.show_empty_tags.setAccessibleName("显示空标签")
        self.show_empty_tags.setToolTip("开启时显示当前分类下数量为 0 的标签")
        self.show_empty_tags.setChecked(
            self._settings().value("ui/showEmptyTags", True, type=bool)
        )
        self.show_empty_tags.toggled.connect(self._toggle_show_empty_tags)
        tag_controls.addWidget(self.show_empty_tags)
        self.tag_add_button = QToolButton(self.tag_panel)
        self.tag_add_button.setObjectName("tagAdd")
        self.tag_add_button.setText("⋯")
        self.tag_add_button.setToolTip("新建标签或标签分组")
        self.tag_add_button.setCursor(Qt.PointingHandCursor)
        self.tag_add_button.clicked.connect(self._show_tag_add_menu)
        tag_controls.addWidget(self.tag_add_button)
        tag_title_row.addWidget(self.tag_controls)
        tag_layout.addLayout(tag_title_row)

        self.tag_scroll = QScrollArea()
        self.tag_scroll.setWidgetResizable(True)
        self.tag_scroll.setFrameShape(QFrame.NoFrame)
        self.tag_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tag_container = QWidget()
        self.tag_container.setObjectName("tagContainer")
        self.tag_groups_layout = QVBoxLayout(self.tag_container)
        self.tag_groups_layout.setContentsMargins(4, 2, 4, 2)
        self.tag_groups_layout.setSpacing(2)
        self.tag_groups_layout.addStretch(1)
        self.tag_scroll.setWidget(self.tag_container)
        tag_layout.addWidget(self.tag_scroll, 1)

        self.tag_chips: list[dict] = []
        self.tag_sections: list[TagGroupSection] = []
        self._active_tag_ids: set[int] = set()
        self._rebuild_tags()

        splitter.addWidget(self.tag_panel)
        splitter.setSizes([430, 170])
        layout.addWidget(splitter, 1)

        self.sidebar_menu_button = QToolButton(self)
        self.sidebar_menu_button.setObjectName("tagAdd")
        self.sidebar_menu_button.setText("⋯")
        self.sidebar_menu_button.setToolTip("新建分类或分组")
        self.sidebar_menu_button.setCursor(Qt.PointingHandCursor)
        self.sidebar_menu_button.setPopupMode(QToolButton.InstantPopup)
        self.sidebar_menu = QMenu(self.sidebar_menu_button)
        self.sidebar_menu.addAction("新建分组", lambda: self.add_category_group_dialog(None))
        self.sidebar_menu.addAction("新建分类", self.add_category_for_selection)
        self.sidebar_menu.addSeparator()
        self.sidebar_menu.addAction("打开资源文件夹", self.window_open_folder)
        self.sidebar_menu_button.setMenu(self.sidebar_menu)
        self.category_controls.layout().addWidget(self.sidebar_menu_button)

        self.space_button = QToolButton(self)
        self.space_button.setObjectName("spaceSwitcher")
        self._space_name = "默认空间"
        self.space_button.setText("默认空间  ▾")
        self.space_button.setToolTip("切换空间")
        self.space_button.setCursor(Qt.PointingHandCursor)
        self.space_button.setPopupMode(QToolButton.InstantPopup)
        self.space_menu = QMenu(self.space_button)
        self.space_menu.aboutToShow.connect(self._fill_space_menu)
        self.space_button.setMenu(self.space_menu)

        self.sidebar_dock = QDockWidget("分类", self)
        self.sidebar_dock.setObjectName("sidebarDock")
        self.sidebar_dock.setWidget(panel)
        self.sidebar_dock.setTitleBarWidget(
            DockTitleBar(
                self.sidebar_dock,
                "分类",
                extra_widget=self.category_controls,
            )
        )
        self.sidebar_dock.setMinimumWidth(190)
        self.sidebar_dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.sidebar_dock.setFeatures(
            QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetClosable
        )
        self.addDockWidget(Qt.LeftDockWidgetArea, self.sidebar_dock)

    def _attach_space_switcher(self) -> None:
        self.space_button.setParent(self.menuBar())
        self.menuBar().setCornerWidget(self.space_button, Qt.TopRightCorner)

    def _set_space_name(self, name: str) -> None:
        name = str(name or "默认空间")
        self._space_name = name
        self.space_button.setMinimumWidth(0)
        self.space_button.setMaximumWidth(16777215)
        self.space_button.setText(f"{name}  ▾")
        self.space_button.setToolTip(f"当前空间：{name}；点击切换")
        self.space_button.setFixedWidth(max(96, self.space_button.sizeHint().width() + 4))
        self.space_button.updateGeometry()
        if hasattr(self, "menuBar"):
            self.menuBar().updateGeometry()

    def _fetch_spaces(self) -> dict:
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/spaces", timeout=5) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return {"spaces": [], "active": "default", "active_name": "默认空间"}

    def _refresh_space_name(self) -> None:
        data = self._fetch_spaces()
        name = str(data.get("active_name") or "默认空间")
        if hasattr(self, "space_button"):
            self._set_space_name(name)

    def _fill_space_menu(self) -> None:
        data = self._fetch_spaces()
        spaces = data.get("spaces") or []
        active = str(data.get("active") or "default")
        self._set_space_name(str(data.get("active_name") or "默认空间"))
        self.space_menu.clear()
        for space in spaces:
            action = self.space_menu.addAction(str(space.get("name") or ""))
            action.setCheckable(True)
            action.setChecked(space.get("id") == active)
            action.triggered.connect(
                lambda _checked=False, space_id=space.get("id"): self.activate_space(space_id)
            )
        if spaces:
            self.space_menu.addSeparator()
        self.space_menu.addAction("新建空间…", self.create_space_dialog)
        self.space_menu.addAction("空间管理…", self.open_settings)

    def activate_space(self, space_id: str) -> None:
        if not space_id:
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/spaces/{space_id}/activate",
                data=b"",
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "切换空间失败", str(exc))
            return
        active_name = str(data.get("active_name") or "默认空间")
        self._set_space_name(active_name)
        self._pending_space_id = str(space_id)
        self._pending_space_at = time.monotonic()
        self._active_tag_ids.clear()
        self._category_revision = None
        self._tag_revision = None
        self._content_revision = None
        self._last_mode = ""
        self._last_selected = ""
        self._pending_mode = None
        self._pending_at = 0.0
        if hasattr(self, "detail"):
            self.detail.clear()
        self._rebuild_categories()
        self._rebuild_tags()
        self.run_js(
            "window.anyfile && window.anyfile.reloadSpace("
            + json.dumps(str(space_id))
            + ", "
            + json.dumps(active_name)
            + ")"
        )
        self._notify(f"已切换到空间：{self._space_name}")

    def create_space_dialog(self) -> None:
        name, ok = QInputDialog.getText(self, "新建空间", "空间名称：")
        if not ok or not name.strip():
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/spaces",
                data=json.dumps({"name": name.strip()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "新建空间失败", str(exc))
            return
        space = data.get("space") or {}
        if space.get("id"):
            self.activate_space(str(space["id"]))

    def _fetch_basic_categories(self) -> list[dict]:
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/basic-categories", timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
            return data.get("categories") or []
        except Exception:  # noqa: BLE001
            return []

    def _fetch_basic_labels(self) -> dict[str, str]:
        return {
            category["key"]: category["name"]
            for category in self._fetch_basic_categories()
        }

    def _fetch_category_tree(self) -> list[dict]:
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/categories", timeout=6) as response:
                data = json.loads(response.read().decode("utf-8"))
            return data.get("tree") or []
        except Exception:  # noqa: BLE001
            return []

    def _rebuild_categories(self) -> None:
        selected_keys = {
            str(item.data(0, Qt.UserRole) or "")
            for item in self.tree.selectedItems()
        }
        scroll_value = self.tree.verticalScrollBar().value()
        self._building_categories = True
        self.tree.clear()
        self.category_items: list[QTreeWidgetItem] = []
        self._last_mode = ""
        self._mode_candidate = ""
        self._mode_candidate_count = 0
        self._pending_mode = None
        self._pending_at = 0.0

        self.basic_group = QTreeWidgetItem(["全部"])
        self.basic_group.setData(0, Qt.UserRole, "all")
        self.basic_group.setData(0, Qt.UserRole + 1, 0)
        self.basic_group.setData(0, Qt.UserRole + 2, True)
        self.basic_group.setData(0, Qt.UserRole + 3, 0)
        self.basic_group.setData(0, Qt.UserRole + 4, "group")
        self.basic_group.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.tree.addTopLevelItem(self.basic_group)

        categories = self._fetch_basic_categories()
        if not categories:
            categories = [
                {"key": key, "name": label}
                for key, label in KIND_TABS
                if key != "all"
            ]
        for category in categories:
            key = category["key"]
            item = QTreeWidgetItem([category["name"]])
            item.setData(0, Qt.UserRole, key)
            item.setData(0, Qt.UserRole + 1, 0)
            item.setData(0, Qt.UserRole + 2, False)
            item.setData(0, Qt.UserRole + 3, 1)
            item.setData(0, Qt.UserRole + 4, "category")
            self.basic_group.addChild(item)
            self.category_items.append(item)
        self._add_category_nodes(None, self._fetch_category_tree(), 0)

        saved = self._saved_expanded_groups()
        if saved is None:
            self.basic_group.setExpanded(True)
            for item in self.category_items:
                if item.data(0, Qt.UserRole + 2):
                    item.setExpanded(True)
        else:
            self.basic_group.setExpanded("all" in saved)
            for item in self.category_items:
                key = str(item.data(0, Qt.UserRole) or "")
                if item.data(0, Qt.UserRole + 2):
                    item.setExpanded(key in saved)
        if selected_keys:
            for item in [self.basic_group] + list(self.category_items):
                key = str(item.data(0, Qt.UserRole) or "")
                if key in selected_keys:
                    item.setSelected(True)
        self._building_categories = False
        self._apply_category_visibility()

        def restore_scroll() -> None:
            bar = self.tree.verticalScrollBar()
            bar.setValue(min(scroll_value, bar.maximum()))

        QTimer.singleShot(0, restore_scroll)

    def _toggle_show_empty_categories(self, checked: bool) -> None:
        self._settings().setValue("ui/showEmptyCategories", bool(checked))
        self._apply_category_visibility()

    def _apply_category_visibility(self) -> None:
        if not hasattr(self, "show_empty_categories"):
            return
        show_empty = bool(self.show_empty_categories.isChecked())
        if show_empty:
            for item in [self.basic_group] + list(self.category_items):
                item.setHidden(False)
            return

        mode = str(getattr(self, "_last_mode", "") or "")
        visible: dict[int, bool] = {}
        for item in self.category_items:
            key = str(item.data(0, Qt.UserRole) or "")
            count = int(item.data(0, Qt.UserRole + 1) or 0)
            is_group = item.data(0, Qt.UserRole + 4) == "group"
            active = key == mode
            if not is_group:
                visible[id(item)] = active or count > 0
                item.setHidden(not visible[id(item)])

        ordered = sorted(
            self.category_items,
            key=lambda entry: int(entry.data(0, Qt.UserRole + 3) or 0),
            reverse=True,
        )
        for item in ordered:
            if item.data(0, Qt.UserRole + 4) != "group":
                continue
            key = str(item.data(0, Qt.UserRole) or "")
            count = int(item.data(0, Qt.UserRole + 1) or 0)
            child_visible = any(
                not item.child(index).isHidden() for index in range(item.childCount())
            )
            active = key == mode
            show = active or count > 0 or child_visible
            visible[id(item)] = show
            item.setHidden(not show)

        basic_visible = any(
            not self.basic_group.child(index).isHidden()
            for index in range(self.basic_group.childCount())
        )
        basic_active = mode in {"all", *[
            str(item.data(0, Qt.UserRole) or "") for item in self.category_items
            if item.parent() is self.basic_group
        ]}
        self.basic_group.setHidden(not (basic_active or basic_visible))

    def _saved_expanded_groups(self) -> set[str] | None:
        raw = self._settings().value("ui/expandedGroups", "")
        if not raw:
            return None
        try:
            values = json.loads(str(raw))
        except (TypeError, ValueError):
            return None
        if not isinstance(values, list):
            return None
        return {str(value) for value in values}

    def _save_expanded_groups(self) -> None:
        keys = []
        for item in [self.basic_group] + list(self.category_items):
            if item.data(0, Qt.UserRole + 2) and item.isExpanded():
                keys.append(str(item.data(0, Qt.UserRole) or ""))
        try:
            self._settings().setValue(
                "ui/expandedGroups", json.dumps(keys, ensure_ascii=False)
            )
        except Exception:  # noqa: BLE001
            pass

    def _on_category_expansion_changed(self, _item: QTreeWidgetItem) -> None:
        if getattr(self, "_building_categories", False):
            return
        self._save_expanded_groups()

    def _add_category_nodes(self, parent: QTreeWidgetItem | None, nodes: list[dict], level: int) -> None:
        for node in nodes:
            children = node.get("children") or []
            is_group = bool(node.get("is_group", not node.get("extensions")))
            item = QTreeWidgetItem([node.get("name", "")])
            item.setData(
                0,
                Qt.UserRole,
                f"custom_group:{node['id']}" if is_group else f"custom:{node['id']}",
            )
            item.setData(0, Qt.UserRole + 1, 0)
            item.setData(0, Qt.UserRole + 2, bool(children))
            item.setData(0, Qt.UserRole + 3, level)
            item.setData(0, Qt.UserRole + 4, "group" if is_group else "category")
            item.setData(0, Qt.UserRole + 5, node["id"])
            flags = Qt.ItemIsEnabled | Qt.ItemIsDragEnabled
            if is_group:
                flags |= Qt.ItemIsSelectable | Qt.ItemIsDropEnabled
            else:
                flags |= Qt.ItemIsSelectable
            item.setFlags(flags)
            if parent is None:
                self.tree.addTopLevelItem(item)
            else:
                parent.addChild(item)
            self.category_items.append(item)
            if children:
                self._add_category_nodes(item, children, level + 1)

    def _on_category_context_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        menu = QMenu(self)
        if item is None or item is self.basic_group:
            menu.addAction("新建分组", lambda: self.add_category_group_dialog(None))
        else:
            key = item.data(0, Qt.UserRole)
            is_group = item.data(0, Qt.UserRole + 4) == "group"
            node_id = item.data(0, Qt.UserRole + 5)
            if not is_group and key and key != "group":
                views = self._fetch_quick_views()
                label = "从快速查看移除" if key in views else "添加到快速查看"
                menu.addAction(label, lambda: self._toggle_quick_view(key))
                menu.addSeparator()
                if item.parent() is self.basic_group:
                    menu.addAction("重命名", lambda: self.rename_basic_category(item))
                    menu.exec(self.tree.viewport().mapToGlobal(position))
                    return
            if is_group and node_id is not None:
                menu.addAction("新建子分组", lambda: self.add_category_group_dialog(node_id))
                menu.addAction("新建分类", lambda: self.add_category_dialog(node_id))
                menu.addAction("重命名", lambda: self.rename_category(item))
                menu.addSeparator()
                menu.addAction("删除分组", lambda: self.delete_category_node(item))
            elif node_id is not None:
                parent = item.parent()
                parent_id = parent.data(0, Qt.UserRole + 5) if parent is not None else None
                menu.addAction("新建分类", lambda: self.add_category_dialog(parent_id))
                menu.addAction("重命名", lambda: self.rename_category(item))
                menu.addSeparator()
                menu.addAction("删除分类", lambda: self.delete_category_node(item))
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def _fetch_quick_views(self) -> list[str]:
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/quick-views", timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
            return data.get("views") or []
        except Exception:  # noqa: BLE001
            return []

    def _toggle_quick_view(self, mode: str) -> None:
        views = self._fetch_quick_views()
        if mode in views and len(views) <= 1:
            QMessageBox.information(self, "快速查看", "至少需要保留一个快速查看分类。")
            return
        try:
            if mode in views:
                request = urllib.request.Request(
                    f"{self.base_url}/api/quick-views/remove",
                    data=json.dumps({"mode": mode}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            else:
                request = urllib.request.Request(
                    f"{self.base_url}/api/quick-views",
                    data=json.dumps({"mode": mode}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "操作失败", str(exc))
            return
        self.run_js("window.anyfile && window.anyfile.reloadQuickViews()")
        self._notify("已更新快速查看")

    def _fetch_tags(self) -> list[dict]:
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/tags", timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
            return data.get("tags") or []
        except Exception:  # noqa: BLE001
            return []

    def _prime_revision_hashes(self) -> None:
        """记录启动时的分类/标签签名，避免首次页面状态到达前错过外部修改。"""
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/revision", timeout=4) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return
        categories = str(data.get("categories") or "")
        tags = str(data.get("tags") or "")
        if categories:
            self._category_revision = categories
        if tags:
            self._tag_revision = tags

    def _fetch_tag_groups(self) -> list[dict]:
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/tags", timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
            return data.get("groups") or []
        except Exception:  # noqa: BLE001
            return []

    def _clear_tag_chips(self) -> None:
        while self.tag_groups_layout.count():
            item = self.tag_groups_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _rebuild_tags(self) -> None:
        if not hasattr(self, "tag_groups_layout"):
            return
        scroll_value = self.tag_scroll.verticalScrollBar().value()
        self._clear_tag_chips()
        self.tag_chips = []
        self.tag_sections = []
        groups = self._fetch_tag_groups()
        tags = self._fetch_tags()
        by_group: dict[int | None, list[dict]] = {}
        for tag in tags:
            group_id = tag.get("group_id")
            by_group.setdefault(int(group_id) if group_id is not None else None, []).append(tag)

        def add_section(group: dict | None) -> None:
            section = TagGroupSection(group, self._move_tag_to_group, self.tag_container)
            if group is not None:
                section.header.customContextMenuRequested.connect(
                    lambda pos, g=group, header=section.header: self._tag_group_menu(g, header, pos)
                )
            tags_here = by_group.get((group or {}).get("id"), [])
            for tag in tags_here:
                button = TagChip(tag, section.body)
                button.rename_handler = self.rename_tag
                button.setChecked(int(tag["id"]) in self._active_tag_ids)
                button.clicked.connect(
                    lambda checked, tid=tag["id"]: self._activate_tag(tid, checked)
                )
                button.setContextMenuPolicy(Qt.CustomContextMenu)
                button.customContextMenuRequested.connect(
                    lambda pos, item=dict(tag), widget=button: self._tag_chip_menu(item, widget, pos)
                )
                section.flow.addWidget(button)
                self.tag_chips.append(
                    {
                        "id": tag["id"],
                        "name": tag.get("name", ""),
                        "button": button,
                        "count": 0,
                        "section": section,
                    }
                )
            self.tag_groups_layout.addWidget(section)
            self.tag_sections.append(section)

        for group in groups:
            add_section(group)
        add_section(None)
        self.tag_groups_layout.addStretch(1)
        self._update_tag_visibility()

        def restore_scroll() -> None:
            bar = self.tag_scroll.verticalScrollBar()
            bar.setValue(min(scroll_value, bar.maximum()))

        QTimer.singleShot(0, restore_scroll)

    def _show_tag_add_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("新建标签", self.add_tag_dialog)
        menu.addAction("新建标签分组", self.add_tag_group_dialog)
        menu.exec(self.tag_add_button.mapToGlobal(self.tag_add_button.rect().bottomLeft()))

    def add_tag_group_dialog(self) -> None:
        name, ok = QInputDialog.getText(self, "新建标签分组", "分组名称：")
        if not ok or not name.strip():
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/tag-groups",
                data=json.dumps({"name": name.strip()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            response = urllib.request.urlopen(request, timeout=6).read()
            payload = json.loads(response.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "新建分组失败", str(exc))
            return
        self._rebuild_tags()
        self.run_js("window.anyfile && window.anyfile.reloadTags()")
        group_id = None
        for group in payload.get("groups") or []:
            if group.get("name") == name.strip():
                group_id = group.get("id")
                break
        self._notify("分组已创建，接着添加第一个标签")
        self.add_tag_dialog(group_id)

    def _tag_group_menu(self, group: dict, button: TagGroupHeader, position) -> None:
        menu = QMenu(self)
        menu.addAction("重命名分组", lambda: self.rename_tag_group(group))
        menu.addAction("删除分组", lambda: self.delete_tag_group(group))
        menu.exec(button.mapToGlobal(position))

    def rename_tag_group(self, group: dict) -> None:
        name, ok = QInputDialog.getText(
            self, "重命名标签分组", "分组名称：", text=group.get("name", "")
        )
        if not ok or not name.strip():
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/tag-groups/{group['id']}",
                data=json.dumps({"name": name.strip()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "重命名失败", str(exc))
            return
        self._rebuild_tags()
        self.run_js("window.anyfile && window.anyfile.reloadTags()")

    def delete_tag_group(self, group: dict) -> None:
        answer = QMessageBox.question(
            self,
            "删除标签分组",
            f"确定删除分组「{group.get('name', '')}」吗？里面的标签会变成未分组，不会被删除。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/tag-groups/{group['id']}", method="DELETE"
            )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "删除失败", str(exc))
            return
        self._rebuild_tags()
        self.run_js("window.anyfile && window.anyfile.reloadTags()")

    def _move_tag_to_group(self, tag_id: int, group_id: int | None) -> None:
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/tags/{tag_id}",
                data=json.dumps({"group_id": group_id}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "移动标签失败", str(exc))
            return
        # 拖放源/目标控件可能正在处理 drag/drop，延迟到事件返回后再重建
        QTimer.singleShot(0, self._after_tag_move)

    def _after_tag_move(self) -> None:
        self._rebuild_tags()
        self.run_js("window.anyfile && window.anyfile.reloadTags()")

    def _toggle_show_empty_tags(self, checked: bool) -> None:
        self._settings().setValue("ui/showEmptyTags", bool(checked))
        self._update_tag_visibility()

    def _update_tag_visibility(self) -> None:
        show_empty = bool(
            getattr(self, "show_empty_tags", None)
            and self.show_empty_tags.isChecked()
        )
        changed = False
        active = set(getattr(self, "_active_tag_ids", set()))
        for chip in self.tag_chips:
            hidden = (
                not show_empty
                and chip.get("count", 0) == 0
                and int(chip["id"]) not in active
            )
            button = chip["button"]
            if bool(button.property("tagHidden")) != hidden:
                button.setProperty("tagHidden", hidden)
                button.setVisible(not hidden)
                changed = True
        if hasattr(self, "tag_sections"):
            for section in self.tag_sections:
                section_chips = [
                    chip for chip in self.tag_chips if chip.get("section") is section
                ]
                # 只有确实有标签被显示时才显示分组；空分组也隐藏。
                visible = any(
                    show_empty
                    or chip.get("count", 0) > 0
                    or int(chip["id"]) in active
                    for chip in section_chips
                )
                if section.isVisible() != visible:
                    section.setVisible(visible)
                    changed = True
                if visible:
                    section.flow.invalidate()
                    section.body.updateGeometry()
            if changed:
                self.tag_container.updateGeometry()

    def _clear_tag_checks(self) -> None:
        for chip in self.tag_chips:
            button = chip["button"]
            button.blockSignals(True)
            button.setChecked(False)
            button.blockSignals(False)

    def _activate_tag(self, tag_id: int, checked: bool) -> None:
        if checked:
            self._active_tag_ids.add(int(tag_id))
        else:
            self._active_tag_ids.discard(int(tag_id))
        self._update_tag_visibility()
        self.run_js(
            f"window.anyfile && window.anyfile.toggleTag({tag_id}, {'true' if checked else 'false'})"
        )

    def _tag_chip_menu(self, tag: dict, button: QToolButton, position) -> None:
        menu = QMenu(self)
        menu.addAction("重命名标签", lambda: self.rename_tag(tag))
        move_menu = menu.addMenu("移动到分组")
        move_menu.addAction(
            "未分组",
            lambda: self._move_tag_to_group(int(tag["id"]), None),
        )
        for group in self._fetch_tag_groups():
            move_menu.addAction(
                group.get("name", ""),
                lambda gid=group["id"]: self._move_tag_to_group(int(tag["id"]), int(gid)),
            )
        menu.addAction("删除标签", lambda: self.delete_tag(tag))
        menu.exec(button.mapToGlobal(position))

    def rename_tag(self, tag: dict) -> None:
        name, ok = QInputDialog.getText(
            self, "重命名标签", "标签名称：", text=tag.get("name", "")
        )
        if not ok or not name.strip():
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/tags/{tag['id']}",
                data=json.dumps({"name": name.strip()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "重命名失败", str(exc))
            return
        self._rebuild_tags()
        self.run_js("window.anyfile && window.anyfile.reloadTags()")
        self._notify("标签已重命名")

    def rename_basic_category(self, item: QTreeWidgetItem) -> None:
        kind = item.data(0, Qt.UserRole)
        if not kind:
            return
        name, ok = QInputDialog.getText(
            self, "重命名基础分类", "名称：", text=item.text(0)
        )
        if not ok or not name.strip():
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/basic-labels",
                data=json.dumps({"kind": kind, "name": name.strip()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "重命名失败", str(exc))
            return
        self._rebuild_categories()
        self.run_js("window.anyfile && window.anyfile.reloadBasicLabels()")
        self._notify("基础分类已重命名")

    def rename_category(self, item: QTreeWidgetItem) -> None:
        node_id = item.data(0, Qt.UserRole + 5)
        if node_id is None:
            return
        name, ok = QInputDialog.getText(
            self, "重命名", "名称：", text=item.text(0)
        )
        if not ok or not name.strip():
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/categories/{node_id}",
                data=json.dumps({"name": name.strip()}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "重命名失败", str(exc))
            return
        self._rebuild_categories()
        self.run_js("window.anyfile && window.anyfile.reloadCategories()")
        self._notify("分类已重命名")

    def add_tag_dialog(self, group_id: int | None = None) -> None:
        name, ok = QInputDialog.getText(self, "新建标签", "标签名称：")
        if not ok or not name.strip():
            return
        payload = {"name": name.strip()}
        groups = self._fetch_tag_groups()
        if groups:
            options = ["未分组"] + [group.get("name", "") for group in groups]
            selected = 0
            if group_id is not None:
                for index, group in enumerate(groups, 1):
                    if group.get("id") == group_id:
                        selected = index
                        break
            choice, chosen = QInputDialog.getItem(
                self, "新建标签", "标签分组：", options, selected, False
            )
            if not chosen:
                return
            if choice != "未分组":
                for group in groups:
                    if group.get("name") == choice:
                        payload["group_id"] = group["id"]
                        break
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/tags",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "新建标签失败", str(exc))
            return
        self._rebuild_tags()
        self.run_js("window.anyfile && window.anyfile.reloadTags()")
        self._notify("已新建标签")

    def delete_tag(self, tag: dict) -> None:
        dialog = QMessageBox(self)
        dialog.setWindowTitle("删除标签")
        dialog.setIcon(QMessageBox.Warning)
        dialog.setText(f"确定删除标签「{tag.get('name', '')}」吗？")
        dialog.setInformativeText(
            "标签会从所有文件上移除，但不会删除、移动或修改任何文件。"
        )
        delete_button = dialog.addButton("删除标签", QMessageBox.DestructiveRole)
        cancel_button = dialog.addButton("取消", QMessageBox.RejectRole)
        dialog.setDefaultButton(cancel_button)
        dialog.exec()
        if dialog.clickedButton() is not delete_button:
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/tags/{tag['id']}", method="DELETE"
            )
            urllib.request.urlopen(request, timeout=6).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "删除失败", str(exc))
            return
        self._rebuild_tags()
        self.run_js("window.anyfile && window.anyfile.reloadTags()")
        self._notify("已删除标签")

    def _update_file_tags(self, file_ids: list[str], tag_id: int, checked: bool) -> None:
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/files/tags",
                data=json.dumps(
                    {"file_ids": file_ids, "tag_id": tag_id, "assign": checked}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(request, timeout=10).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "操作失败", str(exc))
            return
        self.run_js("window.anyfile && window.anyfile.reloadTags()")
        self._notify(f"已更新 {len(file_ids)} 个文件的标签")

    def _collect_group_nodes(self, nodes: list[dict] | None = None) -> list[dict]:
        if nodes is None:
            nodes = self._fetch_category_tree()
        result: list[dict] = []
        for node in nodes:
            if node.get("is_group"):
                result.append(node)
            result.extend(self._collect_group_nodes(node.get("children") or []))
        return result

    def _pick_group(self) -> int | None:
        groups = self._collect_group_nodes()
        if not groups:
            name, ok = QInputDialog.getText(
                self,
                "新建分组",
                "还没有自定义分组，先输入分组名称：",
                text="我的分类",
            )
            if not ok or not name.strip():
                return None
            tree = self._post_category_raw(
                {"parent_id": None, "name": name.strip(), "extensions": "", "is_group": True}
            )
            if tree is None:
                return None
            self._after_categories_changed()
            for node in self._collect_group_nodes(tree):
                if node.get("name") == name.strip():
                    return node["id"]
            return None
        if len(groups) == 1:
            return groups[0]["id"]
        labels = [group["name"] for group in groups]
        choice, ok = QInputDialog.getItem(
            self, "选择分组", "把新分类放到哪个分组：", labels, 0, False
        )
        if not ok:
            return None
        return groups[labels.index(choice)]["id"]

    def add_category_for_selection(self) -> None:
        groups = self._collect_group_nodes()
        group_ids = {group["id"] for group in groups}
        item = self.tree.currentItem()
        parent_id = None
        if item is not None and item is not self.basic_group:
            if item.data(0, Qt.UserRole + 4) == "group":
                parent_id = item.data(0, Qt.UserRole + 5)
            else:
                parent = item.parent()
                if parent is not None and parent is not self.basic_group:
                    parent_id = parent.data(0, Qt.UserRole + 5)
        if parent_id not in group_ids:
            parent_id = self._last_group_id if self._last_group_id in group_ids else None
        if parent_id is None:
            parent_id = self._pick_group()
        if parent_id is None:
            return
        self.add_category_dialog(parent_id)

    def add_category_group_dialog(self, parent_id: int | None) -> None:
        name, ok = QInputDialog.getText(self, "新建分组", "分组名称：")
        if not ok or not name.strip():
            return
        self._post_category({"parent_id": parent_id, "name": name.strip(), "extensions": "", "is_group": True})

    def add_category_dialog(self, parent_id: int | None) -> None:
        if parent_id is None:
            parent_id = self._pick_group()
            if parent_id is None:
                return
        name, ok = QInputDialog.getText(self, "新建分类", "分类名称：")
        if not ok or not name.strip():
            return
        self._post_category(
            {
                "parent_id": parent_id,
                "name": name.strip(),
                "extensions": "",
                "is_group": False,
            }
        )

    def _post_category_raw(self, payload: dict) -> list[dict] | None:
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/categories",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "操作失败", str(exc))
            return None
        if not data.get("ok"):
            QMessageBox.warning(self, "操作失败", data.get("error", "无法保存分类"))
            return None
        return data.get("tree") or []

    def _post_category(self, payload: dict) -> None:
        if self._post_category_raw(payload) is None:
            return
        self._after_categories_changed()

    def delete_category_node(self, item: QTreeWidgetItem) -> None:
        node_id = item.data(0, Qt.UserRole + 5)
        if node_id is None:
            return
        answer = QMessageBox.question(
            self,
            "删除分类",
            f"确定删除「{item.text(0)}」及其所有子分类吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/categories/{node_id}", method="DELETE"
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "删除失败", str(exc))
            return
        if not data.get("ok"):
            QMessageBox.warning(self, "删除失败", data.get("error", "无法删除"))
            return
        self._after_categories_changed()

    def _after_categories_changed(self) -> None:
        self._rebuild_categories()
        self.run_js("window.anyfile && window.anyfile.reloadCategories()")

    def _on_view_context_menu(self, position) -> None:
        script = (
            "(() => { const el = document.elementFromPoint("
            f"{position.x()}, {position.y()});"
            " const card = el && el.closest('.card[data-id]');"
            " return card ? card.dataset.id : ''; })()"
        )
        self.view.page().runJavaScript(script, lambda file_id: self._show_file_menu(file_id, position))

    def _show_file_menu(self, file_id: str, position) -> None:
        if not file_id:
            return
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/file/{file_id}", timeout=5) as response:
                item = json.loads(response.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return

        selected_ids = [str(value) for value in getattr(self, "_selected_ids", [])]
        batch = len(selected_ids) > 1 and item["id"] in selected_ids
        if len(selected_ids) > 1 and item["id"] not in selected_ids:
            self.run_js(
                f"window.anyfile.selectOnly({json.dumps(item['id'])})"
            )
            batch = False
        file_ids = selected_ids if batch else [item["id"]]
        suffix = f"（{len(file_ids)} 个）" if batch else ""

        menu = QMenu(self)
        menu.addAction("用默认程序打开", lambda: self._open_item(item))
        menu.addAction("使用系统默认程序打开", lambda: self._open_item(item, True))
        menu.addSeparator()
        menu.addAction("复制路径", lambda: self._copy_path(item))
        menu.addAction("复制文件", lambda: self._copy_file(item))
        menu.addAction("在资源管理器中显示", lambda: self._reveal_item(item))
        menu.addAction("重命名（别名）", lambda: self._rename_alias(item))
        menu.addSeparator()

        submenu = menu.addMenu("添加到自定义分组" + suffix)
        options = self._category_options()
        if not options:
            empty = submenu.addAction("还没有自定义分类")
            empty.setEnabled(False)
        else:
            assigned = (
                set(getattr(self, "_selected_categories_all", set()))
                if batch
                else set(item.get("category_ids") or [])
            )
            for category_id, label in options:
                action = submenu.addAction(label)
                action.setCheckable(True)
                action.setChecked(category_id in assigned)
                action.triggered.connect(
                    lambda checked, cid=category_id: self._update_category_files(
                        file_ids, cid, checked
                    )
                )
        menu.addSeparator()
        tag_menu = menu.addMenu("标签" + suffix)
        tags = self._fetch_tags()
        if not tags:
            empty_tag = tag_menu.addAction("还没有标签")
            empty_tag.setEnabled(False)
        else:
            assigned_tags = (
                set(getattr(self, "_selected_tags_all", set()))
                if batch
                else set(item.get("tag_ids") or [])
            )
            for tag in tags:
                action = tag_menu.addAction(tag.get("name", ""))
                action.setCheckable(True)
                action.setChecked(tag["id"] in assigned_tags)
                action.triggered.connect(
                    lambda checked, tid=tag["id"]: self._update_file_tags(
                        file_ids, tid, checked
                    )
                )
        menu.addSeparator()
        menu.addAction("删除文件", lambda: self._delete_file(item))
        menu.exec(self.view.mapToGlobal(position))

    def _rename_alias(self, item: dict) -> None:
        before = item.get("name", "")
        alias, ok = QInputDialog.getText(
            self,
            "重命名（别名）",
            "别名（留空恢复原文件名）：",
            text=before,
        )
        if not ok:
            return
        alias = " ".join(alias.split()).strip()
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/file/{item['id']}/alias",
                data=json.dumps({"alias": alias}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            urllib.request.urlopen(request, timeout=8).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "重命名失败", str(exc))
            return
        self._last_selected = ""
        self.run_js("window.anyfile && window.anyfile.refresh()")
        self._notify("别名已更新")

    def _delete_file(self, item: dict) -> None:
        answer = QMessageBox.question(
            self,
            "删除文件",
            f"确定删除「{item.get('name', '')}」吗？\n文件会移到回收站，可从回收站恢复。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/file/{item['id']}", method="DELETE"
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8"))
                message = payload.get("error", "删除失败")
            except Exception:  # noqa: BLE001
                message = "删除失败"
            QMessageBox.warning(self, "删除失败", message)
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "删除失败", str(exc))
            return
        if not data.get("ok"):
            QMessageBox.warning(self, "删除失败", data.get("error", "删除失败"))
            return
        self._last_selected = ""
        self.detail.clear()
        self.run_js("window.anyfile && window.anyfile.refresh()")
        self._notify("文件已移到回收站")

    def _category_options(self) -> list[tuple[int, str]]:
        options: list[tuple[int, str]] = []

        def walk(nodes: list[dict], parents: list[str]) -> None:
            for node in nodes:
                path = [*parents, node.get("name", "")]
                if not node.get("is_group"):
                    options.append((node["id"], " / ".join(path)))
                walk(node.get("children") or [], path)

        walk(self._fetch_category_tree(), [])
        return options

    def _update_category_files(self, file_ids: list[str], category_id: int, checked: bool) -> None:
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/categories/{category_id}/files",
                data=json.dumps({"file_ids": file_ids, "assign": checked}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(request, timeout=10).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "操作失败", str(exc))
            return
        self.run_js("window.anyfile && window.anyfile.reloadCategories()")
        self._notify(f"已更新 {len(file_ids)} 个文件的分类")

    def _copy_path(self, item: dict) -> None:
        QApplication.clipboard().setText(item.get("path", ""))
        self._notify("已复制路径")

    def _copy_file(self, item: dict) -> None:
        if copy_file_to_clipboard(item.get("path", "")):
            self._notify("已复制文件，可在资源管理器粘贴")
        else:
            self._notify("复制文件失败")

    def _reveal_item(self, item: dict) -> None:
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/reveal/{item['id']}", method="POST", data=b""
            )
            urllib.request.urlopen(request, timeout=5).read()
            self._notify("已在资源管理器中显示")
        except Exception:  # noqa: BLE001
            self._notify("无法打开所在文件夹")

    def _build_detail(self) -> None:
        self.detail = DetailPanel(self)
        self.detail.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        scroll = DetailScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.detail)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.detail_scroll = scroll

        self.detail_dock = QDockWidget("详情", self)
        self.detail_dock.setObjectName("detailDock")
        self.detail_dock.setWidget(scroll)
        self.detail_dock.setTitleBarWidget(DockTitleBar(self.detail_dock, "详情", self.detail.menu_button))
        self.detail_dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.detail_dock.setFeatures(
            QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetClosable
        )
        self.addDockWidget(Qt.RightDockWidgetArea, self.detail_dock)
        self.resizeDocks([self.detail_dock], [310], Qt.Horizontal)
        self.resizeDocks([self.sidebar_dock], [215], Qt.Horizontal)

    # ---------------------------------------------------------------- 菜单

    def _build_menus(self) -> None:
        bar = self.menuBar()

        file_menu = bar.addMenu("文件")
        refresh = QAction("刷新文件列表", self)
        refresh.setShortcut("F5")
        refresh.triggered.connect(lambda: self.run_js("window.anyfile && window.anyfile.refresh()"))
        file_menu.addAction(refresh)

        settings = QAction("设置…", self)
        settings.setShortcut("Ctrl+,")
        settings.triggered.connect(self.open_settings)
        file_menu.addAction(settings)
        file_menu.addSeparator()

        quit_action = QAction("退出", self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        view_menu = bar.addMenu("视图")
        view_menu.addAction(self.sidebar_dock.toggleViewAction())
        view_menu.addAction(self.detail_dock.toggleViewAction())

        self.mute_action = QAction("静音", self)
        self.mute_action.setCheckable(True)
        self.mute_action.setShortcut("Ctrl+M")
        self.mute_action.triggered.connect(self._on_mute_action)
        view_menu.addAction(self.mute_action)
        view_menu.addSeparator()
        reset = QAction("重置面板布局", self)
        reset.triggered.connect(self.reset_layout)
        view_menu.addAction(reset)

        help_menu = bar.addMenu("帮助")
        about = QAction("关于 AnyFile", self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(about)

    def _build_statusbar(self) -> None:
        self.status_root = QLabel(str(self.root))
        self.status_info = QLabel("加载中…")
        bar = self.statusBar()
        # 底部状态栏会横跨整个窗口，把左右面板的分割线截断；统计信息已经由页面底部承载。
        self.status_root.hide()
        self.status_info.hide()
        bar.setSizeGripEnabled(False)
        bar.setFixedHeight(0)
        bar.hide()

    # ---------------------------------------------------------------- 状态同步

    def _poll_state(self) -> None:
        self.view.page().runJavaScript(JS_STATE, self._apply_state)

    def _apply_state(self, payload: str) -> None:
        if not payload:
            return
        try:
            state = json.loads(payload)
        except (TypeError, ValueError):
            return

        pending_space = self._pending_space_id
        if pending_space:
            state_space = str(state.get("spaceId") or "")
            if state_space == pending_space:
                self._pending_space_id = None
            elif time.monotonic() - self._pending_space_at < 6.0:
                # 空间切换后页面还会回传一次旧空间状态，整包忽略，避免闪回旧空间。
                return
            else:
                self._pending_space_id = None

        revision = state.get("revision")
        if isinstance(revision, (int, float)):
            self._content_revision = int(revision)

        category_revision = state.get("categoryRevision")
        if isinstance(category_revision, str) and category_revision:
            if self._category_revision is None:
                self._category_revision = category_revision
            elif category_revision != self._category_revision:
                self._category_revision = category_revision
                self._rebuild_categories()

        tag_revision = state.get("tagRevision")
        if isinstance(tag_revision, str) and tag_revision:
            if self._tag_revision is None:
                self._tag_revision = tag_revision
            elif tag_revision != self._tag_revision:
                self._tag_revision = tag_revision
                self._rebuild_tags()

        counts = state.get("counts") or {}
        for item in self.category_items:
            key = item.data(0, Qt.UserRole)
            item.setData(0, Qt.UserRole + 1, counts.get(key, 0))
        self.basic_group.setData(0, Qt.UserRole + 1, counts.get("all", 0))
        self._apply_category_visibility()
        for chip in self.tag_chips:
            count = counts.get(f"tag:{chip['id']}", 0)
            if chip.get("count") == count:
                continue
            chip["count"] = count
            chip["button"].setText(f"# {chip['name']}  {count}")
            chip["button"].setToolTip(f"#{chip['name']} · {count} 个文件")
            chip["button"].setProperty("empty", "true" if count == 0 else "false")
            chip["button"].style().unpolish(chip["button"])
            chip["button"].style().polish(chip["button"])
        self._update_tag_visibility()

        mode = state.get("mode") or "all"
        self._last_mode = mode
        pending_mode = getattr(self, "_pending_mode", None)
        pending = pending_mode is not None
        if pending:
            if mode == pending_mode:
                self._pending_mode = None
                pending = False
            elif time.time() - getattr(self, "_pending_at", 0.0) < 5.0:
                pass
            else:
                self._pending_mode = None
                pending = False
        if not pending and len(self.tree.selectedItems()) <= 1:
            current = self.tree.currentItem()
            current_key = current.data(0, Qt.UserRole) if current is not None else None
            apply_selection = True
            if current_key != mode:
                if mode == getattr(self, "_mode_candidate", None):
                    self._mode_candidate_count = getattr(self, "_mode_candidate_count", 0) + 1
                else:
                    self._mode_candidate = mode
                    self._mode_candidate_count = 1
                # 等连续两次状态一致再移动树选中，避免点击瞬间被上一轮旧状态拉回去
                apply_selection = self._mode_candidate_count >= 2
            else:
                self._mode_candidate = mode
                self._mode_candidate_count = 2
            if apply_selection:
                target = self.basic_group if mode == "all" else None
                if target is None:
                    for item in self.category_items:
                        if item.data(0, Qt.UserRole) == mode:
                            target = item
                            break
                self.tree.blockSignals(True)
                if target is not None:
                    if self._item_is_visible(target) and self.tree.currentItem() is not target:
                        self.tree.setCurrentItem(target)
                elif self.tree.currentItem() is not None:
                    self.tree.clearSelection()
                self.tree.blockSignals(False)

        active_tags = {int(tag_id) for tag_id in (state.get("tagFilters") or [])}
        self._active_tag_ids = set(active_tags)
        for chip in self.tag_chips:
            button = chip["button"]
            button.blockSignals(True)
            button.setChecked(chip["id"] in active_tags)
            button.blockSignals(False)

        total = state.get("total", 0)
        size_text = state.get("totalSizeText", "")
        self.status_info.setText(f"{total} 个文件 · {size_text}")
        roots = state.get("roots") or []
        visible_roots = [root for root in roots if not root.get("hidden")]
        self._root_count = len(visible_roots)
        if len(visible_roots) > 1:
            self.status_root.setText(f"{len(visible_roots)} 个资源目录")
        elif visible_roots:
            self.status_root.setText(visible_roots[0].get("path", ""))
        elif roots:
            self.status_root.setText("资源目录已全部隐藏")
        else:
            self.status_root.setText("未添加资源目录")

        play = state.get("playRequest")
        if play and play.get("nonce") and play.get("nonce") != self._last_play_nonce:
            self._last_play_nonce = play.get("nonce")
            self._open_player(play)

        settings_request = state.get("settingsRequest")
        if settings_request and settings_request.get("nonce"):
            nonce = settings_request.get("nonce")
            if nonce != self._last_settings_nonce:
                self._last_settings_nonce = nonce
                QTimer.singleShot(0, self.open_settings)

        space_name = state.get("spaceName")
        if (
            isinstance(space_name, str)
            and space_name
            and hasattr(self, "space_button")
            and getattr(self, "_space_name", "") != space_name
        ):
            self._set_space_name(space_name)

        muted = bool(state.get("muted"))
        if muted != self._muted or (hasattr(self, "mute_action") and self.mute_action.isChecked() != muted):
            self._muted = muted
            if hasattr(self, "mute_action"):
                self.mute_action.blockSignals(True)
                self.mute_action.setChecked(muted)
                self.mute_action.blockSignals(False)
            for player in self._players:
                player.set_muted(muted)

        remember_play = state.get("rememberPlayback")
        if isinstance(remember_play, bool) and remember_play != getattr(self, "_remember_playback", True):
            self._remember_playback = remember_play
            settings = self._settings()
            settings.setValue("player/remember", remember_play)
            if not remember_play:
                for key in settings.allKeys():
                    if key.startswith("player/pos/"):
                        settings.remove(key)

        self._selected_ids = [
            str(value) for value in (state.get("selectedIds") or [])
        ]
        self._selected_tags_all = {
            int(value) for value in (state.get("selectedTagIdsAll") or [])
        }
        self._selected_categories_all = {
            int(value) for value in (state.get("selectedCategoryIdsAll") or [])
        }

        selected = state.get("selected")
        selected_id = selected.get("id") if selected else ""
        selected_count = int(state.get("selectedCount") or 0)
        if selected_count > 1:
            marker = f"multi:{selected_count}"
            if marker != self._last_selected:
                self._last_selected = marker
                self.detail.show_selection(selected_count)
        elif selected_id != self._last_selected:
            self._last_selected = selected_id or ""
            if selected:
                self.detail.show_file(selected)
            else:
                self.detail.clear()
        elif selected:
            self.detail.sync_tags(selected.get("tags") or [])

    @staticmethod
    def _item_is_visible(item: QTreeWidgetItem) -> bool:
        parent = item.parent()
        while parent is not None:
            if not parent.isExpanded():
                return False
            parent = parent.parent()
        return True

    def _handle_category_move(self, node_ids, parent_id: int) -> None:
        if isinstance(node_ids, int):
            node_ids = [node_ids]
        errors = []
        moved = 0
        for node_id in node_ids:
            try:
                request = urllib.request.Request(
                    f"{self.base_url}/api/categories/{int(node_id)}/move",
                    data=json.dumps({"parent_id": parent_id}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PUT",
                )
                urllib.request.urlopen(request, timeout=10).read()
                moved += 1
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))
        if moved:
            self._rebuild_categories()
            self.run_js(
                "window.anyfile && (window.anyfile.reloadCategories(), window.anyfile.refresh())"
            )
        if errors:
            QMessageBox.warning(self, "部分分类移动失败", "\n".join(errors[:5]))
        elif moved:
            self._notify(f"已移动 {moved} 个分类")
        self._notify("已移动分类")

    def _handle_category_drop(self, file_ids: list[str], key: str, is_group: bool, node_id) -> None:
        if is_group:
            self._notify("请拖到具体分类，而不是分组")
            return
        if not key.startswith("custom:") or node_id is None:
            self._notify("基础分类按扩展名自动归类，请拖到自定义分类")
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/categories/{node_id}/files",
                data=json.dumps({"file_ids": file_ids, "assign": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(request, timeout=15).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "添加失败", str(exc))
            return
        self.run_js(
            "window.anyfile && (window.anyfile.reloadCategories(), window.anyfile.refresh())"
        )
        self._notify(f"已把 {len(file_ids)} 个文件添加到分类")

    def _activate_category(self, item: QTreeWidgetItem) -> None:
        key = item.data(0, Qt.UserRole)
        if not key or key == "group" or not (item.flags() & Qt.ItemIsSelectable):
            return
        if self._pending_mode == key and time.time() - getattr(self, "_pending_at", 0.0) < 0.5:
            return
        if item.data(0, Qt.UserRole + 4) == "group":
            item.setExpanded(True)
        self._pending_mode = key
        self._pending_at = time.time()
        self.run_js(f"window.anyfile && window.anyfile.setMode('{key}')")

    def _on_category_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        if QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            return
        if item.data(0, Qt.UserRole + 4) == "group":
            position = self.tree.viewport().mapFromGlobal(QCursor.pos())
            rect = self.tree.visualItemRect(item)
            indent = int(item.data(0, Qt.UserRole + 3) or 0)
            if position.x() <= rect.left() + 32 + indent:
                return
        self._activate_category(item)

    def _on_category_pressed(self, item: QTreeWidgetItem, _column: int) -> None:
        group = item.data(0, Qt.UserRole + 4) == "group"
        if group:
            self._last_group_id = item.data(0, Qt.UserRole + 5)
        has_children = bool(item.data(0, Qt.UserRole + 2))
        multi_select = bool(
            QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier)
        )
        if multi_select:
            return
        arrow_clicked = False
        if group and has_children:
            position = self.tree.viewport().mapFromGlobal(QCursor.pos())
            rect = self.tree.visualItemRect(item)
            indent = int(item.data(0, Qt.UserRole + 3) or 0)
            arrow_clicked = position.x() <= rect.left() + 32 + indent
        # 在按下时就锁定目标分类，避免松手前轮询把选中状态拉回上一个分类
        if not arrow_clicked:
            self._activate_category(item)
        if has_children and (not group or arrow_clicked):
            item.setExpanded(not item.isExpanded())

    def _on_load_finished(self, ok: bool) -> None:
        if ok:
            self.run_js(
                "window.__anyfileDesktop = true; "
                f"window.anyfile && window.anyfile.setTheme({json.dumps(self.theme)})"
            )

    def _open_player(self, request: dict) -> None:
        print(f"[native-player] {request.get('name')} ({request.get('kind')})", flush=True)
        if not MULTIMEDIA_AVAILABLE:
            self._post_open_id(request.get("id", ""))
            return

        file_id = str(request.get("id") or "")

        def adjacent(delta: int) -> None:
            self.run_js(
                f"window.anyfile && window.anyfile.openAdjacent({json.dumps(file_id)}, {int(delta)})"
            )

        def select_current(file_id: str) -> None:
            self.run_js(
                f"window.anyfile && window.anyfile.selectOnly({json.dumps(file_id)})"
            )

        player = PlayerWindow(
            self.base_url,
            request,
            self,
            muted=self._muted,
            adjacent_callback=adjacent,
            select_callback=select_current,
        )
        self._players.append(player)

        def cleanup() -> None:
            try:
                self._players.remove(player)
            except ValueError:
                pass

        player.destroyed.connect(cleanup)
        player.show()
        player.raise_()
        player.activateWindow()
        nonce = request.get("nonce")
        if nonce:
            self.run_js(
                f"window.anyfile && window.anyfile.consumePlayRequest({json.dumps(nonce)})"
            )

    def _on_mute_action(self, checked: bool) -> None:
        self.run_js(f"window.anyfile && window.anyfile.setMuted({'true' if checked else 'false'})")

    def _post_open_id(self, file_id: str) -> None:
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/open/{file_id}", method="POST", data=b""
            )
            urllib.request.urlopen(request, timeout=4).read()
        except Exception:  # noqa: BLE001
            pass

    def run_js(self, script: str) -> None:
        self.view.page().runJavaScript(script)

    def _notify(self, message: str) -> None:
        """桌面操作提示送到网页 Toast；状态栏已隐藏，不再作为反馈入口。"""
        try:
            self.run_js(
                "window.anyfile && window.anyfile.toast("
                + json.dumps(str(message), ensure_ascii=False)
                + ")"
            )
        except Exception:  # noqa: BLE001
            pass

    def apply_theme(self, theme: str) -> None:
        self.theme = "light" if theme == "light" else "dark"
        app = QApplication.instance()
        if app is not None:
            apply_theme_to_app(app, self.theme)
        for player in list(self._players):
            player.apply_theme(self.theme)
        self.view.page().setBackgroundColor(
            QColor("#f4f4f7" if self.theme == "light" else "#1f1f1f")
        )
        self.tree.viewport().update()
        self.tag_panel.update()
        self.show_empty_tags.update()
        self.detail.update()
        self.update()
        self.run_js(
            f"window.anyfile && window.anyfile.setTheme({json.dumps(self.theme)})"
        )

    # ---------------------------------------------------------------- 操作

    def open_current(self) -> None:
        self._post_current("open")

    def open_current_system(self) -> None:
        current = self.detail._current
        if current:
            self._open_item(current, force_system=True)

    def _open_item(self, item: dict, force_system: bool = False) -> None:
        suffix = "?system=1" if force_system else ""
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/open/{item['id']}{suffix}",
                method="POST",
                data=b"",
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
            label = "系统默认程序" if force_system else "默认程序"
            message = f"已用{label}打开" if data.get("ok") else "打开失败"
        except Exception:  # noqa: BLE001
            message = "打开失败，服务可能已停止"
        self._notify(message)

    def reveal_current(self) -> None:
        self._post_current("reveal")

    def copy_current_path(self) -> None:
        if self.detail._current:
            QApplication.clipboard().setText(self.detail._current.get("path", ""))
            self._notify("已复制路径")

    def _post_current(self, action: str) -> None:
        current = self.detail._current
        if not current:
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/{action}/{current['id']}", method="POST", data=b""
            )
            with urllib.request.urlopen(request, timeout=4) as response:
                data = json.loads(response.read().decode("utf-8"))
            message = "操作完成" if data.get("ok") else "操作失败"
        except Exception:  # noqa: BLE001 - 桌面端只需提示
            message = "操作失败，服务可能已停止"
        self._notify(message)

    def window_open_folder(self) -> None:
        try:
            request = urllib.request.Request(f"{self.base_url}/api/open-folder", method="POST", data=b"")
            urllib.request.urlopen(request, timeout=4).read()
            self._notify("已打开资源文件夹")
        except Exception:  # noqa: BLE001
            self._notify("无法打开资源文件夹")

    def add_root_dialog(self) -> None:
        start = str(self.root) if self.root.exists() else str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "选择资源目录", start)
        if not folder:
            return
        try:
            payload = json.dumps({"path": folder}).encode("utf-8")
            request = urllib.request.Request(
                f"{self.base_url}/api/roots",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "添加失败", str(exc))
            return

        if data.get("ok"):
            self._last_selected = ""
            self.detail.clear()
            self.run_js("window.anyfile && window.anyfile.refresh()")
            self._notify("已添加资源目录")
        else:
            QMessageBox.warning(self, "添加失败", data.get("error", "无法添加该目录"))

    def open_settings(self) -> None:
        if self._settings_open:
            return
        self._settings_open = True
        try:
            dialog = SettingsDialog(self)
            dialog.exec()
        finally:
            self._settings_open = False

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于 AnyFile",
            f"<b>AnyFile {APP_VERSION}</b><br><br>"
            "本地文件工作台：可添加多个资源目录，递归扫描并按类型平铺、预览、打开。<br>"
            "后端 Flask + SQLite，界面 Vue 3；桌面端 PySide6 WebEngine + QDock，视频用 QtMultimedia 播放。<br><br>"
            f"资源目录：{self._root_count} 个<br>数据目录：{self.data_root}<br>服务地址：{self.base_url}",
        )

    # ---------------------------------------------------------------- 布局与生命周期

    def _settings(self) -> QSettings:
        return QSettings(str(self.data_root / "settings.ini"), QSettings.IniFormat)

    def _save_sidebar_splitter(self, *_args) -> None:
        if not hasattr(self, "sidebar_splitter"):
            return
        try:
            self._settings().setValue(
                "ui/sidebarSplitter", self.sidebar_splitter.saveState()
            )
        except Exception:  # noqa: BLE001
            pass

    def _save_dock_widths(self) -> None:
        try:
            widths = [
                self.sidebar_dock.width(),
                self.detail_dock.width(),
            ]
            self._settings().setValue("ui/dockWidths", json.dumps(widths))
        except Exception:  # noqa: BLE001
            pass

    def _restore_layout(self) -> None:
        settings = self._settings()
        geometry = settings.value("window/geometry")
        if geometry:
            self.restoreGeometry(geometry)
        state = settings.value("window/state")
        if state:
            self.restoreState(state)
        splitter_state = settings.value("ui/sidebarSplitter")
        if splitter_state and hasattr(self, "sidebar_splitter"):
            try:
                self.sidebar_splitter.restoreState(splitter_state)
            except Exception:  # noqa: BLE001
                pass
        widths = settings.value("ui/dockWidths")
        if widths:
            try:
                values = json.loads(str(widths))
                if (
                    isinstance(values, list)
                    and len(values) == 2
                    and all(int(value) > 0 for value in values)
                ):
                    self.resizeDocks(
                        [self.sidebar_dock, self.detail_dock],
                        [int(values[0]), int(values[1])],
                        Qt.Horizontal,
                    )
            except Exception:  # noqa: BLE001
                pass

    def reset_layout(self) -> None:
        self.sidebar_dock.setVisible(True)
        self.detail_dock.setVisible(True)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.sidebar_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self.detail_dock)
        self.resizeDocks([self.sidebar_dock, self.detail_dock], [215, 310], Qt.Horizontal)
        if hasattr(self, "sidebar_splitter"):
            self.sidebar_splitter.setSizes([430, 170])
        self._save_sidebar_splitter()
        self._save_dock_widths()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        settings = self._settings()
        settings.setValue("window/geometry", self.saveGeometry())
        settings.setValue("window/state", self.saveState())
        self._save_sidebar_splitter()
        self._save_dock_widths()
        self._timer.stop()
        self.window().hide()
        QApplication.processEvents()
        if getattr(self, "server", None) is not None:
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        event.accept()


def show_startup_error(message: str) -> None:
    """启动失败时用系统消息框提示，避免 pythonw/控制台一闪而过。"""
    try:
        ctypes.windll.user32.MessageBoxW(None, message, "AnyFile - 启动失败", 0x10)
    except Exception:  # noqa: BLE001
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AnyFile 桌面版")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--port", type=int, default=8848)
    parser.add_argument("--screenshot", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "--screenshot-mode",
        default="grid",
        choices=["grid", "video", "image", "audio", "file", "selected", "settings", "muted", "detailmenu", "sortmenu", "pagemenu", "selectall"],
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args(argv)

    explicit_root = Path(args.root).expanduser().resolve() if args.root else None
    try:
        app = create_app(root=explicit_root)
    except OSError as exc:
        print(f"[AnyFile] 启动失败：{exc}", file=sys.stderr)
        show_startup_error(str(exc))
        return 1
    library = app.extensions["library"]

    port = find_port(args.port)
    server = make_server("127.0.0.1", port, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    print(f"[mcp] {base_url}/mcp", flush=True)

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
    apply_theme_to_app(qt_app, configured_theme())

    window = AnyFileWindow(base_url, library.root)
    window.server = server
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
        # 截图时置顶，避免被其他窗口遮挡导致抓屏失真
        window.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    window.show()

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

        traceback.print_exc()
        show_startup_error(f"AnyFile 启动失败：\n{exc}")
        raise SystemExit(1) from exc

