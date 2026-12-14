"""AnyFile 桌面主题：颜色、QSS、调色板和主题应用。"""

from __future__ import annotations

import re

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from .config import ASSET_DIR

_UI_THEME = "dark"


def get_ui_theme() -> str:
    return _UI_THEME


def set_ui_theme(theme: str) -> None:
    global _UI_THEME
    _UI_THEME = "light" if theme == "light" else "dark"


def is_dark() -> bool:
    return _UI_THEME == "dark"


DELEGATE_COLORS = {
    "dark": {
        "pill": "#3a3150",
        "folder": "#8f8f96",
        "folder_empty": "#8f8f96",
        "text_sel": "#e9e1fa",
        "text": "#b9b9c0",
        "text_empty": "#9a9aa2",
        "group_text": "#a2a2a8",
        "group_empty": "#9a9aa2",
        "count": "#8f8f96",
        "count_empty": "#9a9aa2",
        "group_count": "#9a9aa2",
        "accent": "#b8a9dd",
        "line": "#3a3a3a",
    },
    "light": {
        "pill": "#e6e0f4",
        "folder": "#73737c",
        "folder_empty": "#73737c",
        "text_sel": "#3f3260",
        "text": "#3c3c44",
        "text_empty": "#696973",
        "group_text": "#4d4d56",
        "group_empty": "#696973",
        "count": "#6b6b74",
        "count_empty": "#696973",
        "group_count": "#696973",
        "accent": "#6a559e",
        "line": "#d9d9e2",
    },
}

def theme_color(key: str) -> str:
    return DELEGATE_COLORS.get(_UI_THEME, DELEGATE_COLORS["dark"]).get(
        key, DELEGATE_COLORS["dark"].get(key, "#8f8f96")
    )

QSS = """
QMainWindow, QDialog { background: #1f1f1f; }
QWidget { color: #f2f2f3; font-family: "Segoe UI", "Microsoft YaHei", sans-serif; font-size: 12px; }
QToolButton { font-size: 12px; }

QMenuBar { background: #1f1f1f; border-bottom: 1px solid #333333; padding: 2px 6px; }
QMenuBar::item { padding: 5px 10px; border-radius: 4px; background: transparent; }
QMenuBar::item:selected { background: rgba(184,169,221,0.14); color: #b8a9dd; }
QWidget#menuStrip { background: #1f1f1f; border-bottom: 1px solid #333333; }
QToolButton#menuButton { background: transparent; border: none; color: #f2f2f3; font-size: 12px; padding: 0 9px; border-radius: 4px; }
QToolButton#menuButton:hover, QToolButton#menuButton[menuOpen="true"] { background: rgba(184,169,221,0.14); color: #b8a9dd; }
QMenu { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 6px; font-size: 12px; }
QMenu::item { min-height: 28px; padding: 0 24px 0 12px; border-radius: 4px; }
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
QToolButton#tagAdd { border: none; background: transparent; color: #8f8f96; font-size: 21px; padding: 0 4px; min-width: 24px; min-height: 24px; border-radius: 4px; }
QToolButton#tagAdd:hover { background: rgba(255,255,255,0.07); color: #ffffff; }
QWidget#tagContainer { background: transparent; }
QLabel#detailThumb { background: #1f1f1f; border: 1px solid #333333; border-radius: 4px; color: #8f8f96; }
QToolButton#detailTag { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 3px 7px; color: #b9b9c0; font-size: 11px; }
QToolButton#detailTag:hover { border-color: rgba(255,120,140,0.45); color: #ffc9d2; }
QLabel#detailTagEmpty { color: #a2a2a8; font-size: 11px; }
QToolButton#detailTagAdd { background: transparent; border: 1px dashed #3a3a3a; border-radius: 4px; padding: 1px 7px; color: #a2a2a8; font-size: 12px; }
QToolButton#detailTagAdd:hover { border-color: rgba(184,169,221,0.5); color: #b8a9dd; }
QFrame#rootCard { background: #232323; border: 1px solid #343434; border-radius: 4px; }
QLabel#rootPath { color: #d8d8de; font-size: 12px; }
QToolButton#rootArrow { border: none; color: #b8a9dd; font-size: 14px; }
QPushButton#filterQuick { padding: 2px 8px; font-size: 11px; }
QPushButton#filterQuick:checked { background: #3a3150; border-color: #b8a9dd; color: #ffffff; }
QPlainTextEdit#detailNote { background: #232323; border: 1px solid #3a3a3a; border-radius: 4px; color: #d2d2d6; padding: 6px; selection-background-color: #3a3150; selection-color: #ffffff; font-size: 11px; }
QPlainTextEdit#detailNote:focus { border-color: rgba(184,169,221,0.5); }
QLabel#detailNoteStatus { color: #a2a2a8; font-size: 11px; }
QLabel#tagEditHint { color: #9a9aa2; font-size: 11px; }
QListWidget#tagEditList::item { padding: 6px 8px; }
QToolButton#tagChip { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; color: #b9b9c0; padding: 4px 9px; font-size: 11px; }
QToolButton#tagChip:hover { border-color: rgba(184,169,221,0.45); color: #ffffff; }
QToolButton#tagChip:checked { background: rgba(184,169,221,0.14); border-color: rgba(184,169,221,0.4); color: #b8a9dd; }
QToolButton#tagChip[empty="true"] { color: #9a9aa2; border-color: #2e2e2e; }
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
QToolButton#dockTitleButton { border: none; background: transparent; color: #8f8f96; font-size: 15px; font-weight: 500; padding: 0 2px; min-width: 22px; min-height: 22px; border-radius: 4px; }
QToolButton#dockTitleButton:hover { background: rgba(255,255,255,0.07); color: #ffffff; }
QToolButton#detailMenu, QToolButton#dockMenu, QToolButton#dockMore { background: transparent; border: none; border-radius: 4px; color: #b9b9c0; font-size: 14px; font-weight: 600; letter-spacing: 0.5px; padding: 0 3px; min-width: 22px; min-height: 22px; }
QToolButton#detailMenu:hover, QToolButton#dockMenu:hover, QToolButton#dockMore:hover { background: rgba(255,255,255,0.07); color: #ffffff; }
QToolButton#detailMenu::menu-indicator, QToolButton#dockMenu::menu-indicator, QToolButton#dockMore::menu-indicator { image: none; width: 0; height: 0; }
QToolButton::menu-indicator { image: none; width: 0; height: 0; }
QListWidget { background: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 4px; outline: none; padding: 4px; }
QListWidget::item { min-height: 28px; padding: 0 10px; border-radius: 4px; font-size: 12px; }
QListWidget::item:selected { background: #3a3150; color: #e9e1fa; }
QListWidget#settingsNav { background: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 4px; padding: 6px; }
QStackedWidget { background: #1f1f1f; }
QLineEdit { min-height: 26px; background: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 4px; padding: 0 8px; color: #f2f2f3; font-size: 12px; }
QLineEdit:focus { border-color: rgba(184,169,221,0.45); }
QCheckBox { color: #c9c9cf; font-size: 12px; spacing: 6px; min-height: 24px; }
QProgressBar { background: #2a2a2a; border: 1px solid #3a3a3a; border-radius: 4px; min-height: 10px; max-height: 10px; text-align: center; }
QProgressBar::chunk { background: #b8a9dd; border-radius: 3px; }
QLabel#contentSearchTitle { color: #f2f2f3; font-size: 15px; font-weight: 650; }
QComboBox { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 0 28px 0 9px; color: #e6e6ea; min-width: 90px; min-height: 26px; font-size: 12px; }
QComboBox:hover { border-color: #4a4a4a; }
QComboBox:focus { border-color: rgba(184,169,221,0.55); }
QComboBox:disabled { color: #6f6f75; border-color: #333333; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 24px; border: none; border-left: 1px solid #3a3a3a; background: transparent; }
QComboBox::down-arrow { image: url("__CHEVRON__"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 4px; outline: 0; selection-background-color: #3a3150; selection-color: #ffffff; color: #d2d2d6; }
QComboBox QAbstractItemView::item { min-height: 28px; padding: 0 8px; border-radius: 3px; font-size: 12px; }
QSplitter::handle { background: #1f1f1f; height: 3px; }
QSplitter::handle:hover { background: #3a3a3a; }
QSplitter#sidebarSplitter::handle:vertical { background: #1f1f1f; border-top: 1px solid #333333; }
QSplitter#sidebarSplitter::handle:vertical:hover { background: #242424; border-top-color: #4a415f; }
QLabel#sectionTitle { color: #8f8f96; font-size: 11px; letter-spacing: 1px; }

QPushButton { min-height: 26px; background: #262626; border: 1px solid #3a3a3a; border-radius: 4px; padding: 0 12px; color: #d2d2d6; font-size: 12px; }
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
QLabel#playerVolumeOverlay { color: #f2f2f3; font-size: 20px; font-weight: 600; background: rgba(15, 12, 20, 0.78); border: 1px solid rgba(184, 169, 221, 0.45); border-radius: 12px; }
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
QSlider#playerVolume::sub-page:vertical { background: #3a3a3a; border-radius: 2px; }
QSlider#playerVolume::add-page:vertical { background: #b8a9dd; border-radius: 2px; }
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
    "#a2a2a8": "#6b6b74",
    "#8f8f96": "#6b6b74",
    "#8a8a90": "#8b8b94",
    "#7f7f85": "#8b8b94",
    "#6f6f75": "#8b8b94",
    "#66666c": "#9a9aa3",
    "#5f5f66": "#a3a3ac",
    "#5a5a5e": "#8b8b94",
    "#4a415f": "#c4b6df",
    "#3f3f3f": "#dcdce4",
    "#3a3150": "#e6e0f4",
    "#343434": "#d9d9e2",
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
    "#b8a9dd": "#6a559e",
    "#9783c6": "#6a559e",
    "#a895d2": "#5f4a8c",
    "#8f7fb5": "#6a559e",
    "#ffd3a3": "#9a5b16",
    "#ffc9d2": "#b42335",
    "#d8d8de": "#4d4d56",
    "#9a9aa2": "#6b6b74",
    "#140d20": "#ffffff",
    "#241d31": "#e6e0f4",
    "#505050": "#c4c4d0",
}

def themed_qss(base: str, theme: str) -> str:
    icon_path = (ASSET_DIR / "static" / "icons" / "chevron-down.svg").as_posix()
    text = base.replace("__CHEVRON__", icon_path)
    if theme != "light":
        return text
    color_pattern = re.compile(
        "|".join(
            f"{re.escape(key)}(?![0-9a-fA-F])"
            for key in sorted(QSS_LIGHT_MAP, key=len, reverse=True)
        ),
        re.IGNORECASE,
    )
    text = color_pattern.sub(
        lambda match: QSS_LIGHT_MAP.get(match.group(0).lower(), match.group(0)),
        text,
    )
    text = re.sub(r"rgba\(255,\s*255,\s*255,\s*([0-9.]+)\)", r"rgba(0,0,0,\1)", text)
    text = text.replace("rgba(184,169,221,", "rgba(138,118,189,")
    text = text.replace("rgba(184, 169, 221,", "rgba(138, 118, 189,")
    # 视频字幕始终使用白字黑底
    text += "\nQLabel#playerSubtitle { color: #ffffff; }\n"
    text += """
QToolButton#tagChip { background: #ffffff; border-color: #d9d9e2; color: #4d4d56; }
QToolButton#tagChip:hover { border-color: #8a76bd; color: #26262c; }
QToolButton#tagChip:checked { background: #eee8f8; border-color: #8a76bd; color: #6f5a9e; }
QToolButton#tagChip[empty="true"] { color: #696973; border-color: #d9d9e2; }
QToolButton#tagGroupHeader { color: #77707f; }
QToolButton#tagGroupHeader:hover { color: #26262c; background: rgba(109,90,156,0.08); }
QToolButton#tagGroupHeader[dragActive="true"] { color: #6d5a9c; background: rgba(109,90,156,0.12); border: 1px dashed #8a76bd; }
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
        palette.setColor(QPalette.Highlight, QColor("#6a559e"))
        palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        palette.setColor(QPalette.Link, QColor("#6a559e"))
        palette.setColor(QPalette.LinkVisited, QColor("#6a559e"))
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
        palette.setColor(QPalette.Link, QColor("#b8a9dd"))
        palette.setColor(QPalette.LinkVisited, QColor("#b8a9dd"))
        palette.setColor(QPalette.ToolTipBase, QColor("#2a2a2a"))
        palette.setColor(QPalette.ToolTipText, QColor("#f2f2f3"))
        palette.setColor(QPalette.PlaceholderText, QColor("#8a8a90"))
    return palette

def apply_theme_to_app(app: QApplication, theme: str) -> None:
    set_ui_theme(theme)
    app.setPalette(theme_palette(get_ui_theme()))
    app.setStyleSheet(themed_qss(QSS, get_ui_theme()))
