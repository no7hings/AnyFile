"""AnyFile 桌面主窗口：菜单栏、侧栏、详情、页面状态同步。"""

from __future__ import annotations

import json
import logging
import platform
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QMimeData,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSettings,
    QSize,
    QSizeF,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QDesktopServices,
    QDrag,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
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
    QHeaderView,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QSplitterHandle,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QSystemTrayIcon,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QGraphicsVideoItem, QVideoWidget

    MULTIMEDIA_AVAILABLE = True
except ImportError:  # pragma: no cover
    MULTIMEDIA_AVAILABLE = False

from anyfile import __version__
from anyfile.config import data_dir
from anyfile.desktop_player import (
    CirclePlayButton,
    LoadingPulse,
    PlayerLoadingOverlay,
    PlayerWindow,
    SeekSlider,
    VolumePopup,
)
from anyfile.desktop_settings import RootCard, RootFilterDialog, SettingsDialog
from anyfile.desktop_sidebar import (
    CategoryTree,
    TagChip,
    TagGroupHeader,
    TagGroupSection,
)
from anyfile.desktop_theme import apply_theme_to_app, get_ui_theme
from anyfile.desktop_utils import build_icon, copy_file_to_clipboard
from anyfile.library import Library
from anyfile.desktop_widgets import (
    CapsuleSwitch,
    CategoryDelegate,
    DetailPanel,
    DetailScrollArea,
    DockTitleBar,
    FlowLayout,
    SwitchMenuAction,
    TagEditDialog,
)

APP_NAME = "AnyFile"
APP_VERSION = "1.0"
logger = logging.getLogger(__name__)

JS_STATE = "window.anyfileState ? JSON.stringify(window.anyfileState) : ''"


class LoggingWebPage(QWebEnginePage):
    """把网页里的 JS 错误写入应用日志，方便定位白屏。"""

    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
        try:
            logger.warning("Web JS %s:%s %s", source, line, message)
        except Exception:  # noqa: BLE001
            pass
        super().javaScriptConsoleMessage(level, message, line, source)

KIND_TABS = [
    ("all", "全部"),
    ("video", "视频"),
    ("image", "图片"),
    ("audio", "音频"),
    ("document", "文档"),
    ("other", "其他"),
]


class MenuStrip(QWidget):
    """应用内菜单栏，避免 Windows 原生菜单栏不跟随浅色主题。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("menuStrip")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(32)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 8, 0)
        layout.setSpacing(1)
        layout.addStretch(1)
        self._layout = layout
        self._menus: list[QMenu] = []
        self._buttons: list[QToolButton] = []
        self._active_button: QToolButton | None = None
        self._switching = False
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def addMenu(self, title: str) -> QMenu:  # noqa: N802
        button = QToolButton(self)
        button.setObjectName("menuButton")
        button.setText(title)
        button.setCursor(Qt.PointingHandCursor)
        button.setPopupMode(QToolButton.InstantPopup)
        button.setFixedHeight(28)
        menu = QMenu(button)
        button.setMenu(menu)
        menu.aboutToShow.connect(lambda b=button: self._menu_shown(b))
        menu.aboutToHide.connect(lambda b=button: self._menu_hidden(b))
        self._layout.insertWidget(self._layout.count() - 1, button)
        self._buttons.append(button)
        self._menus.append(menu)
        return menu

    def _menu_shown(self, button: QToolButton) -> None:
        self._active_button = button
        self._set_open(button, True)

    def _menu_hidden(self, button: QToolButton) -> None:
        if self._active_button is button:
            self._active_button = None
        self._set_open(button, False)

    def _switch_to(self, button: QToolButton) -> None:
        if self._switching or button is self._active_button:
            return
        current = self._active_button
        if current is None:
            return
        self._switching = True
        current.menu().close()
        QTimer.singleShot(0, lambda: self._show_switched(button))

    def _show_switched(self, button: QToolButton) -> None:
        self._switching = False
        if self._active_button is None:
            button.showMenu()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.MouseMove and self._active_button is not None:
            global_position = (
                event.globalPosition().toPoint()
                if hasattr(event, "globalPosition")
                else QCursor.pos()
            )
            point = self.mapFromGlobal(global_position)
            if self.rect().contains(point):
                child = self.childAt(point)
                while child is not None and not isinstance(child, QToolButton):
                    child = child.parentWidget()
                if child in self._buttons and child is not self._active_button:
                    self._switch_to(child)
        return super().eventFilter(watched, event)

    @staticmethod
    def menu_style(theme: str) -> str:
        dark = theme == "dark"
        background = "#262626" if dark else "#ffffff"
        text = "#d2d2d6" if dark else "#4d4d56"
        border = "#3a3a3a" if dark else "#d9d9e2"
        selected = "rgba(184,169,221,0.14)" if dark else "#e6e0f4"
        selected_text = "#ffffff" if dark else "#26262c"
        return (
            f"QMenu {{ background-color: {background} !important; color: {text} !important;"
            f" border: 1px solid {border}; padding: 5px; }}"
            "QMenu::item { padding: 6px 22px 6px 12px; border-radius: 3px;"
            f" background: transparent; color: {text}; }}"
            f"QMenu::item:selected {{ background: {selected}; color: {selected_text}; }}"
            f"QMenu::item:disabled {{ color: {text}; }}"
            f"QMenu::separator {{ height: 1px; background: {border}; margin: 5px 8px; }}"
        )

    def apply_theme(self, theme: str) -> None:
        style = self.menu_style(theme)
        for menu in self._menus:
            menu.setStyleSheet(style)

    @staticmethod
    def _set_open(button: QToolButton, opened: bool) -> None:
        button.setProperty("menuOpen", opened)
        button.style().unpolish(button)
        button.style().polish(button)

    def set_corner_widget(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)


class AnyFileWindow(QMainWindow):
    def __init__(self, base_url: str, root: Path):
        super().__init__()
        self.base_url = base_url.rstrip("/")
        self.root = root
        self.theme = get_ui_theme()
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
        self._content_search_window = None
        self._force_quit = False
        self._tray = None
        self._tray_menu = None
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
        self.menu_strip = MenuStrip(self)
        self.setMenuWidget(self.menu_strip)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._on_view_context_menu)

        profile = QWebEngineProfile("AnyFile", self)
        profile.setPersistentStoragePath(str(self.data_root / "webview"))
        profile.setCachePath(str(self.data_root / "webview-cache"))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.AllowPersistentCookies)
        page = LoggingWebPage(profile, self.view)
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
        self._setup_tray()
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
        layout.setContentsMargins(0, 10, 0, 10)
        layout.setSpacing(0)

        self.tree = CategoryTree()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        self.tree.setRootIsDecorated(False)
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

        self.tree_container = QWidget()
        tree_layout = QVBoxLayout(self.tree_container)
        tree_layout.setContentsMargins(18, 0, 2, 0)
        tree_layout.setSpacing(0)
        self.category_controls = QWidget()
        category_controls = QHBoxLayout(self.category_controls)
        category_controls.setContentsMargins(0, 0, 0, 0)
        category_controls.setSpacing(4)
        self.show_empty_categories = CapsuleSwitch()
        self.show_empty_categories.setAccessibleName("显示空分类")
        self.show_empty_categories.setToolTip("开启时显示没有文件的分类；关闭后隐藏空分类和空分组")
        self.show_empty_categories.setChecked(
            self._settings().value("ui/showEmptyCategories", True, type=bool)
        )
        self.show_empty_categories.toggled.connect(self._toggle_show_empty_categories)
        tree_layout.addWidget(self.tree)
        layout.addWidget(self.tree_container, 1)

        self.tag_panel = QWidget()
        tag_layout = QVBoxLayout(self.tag_panel)
        tag_layout.setContentsMargins(18, 10, 0, 10)
        tag_layout.setSpacing(2)
        self.tag_controls = QWidget()
        tag_controls = QHBoxLayout(self.tag_controls)
        tag_controls.setContentsMargins(0, 0, 0, 0)
        tag_controls.setSpacing(4)
        self.show_empty_tags = CapsuleSwitch()
        self.show_empty_tags.setAccessibleName("显示空标签")
        self.show_empty_tags.setToolTip("开启时显示当前分类下数量为 0 的标签")
        self.show_empty_tags.setChecked(
            self._settings().value("ui/showEmptyTags", True, type=bool)
        )
        self.show_empty_tags.toggled.connect(self._toggle_show_empty_tags)
        self.tag_add_button = QToolButton(self.tag_panel)
        self.tag_add_button.setObjectName("dockMore")
        self.tag_add_button.setText("•••")
        self.tag_add_button.setToolTip("标签选项")
        self.tag_add_button.setCursor(Qt.PointingHandCursor)
        self.tag_add_button.clicked.connect(self._show_tag_add_menu)
        tag_controls.addWidget(self.tag_add_button)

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

        self.sidebar_menu_button = QToolButton(self)
        self.sidebar_menu_button.setObjectName("dockMore")
        self.sidebar_menu_button.setText("•••")
        self.sidebar_menu_button.setToolTip("分类选项")
        self.sidebar_menu_button.setCursor(Qt.PointingHandCursor)
        self.sidebar_menu_button.setPopupMode(QToolButton.InstantPopup)
        self.sidebar_menu = QMenu(self.sidebar_menu_button)
        self.sidebar_menu.addAction("新建分组", lambda: self.add_category_group_dialog(None))
        self.sidebar_menu.addAction("新建分类", self.add_category_for_selection)
        self.sidebar_menu.addSeparator()
        self.sidebar_menu.addAction("打开资源文件夹", self.window_open_folder)
        self.sidebar_menu.addSeparator()
        self.category_empty_action = SwitchMenuAction(
            self.sidebar_menu,
            "显示空分类",
            self.show_empty_categories.isChecked(),
            self.show_empty_categories.setChecked,
        )
        self.sidebar_menu.addAction(self.category_empty_action)
        self.ignore_classified_action = SwitchMenuAction(
            self.sidebar_menu,
            "忽略已分类",
            False,
            self._set_ignore_classified,
        )
        self.sidebar_menu.addAction(self.ignore_classified_action)
        self.sidebar_menu.addSeparator()
        self.sidebar_menu.addAction(
            "分类与标签使用引导…", self.show_category_guide
        )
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

        self.tag_dock = QDockWidget("标签", self)
        self.tag_dock.setObjectName("tagDock")
        self.tag_dock.setWidget(self.tag_panel)
        self.tag_dock.setTitleBarWidget(
            DockTitleBar(
                self.tag_dock,
                "标签",
                extra_widget=self.tag_controls,
            )
        )
        self.tag_dock.setMinimumWidth(190)
        self.tag_dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.tag_dock.setFeatures(
            QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetClosable
        )
        self.addDockWidget(Qt.LeftDockWidgetArea, self.tag_dock)
        self.splitDockWidget(self.sidebar_dock, self.tag_dock, Qt.Vertical)
        self.resizeDocks([self.sidebar_dock, self.tag_dock], [430, 170], Qt.Vertical)

    def _attach_space_switcher(self) -> None:
        self.menu_strip.set_corner_widget(self.space_button)

    def _set_space_name(self, name: str) -> None:
        name = str(name or "默认空间")
        self._space_name = name
        self.space_button.setMinimumWidth(0)
        self.space_button.setMaximumWidth(16777215)
        self.space_button.setText(f"{name}  ▾")
        self.space_button.setToolTip(f"当前空间：{name}；点击切换")
        self.space_button.setFixedWidth(max(96, self.space_button.sizeHint().width() + 4))
        self.space_button.updateGeometry()
        self.menu_strip.updateGeometry()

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
            name = str(space.get("name") or "")
            is_active = space.get("id") == active
            label = f"{name}  ·  当前空间" if is_active else name
            action = self.space_menu.addAction(label)
            if is_active:
                font = action.font()
                font.setBold(True)
                action.setFont(font)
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

        self.favorite_item = QTreeWidgetItem(["收藏"])
        self.favorite_item.setData(0, Qt.UserRole, "favorites")
        self.favorite_item.setData(0, Qt.UserRole + 1, 0)
        self.favorite_item.setData(0, Qt.UserRole + 2, False)
        self.favorite_item.setData(0, Qt.UserRole + 3, 0)
        self.favorite_item.setData(0, Qt.UserRole + 4, "category")
        self.favorite_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.favorite_item.setToolTip(0, "置顶显示已收藏的文件")
        self.tree.insertTopLevelItem(0, self.favorite_item)
        self.category_items.append(self.favorite_item)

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
        action = getattr(self, "category_empty_action", None)
        if action is not None and action.isChecked() != bool(checked):
            action.blockSignals(True)
            action.setChecked(bool(checked))
            action.blockSignals(False)
        self._apply_category_visibility()

    def _set_ignore_classified(self, checked: bool) -> None:
        self.run_js(
            "window.anyfile && window.anyfile.setIgnoreClassified("
            + ("true" if checked else "false")
            + ")"
        )

    def _apply_category_visibility(self) -> None:
        if not hasattr(self, "show_empty_categories"):
            return
        show_empty = bool(self.show_empty_categories.isChecked())
        if show_empty:
            for item in [self.basic_group] + list(self.category_items):
                item.setHidden(False)
            return

        for item in self.category_items:
            key = str(item.data(0, Qt.UserRole) or "")
            count = int(item.data(0, Qt.UserRole + 1) or 0)
            is_group = item.data(0, Qt.UserRole + 4) == "group"
            if key == "favorites":
                item.setHidden(False)
            elif not is_group:
                item.setHidden(count <= 0)

        ordered = sorted(
            self.category_items,
            key=lambda entry: int(entry.data(0, Qt.UserRole + 3) or 0),
            reverse=True,
        )
        for item in ordered:
            if item.data(0, Qt.UserRole + 4) != "group":
                continue
            count = int(item.data(0, Qt.UserRole + 1) or 0)
            child_visible = any(
                not item.child(index).isHidden() for index in range(item.childCount())
            )
            show = count > 0 or child_visible
            item.setHidden(not show)

        basic_visible = any(
            not self.basic_group.child(index).isHidden()
            for index in range(self.basic_group.childCount())
        )
        self.basic_group.setHidden(not basic_visible)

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
        if item is getattr(self, "favorite_item", None):
            return
        menu = QMenu(self)
        if item is None or item is self.basic_group:
            menu.addAction("新建分组", lambda: self.add_category_group_dialog(None))
        else:
            key = item.data(0, Qt.UserRole)
            is_group = item.data(0, Qt.UserRole + 4) == "group"
            node_id = item.data(0, Qt.UserRole + 5)
            if not is_group and key and key != "group":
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
        menu.addSeparator()
        empty = SwitchMenuAction(
            menu,
            "显示空标签",
            self.show_empty_tags.isChecked(),
            self.show_empty_tags.setChecked,
        )
        menu.addAction(empty)
        menu.addSeparator()
        menu.addAction("分类与标签使用引导…", self.show_category_guide)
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

    def _create_tag_and_assign(self, file_ids: list[str]) -> None:
        if not file_ids:
            return
        name, ok = QInputDialog.getText(
            self, "新建标签并添加", "标签名称："
        )
        if not ok or not name.strip():
            return
        payload = {"name": name.strip()}
        groups = self._fetch_tag_groups()
        if groups:
            options = ["未分组"] + [group.get("name", "") for group in groups]
            choice, chosen = QInputDialog.getItem(
                self, "新建标签并添加", "标签分组：", options, 0, False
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
            with urllib.request.urlopen(request, timeout=6) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "新建标签失败", str(exc))
            return
        if not data.get("ok"):
            QMessageBox.warning(self, "新建标签失败", data.get("error", "无法保存标签"))
            return
        try:
            tag_id = int(data.get("id"))
        except (TypeError, ValueError):
            QMessageBox.warning(self, "新建标签失败", "服务没有返回新标签 ID")
            return
        self._rebuild_tags()
        self._update_file_tags(file_ids, tag_id, True)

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

    def _create_category_and_assign(self, file_ids: list[str]) -> None:
        if not file_ids:
            return
        parent_id = self._pick_group()
        if parent_id is None:
            return
        name, ok = QInputDialog.getText(
            self, "新建分类并添加", "分类名称："
        )
        if not ok or not name.strip():
            return
        tree, category_id = self._post_category_with_id(
            {
                "parent_id": parent_id,
                "name": name.strip(),
                "extensions": "",
                "is_group": False,
            }
        )
        if tree is None:
            return
        if category_id is None:
            QMessageBox.warning(self, "新建分类失败", "服务没有返回新分类 ID")
            return
        self._after_categories_changed()
        self._update_category_files(file_ids, category_id, True)

    def _post_category_with_id(self, payload: dict) -> tuple[list[dict] | None, int | None]:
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
            return None, None
        if not data.get("ok"):
            QMessageBox.warning(self, "操作失败", data.get("error", "无法保存分类"))
            return None, None
        try:
            category_id = int(data.get("id"))
        except (TypeError, ValueError):
            category_id = None
        return data.get("tree") or [], category_id

    def _post_category_raw(self, payload: dict) -> list[dict] | None:
        tree, _category_id = self._post_category_with_id(payload)
        return tree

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
            f"确定删除「{item.text(0)}」及其所有子分类吗？\n"
            "这只删除分类和关联关系，不会移动或删除磁盘文件。",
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
            " const target = el && el.closest('.card[data-id], .list-row[data-id]');"
            " return target ? target.dataset.id : ''; })()"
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
        menu.addAction("打开文件夹", lambda: self._reveal_item(item))
        menu.addAction("重命名（别名）", lambda: self._rename_alias(item))
        favorite_state = (
            bool(getattr(self, "_selected_favorite_all", False))
            if batch
            else bool(item.get("favorite"))
        )
        menu.addAction(
            SwitchMenuAction(
                menu,
                "收藏",
                favorite_state,
                lambda checked: self._update_favorite_files(file_ids, checked),
            )
        )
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
                switch = SwitchMenuAction(
                    submenu,
                    label,
                    category_id in assigned,
                    lambda checked, cid=category_id: self._update_category_files(
                        file_ids, cid, checked
                    ),
                )
                submenu.addAction(switch)
        submenu.addSeparator()
        submenu.addAction(
            "新建分类并添加…",
            lambda: self._create_category_and_assign(file_ids),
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
                switch = SwitchMenuAction(
                    tag_menu,
                    tag.get("name", ""),
                    tag["id"] in assigned_tags,
                    lambda checked, tid=tag["id"]: self._update_file_tags(
                        file_ids, tid, checked
                    ),
                )
                tag_menu.addAction(switch)
        tag_menu.addSeparator()
        tag_menu.addAction(
            "新建标签并添加…",
            lambda: self._create_tag_and_assign(file_ids),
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

    def _update_favorite_files(self, file_ids: list[str], favorite: bool) -> None:
        if not file_ids:
            return
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/files/favorite",
                data=json.dumps(
                    {"file_ids": [str(value) for value in file_ids], "favorite": bool(favorite)}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(request, timeout=15).read()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "收藏失败", str(exc))
            return
        self.run_js("window.anyfile && window.anyfile.reloadFavorites()")
        self._notify(f"已收藏 {len(file_ids)} 个文件" if favorite else f"已取消收藏 {len(file_ids)} 个文件")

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

    def poll_desktop_bridge(self) -> None:
        bridge = getattr(self, "desktop_bridge", None)
        if bridge is None:
            return
        for command in bridge.poll():
            command_id = int(command.get("id") or 0)
            action = str(command.get("action") or "")
            arguments = command.get("arguments") or {}
            try:
                if action == "status":
                    result = {
                        "ok": True,
                        "title": self.windowTitle(),
                        "theme": self.theme,
                        "players": len(self._players),
                        "selected": (self.detail._current or {}).get("name", ""),
                        "bridge": True,
                    }
                elif action == "screenshot":
                    target = (
                        data_dir()
                        / "debug"
                        / f"desktop-{time.strftime('%Y%m%d-%H%M%S')}-{command_id}.png"
                    )
                    target.parent.mkdir(parents=True, exist_ok=True)
                    saved = self.grab().save(str(target))
                    result = {
                        "ok": bool(saved),
                        "path": str(target),
                        "error": "" if saved else "截图保存失败",
                    }
                elif action == "reveal":
                    path = Path(str(arguments.get("path") or ""))
                    logger.info("MCP 测试打开文件夹：%s", path)
                    if not path.exists():
                        result = {"ok": False, "error": "文件不存在", "path": str(path)}
                    else:
                        shell = bool(Library.reveal(path))
                        qt = False
                        if not shell:
                            qt = bool(
                                QDesktopServices.openUrl(
                                    QUrl.fromLocalFile(str(path.parent))
                                )
                            )
                        logger.info(
                            "MCP 测试打开文件夹结果：shell=%s qt=%s path=%s",
                            shell,
                            qt,
                            path,
                        )
                        result = {
                            "ok": shell or qt,
                            "shell": shell,
                            "qtdesktop": qt,
                            "path": str(path),
                            "error": "" if (shell or qt) else "系统 Shell 拒绝访问",
                        }
                else:
                    result = {"ok": False, "error": f"未知测试操作：{action}"}
            except Exception as exc:  # noqa: BLE001
                logger.exception("MCP 测试操作失败：%s", action)
                result = {"ok": False, "error": str(exc)}
            bridge.complete(command_id, result)

    def _reveal_item(self, item: dict) -> None:
        path_value = str(item.get("path") or "")
        path = Path(path_value)
        logger.info("右键打开文件夹：%s", path)
        if not path.exists():
            logger.warning("文件已不存在：%s", path)
            self._notify("文件已不存在")
            return
        # 在 GUI 线程调用 Shell，避免 Flask 工作线程里 Shell 打开受限。
        if Library.reveal(path):
            self._notify("已打开文件夹")
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
        logger.warning(
            "本地 Shell 打开失败，QDesktopServices=%s，目录=%s",
            opened,
            path.parent,
        )
        self._notify("已打开文件夹" if opened else "无法打开所在文件夹")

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

    def _add_dock_switch(self, menu: QMenu, title: str, dock: QDockWidget) -> None:
        switch = SwitchMenuAction(
            menu,
            title,
            not dock.isHidden(),
            dock.setVisible,
        )
        menu.addAction(switch)
        dock.visibilityChanged.connect(
            lambda _visible, item=switch, target=dock: item.setChecked(
                not target.isHidden()
            )
        )

    def _build_menus(self) -> None:
        bar = self.menu_strip

        file_menu = bar.addMenu("文件")
        refresh = QAction("刷新文件列表", self)
        refresh.setShortcut("F5")
        refresh.triggered.connect(lambda: self.run_js("window.anyfile && window.anyfile.refresh()"))
        file_menu.addAction(refresh)

        file_menu.addSeparator()

        quit_action = QAction("退出", self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.quit_application)
        file_menu.addAction(quit_action)

        view_menu = bar.addMenu("视图")
        self._add_dock_switch(view_menu, "分类", self.sidebar_dock)
        self._add_dock_switch(view_menu, "标签", self.tag_dock)
        self._add_dock_switch(view_menu, "详情", self.detail_dock)
        view_menu.addSeparator()
        reset = QAction("重置面板布局", self)
        reset.triggered.connect(self.reset_layout)
        view_menu.addAction(reset)

        preferences_menu = bar.addMenu("偏好")
        settings = QAction("设置…", self)
        settings.setShortcut("Ctrl+,")
        settings.triggered.connect(self.open_settings)
        preferences_menu.addAction(settings)
        preferences_menu.addSeparator()
        self.theme_action = SwitchMenuAction(
            preferences_menu,
            "深色（默认开）",
            self.theme == "dark",
            self._on_theme_action,
        )
        self.theme_action.setStatusTip("开启为深色主题，关闭切换为浅色主题；默认开启")
        preferences_menu.addAction(self.theme_action)
        self.mute_action = SwitchMenuAction(
            preferences_menu,
            "全局静音",
            self._muted,
            self._on_mute_action,
        )
        preferences_menu.addAction(self.mute_action)
        self._mute_shortcut = QShortcut(QKeySequence("Ctrl+M"), self)
        self._mute_shortcut.activated.connect(self.mute_action.toggle)

        tools_menu = bar.addMenu("工具")
        content_search = QAction("文档内容搜索…", self)
        content_search.setShortcut("Ctrl+Shift+F")
        content_search.triggered.connect(self.open_content_search)
        tools_menu.addAction(content_search)

        help_menu = bar.addMenu("帮助")
        mcp_help = QAction("MCP 接入说明…", self)
        mcp_help.triggered.connect(self.show_mcp_help)
        help_menu.addAction(mcp_help)
        category_guide = QAction("分类与标签使用引导…", self)
        category_guide.triggered.connect(self.show_category_guide)
        help_menu.addAction(category_guide)
        command_help = QAction("功能与快捷键说明…", self)
        command_help.triggered.connect(self.show_help)
        help_menu.addAction(command_help)
        guide = QAction("使用引导…", self)
        guide.setShortcut("F1")
        guide.triggered.connect(
            lambda: self.run_js("window.anyfile && window.anyfile.startTour()")
        )
        help_menu.addAction(guide)
        help_menu.addSeparator()
        about = QAction("关于 AnyFile", self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(about)
        self.menu_strip.apply_theme(self.theme)
        self.space_menu.setStyleSheet(self.menu_strip.menu_style(self.theme))

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if isinstance(watched, QMenu) and event.type() == QEvent.Show:
            watched.setStyleSheet(self.menu_strip.menu_style(self.theme))
        return super().eventFilter(watched, event)

    def _sync_window_chrome(self) -> None:
        """让 Windows 原生标题栏跟随应用明暗主题。"""
        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            value = ctypes.c_int(1 if self.theme == "dark" else 0)
            for attribute in (20, 19):
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
                )
                if result == 0:
                    break
        except Exception:  # noqa: BLE001
            pass

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_window_chrome()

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

        ignore_classified = bool(state.get("ignoreClassified"))
        if hasattr(self, "ignore_classified_action"):
            self.ignore_classified_action.setChecked(ignore_classified)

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
        self._selected_favorite_all = bool(state.get("selectedFavoriteAll"))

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
        if selected and selected_count <= 1:
            self.detail.favorite_action.setChecked(bool(selected.get("favorite")))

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
        if key == "favorites":
            self._update_favorite_files(file_ids, True)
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
        player.volume_changed.connect(
            lambda value, source=player: self._sync_player_volume(value, source)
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

    def _sync_player_volume(self, value: int, source) -> None:
        for player in list(self._players):
            if player is not source:
                player.apply_global_volume(value)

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

    def _on_theme_action(self, checked: bool) -> None:
        theme = "dark" if checked else "light"
        if theme == self.theme:
            return
        settings = self._settings()
        settings.setValue("ui/theme", theme)
        settings.sync()
        self.apply_theme(theme)
        self._notify(f"已切换为{'深色' if theme == 'dark' else '浅色'}主题")

    def apply_theme(self, theme: str) -> None:
        self.theme = "light" if theme == "light" else "dark"
        if hasattr(self, "theme_action"):
            self.theme_action.blockSignals(True)
            self.theme_action.setChecked(self.theme == "dark")
            self.theme_action.blockSignals(False)
        app = QApplication.instance()
        if app is not None:
            apply_theme_to_app(app, self.theme)
            self.menu_strip.apply_theme(self.theme)
            self.space_menu.setStyleSheet(self.menu_strip.menu_style(self.theme))
            self._sync_window_chrome()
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

    def open_content_search(self) -> None:
        window = self._content_search_window
        if window is not None:
            try:
                window.show()
                window.raise_()
                window.activateWindow()
                return
            except RuntimeError:
                self._content_search_window = None
        from anyfile.desktop_content_search import ContentSearchWindow

        window = ContentSearchWindow(self)
        window.destroyed.connect(lambda: setattr(self, "_content_search_window", None))
        self._content_search_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def locate_content_search_result(self, file_id: str) -> None:
        self.run_js(
            "window.anyfile && window.anyfile.selectOnly("
            + json.dumps(str(file_id))
            + ")"
        )
        self.raise_()
        self.activateWindow()

    def open_settings(self) -> None:
        if self._settings_open:
            return
        self._settings_open = True
        try:
            dialog = SettingsDialog(self)
            dialog.exec()
        finally:
            self._settings_open = False

    def show_category_guide(self) -> None:
        from anyfile.desktop_help import show_categories_guide_dialog

        show_categories_guide_dialog(self)

    def show_help(self) -> None:
        from anyfile.desktop_help import show_help_dialog

        show_help_dialog(self, f"{self.base_url}/mcp")

    def show_mcp_help(self) -> None:
        url = f"{self.base_url}/mcp"
        profile_path = r"%USERPROFILE%\.dsh\profiles\desktop\cordis.patch.yml"
        config = (
            "- insert:\n"
            "    - id: anyfile-mcp\n"
            "      name: '@deepseek-ai/dsh-mcp-client'\n"
            "      config:\n"
            "        serverName: anyfile\n"
            "        transport: streamable-http\n"
            f"        url: {url}\n"
            "        failOnStartupError: false"
        )
        box = QMessageBox(self)
        box.setWindowTitle("MCP 接入说明")
        box.setIcon(QMessageBox.Information)
        box.setText("AnyFile 已内置 MCP 服务，不需要单独启动程序。")
        box.setInformativeText(
            f"MCP 地址（AnyFile 运行期间有效）：\n{url}\n\n"
            f"DSH Desktop：把下面的配置追加到\n{profile_path}\n然后重启 DSH：\n\n"
            f"{config}\n\n"
            "AnyFile 没有启动时不影响 DSH；启动 AnyFile 后会自动提供工具。\n"
            "如果 8848 被占用，AnyFile 会换端口，以这里显示的地址为准。\n"
            "完整说明见安装目录 docs/AGENT_MCP.md。"
        )
        box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.setStandardButtons(QMessageBox.Ok)
        box.exec()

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
        if not hasattr(self, "tag_dock"):
            return
        try:
            heights = [self.sidebar_dock.height(), self.tag_dock.height()]
            self._settings().setValue(
                "ui/sidebarDockHeights", json.dumps(heights)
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
        heights = settings.value("ui/sidebarDockHeights")
        if heights and hasattr(self, "tag_dock"):
            try:
                values = json.loads(str(heights))
                if (
                    isinstance(values, list)
                    and len(values) == 2
                    and all(int(value) > 0 for value in values)
                ):
                    self.resizeDocks(
                        [self.sidebar_dock, self.tag_dock],
                        [int(values[0]), int(values[1])],
                        Qt.Vertical,
                    )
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
        self.tag_dock.setVisible(True)
        self.detail_dock.setVisible(True)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.sidebar_dock)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.tag_dock)
        self.splitDockWidget(self.sidebar_dock, self.tag_dock, Qt.Vertical)
        self.addDockWidget(Qt.RightDockWidgetArea, self.detail_dock)
        self.resizeDocks([self.sidebar_dock, self.detail_dock], [215, 310], Qt.Horizontal)
        self.resizeDocks([self.sidebar_dock, self.tag_dock], [430, 170], Qt.Vertical)
        self._save_sidebar_splitter()
        self._save_dock_widths()

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(build_icon(), self)
        tray.setToolTip("AnyFile")
        menu = QMenu(self)
        show_action = menu.addAction("显示主窗口")
        show_action.triggered.connect(self._show_from_tray)
        menu.addSeparator()
        quit_action = menu.addAction("退出 AnyFile")
        quit_action.triggered.connect(self.quit_application)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.messageClicked.connect(self._show_from_tray)
        tray.show()
        self._tray = tray
        self._tray_menu = menu
        app = QApplication.instance()
        if app is not None:
            app.setQuitOnLastWindowClosed(False)

    def _on_tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        if sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.user32.SetForegroundWindow(int(self.winId()))
            except Exception:  # noqa: BLE001
                pass

    def _close_action(self) -> str:
        action = str(self._settings().value("window/closeAction", "ask") or "ask")
        return action if action in {"ask", "minimize", "quit"} else "ask"

    def _ask_close_action(self) -> tuple[str, bool]:
        box = QMessageBox(self)
        box.setWindowTitle("关闭 AnyFile")
        box.setIcon(QMessageBox.Question)
        box.setText("要退出 AnyFile，还是最小化到系统托盘？")
        box.setInformativeText(
            "最小化到系统托盘后，AnyFile 和本地服务会继续在后台运行，可随时从托盘图标恢复。"
        )
        minimize_button = box.addButton(
            "最小化到托盘", QMessageBox.ButtonRole.AcceptRole
        )
        quit_button = box.addButton(
            "退出 AnyFile", QMessageBox.ButtonRole.DestructiveRole
        )
        cancel_button = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        remember = QCheckBox("记住我的选择，下次不再询问")
        box.setCheckBox(remember)
        box.setDefaultButton(minimize_button)
        box.setEscapeButton(cancel_button)
        box.exec()
        clicked = box.clickedButton()
        if clicked is minimize_button:
            return "minimize", remember.isChecked()
        if clicked is quit_button:
            return "quit", remember.isChecked()
        return "cancel", False

    def _minimize_to_tray(self) -> None:
        self.hide()
        tray = getattr(self, "_tray", None)
        if tray is not None and tray.supportsMessages():
            tray.showMessage(
                "AnyFile",
                "AnyFile 已最小化到系统托盘，单击托盘图标可恢复。",
                build_icon(),
                2500,
            )

    def quit_application(self) -> None:
        self._force_quit = True
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        if not self._force_quit:
            action = self._close_action()
            tray = getattr(self, "_tray", None)
            if tray is not None:
                if action == "minimize":
                    self._minimize_to_tray()
                    event.ignore()
                    return
                if action == "ask":
                    choice, remember = self._ask_close_action()
                    if choice == "cancel":
                        event.ignore()
                        return
                    if remember:
                        settings = self._settings()
                        settings.setValue("window/closeAction", choice)
                        settings.sync()
                    if choice == "minimize":
                        self._minimize_to_tray()
                        event.ignore()
                        return
        bridge = getattr(self, "desktop_bridge", None)
        if bridge is not None:
            bridge.detach()
        startup_splash = getattr(self, "_startup_splash", None)
        if startup_splash is not None:
            try:
                startup_splash.close()
            except Exception:  # noqa: BLE001
                pass
        settings = self._settings()
        settings.setValue("window/geometry", self.saveGeometry())
        settings.setValue("window/state", self.saveState())
        self._save_sidebar_splitter()
        self._save_dock_widths()
        self._timer.stop()
        for player in list(getattr(self, "_players", [])):
            try:
                player.close()
            except Exception:  # noqa: BLE001
                pass
        search_window = getattr(self, "_content_search_window", None)
        if search_window is not None:
            try:
                result_dialog = getattr(search_window, "_result_dialog", None)
                if result_dialog is not None:
                    result_dialog.close()
                search_window.close()
            except Exception:  # noqa: BLE001
                pass
        tray = getattr(self, "_tray", None)
        if tray is not None:
            try:
                tray.hide()
            except Exception:  # noqa: BLE001
                pass
            self._tray = None
        self.window().hide()
        QApplication.processEvents()
        if getattr(self, "server", None) is not None:
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        event.accept()
        app = QApplication.instance()
        if app is not None:
            QTimer.singleShot(0, app.quit)
