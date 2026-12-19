"""AnyFile 原生播放器窗口与播放控件。"""

from __future__ import annotations

import re
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import imageio_ffmpeg

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    QSettings,
    QTimer,
    QUrl,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem, QVideoWidget
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSlider,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import data_dir
from .desktop_theme import (
    PLAYER_QSS,
    get_ui_theme,
    is_dark,
    theme_color,
    themed_qss,
)
from .desktop_utils import find_subtitle_file, fmt_time, parse_subtitle_file
from .desktop_widgets import SwitchMenuAction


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
    """点击轨道直接跳转的进度条；悬停时上报时间位置。"""

    hovered = Signal(int, int)
    hover_left = Signal()

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.setMouseTracking(True)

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

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        super().mouseMoveEvent(event)
        if self.maximum() > self.minimum():
            x = int(event.position().x())
            value = QStyle.sliderValueFromPosition(
                self.minimum(),
                self.maximum(),
                x,
                max(1, self.width()),
            )
            self.hovered.emit(int(value), x)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hover_left.emit()
        super().leaveEvent(event)


class SeekPreviewPopup(QFrame):
    """进度条悬停预览：当前时间 + 当前帧缩略图。"""

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint)
        self.setObjectName("seekPreview")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFixedWidth(256)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 7)
        layout.setSpacing(5)
        self.image = QLabel("载入画面…")
        self.image.setObjectName("seekPreviewImage")
        self.image.setFixedSize(240, 135)
        self.image.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.image)
        self.time_label = QLabel("0:00")
        self.time_label.setObjectName("seekPreviewTime")
        self.time_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.time_label)
        self.apply_theme()

    def apply_theme(self) -> None:
        dark = is_dark()
        bg = "#1f1f1f" if dark else "#ffffff"
        border = "#3a3a3a" if dark else "#d9d9e2"
        text = "#f2f2f3" if dark else "#26262c"
        muted = "#a2a2a8" if dark else "#73737c"
        self.setStyleSheet(
            f"QFrame#seekPreview {{ background: {bg}; border: 1px solid {border}; border-radius: 6px; }}"
            f"QLabel#seekPreviewImage {{ background: #141414; border-radius: 4px; color: {muted}; font-size: 11px; }}"
            f"QLabel#seekPreviewTime {{ color: {text}; font-size: 12px; font-weight: 600; }}"
        )

    def set_time(self, text: str) -> None:
        self.time_label.setText(text)

    def set_placeholder(self, text: str) -> None:
        self.image.clear()
        self.image.setText(text)

    def set_frame(self, path: str) -> None:
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.set_placeholder("无法读取预览")
            return
        self.image.setPixmap(
            pixmap.scaled(
                self.image.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )

    def show_at(self, x: int, y: int) -> None:
        self.adjustSize()
        app = QApplication.instance()
        screen = app.screenAt(QPoint(x, y)) if app is not None else None
        area = screen.availableGeometry() if screen is not None else None
        left = area.left() + 8 if area is not None else 0
        right = area.right() - 8 - self.width() if area is not None else x
        top = area.top() + 8 if area is not None else 0
        px = max(left, min(right, x - self.width() // 2))
        py = max(top, y - self.height() - 10)
        self.move(px, py)
        self.show()
        self.raise_()

class CirclePlayButton(QAbstractButton):
    """用 QPainter 绘制的抗锯齿圆形按钮，避免 QSS 圆角出现锯齿。"""

    def __init__(self, parent=None, primary: bool = False):
        super().__init__(parent)
        self._primary = bool(primary)
        size = 40 if self._primary else 58
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_Hover, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)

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
        if self._primary:
            fill = QColor(theme_color("accent"))
            if self.isDown():
                fill = fill.darker(115)
            elif self.underMouse():
                fill = fill.lighter(112)
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            painter.drawEllipse(QRectF(self.rect()).adjusted(0, 0, -0.01, -0.01))
        else:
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

    preview_ready = Signal(str, int, str)
    volume_changed = Signal(int)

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
        self._syncing_volume = False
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
        self.setStyleSheet(themed_qss(PLAYER_QSS, get_ui_theme()))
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
        self._hover_ms = 0
        self._preview_pending: set[int] = set()
        self._preview_cache: dict[int, str] = {}
        self._preview_closed = False
        self._preview_executor = ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="seek-preview",
        )
        self._preview_process_lock = threading.Lock()
        self._preview_processes: set[subprocess.Popen] = set()
        self._preview_debounce = QTimer(self)
        self._preview_debounce.setSingleShot(True)
        self._preview_debounce.setInterval(120)
        self._preview_debounce.timeout.connect(self._request_seek_preview)
        self._preview_popup = SeekPreviewPopup()
        self.preview_ready.connect(self._on_preview_ready)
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

        self.volume_overlay = QLabel(self.body)
        self.volume_overlay.setObjectName("playerVolumeOverlay")
        self.volume_overlay.setAlignment(Qt.AlignCenter)
        self.volume_overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.volume_overlay.setFixedSize(200, 68)
        self.volume_overlay.hide()
        self._volume_overlay_timer = QTimer(self)
        self._volume_overlay_timer.setSingleShot(True)
        self._volume_overlay_timer.timeout.connect(self.volume_overlay.hide)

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
        self.position.hovered.connect(self._on_seek_hover)
        self.position.hover_left.connect(self._hide_seek_preview)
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

        self.play_button = CirclePlayButton(primary=True)
        self.play_button.setObjectName("playerPlay")
        self.play_button.setIcon(self._icon(QStyle.SP_MediaPlay))
        self.play_button.setIconSize(QSize(20, 20))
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
        self.playlist_action = SwitchMenuAction(
            self.settings_menu,
            "播放列表",
            False,
            self._toggle_playlist,
        )
        self.settings_menu.addAction(self.playlist_action)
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
        color = QColor("#d2d2d6" if is_dark() else "#3c3c44")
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
        color = QColor("#d2d2d6" if is_dark() else "#3c3c44")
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
        color = color or ("#d2d2d6" if is_dark() else "#3c3c44")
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
        self.snapshot_action.setIcon(self._icon(QStyle.SP_DialogSaveButton))
        self.system_action.setIcon(self._icon(QStyle.SP_ComputerIcon))

    def apply_theme(self, theme: str) -> None:
        self.setStyleSheet(themed_qss(PLAYER_QSS, theme))
        if hasattr(self, "_preview_popup"):
            self._preview_popup.apply_theme()
        self._refresh_icons()
        self.update()

    def _persist_volume(self, value: int) -> None:
        try:
            self._settings_store.setValue("player/volume", max(0, min(100, int(value))))
            self._settings_store.sync()
        except Exception:  # noqa: BLE001
            pass

    def apply_global_volume(self, value: int) -> None:
        """接收其他播放器同步过来的全局音量，不再反向广播。"""
        self._syncing_volume = True
        try:
            self.volume.setValue(max(0, min(100, int(value))))
        finally:
            self._syncing_volume = False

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
        self._persist_volume(value)
        if not self._syncing_volume:
            self.volume_changed.emit(value)

    def _update_mute_button(self) -> None:
        muted = self.audio.isMuted() or self.volume.value() == 0
        self.mute_button.setIcon(
            self._icon(QStyle.SP_MediaVolumeMuted if muted else QStyle.SP_MediaVolume)
        )
        self.mute_button.setToolTip("音量")

    def _adjust_volume(self, delta: int) -> None:
        self.volume.setValue(max(0, min(100, self.volume.value() + delta)))
        self._show_volume_overlay(self.volume.value())

    def _show_volume_overlay(self, value: int) -> None:
        if not hasattr(self, "volume_overlay"):
            return
        self.volume_overlay.setText(f"音量 {value}%")
        self._position_volume_overlay()
        self.volume_overlay.show()
        self.volume_overlay.raise_()
        self._volume_overlay_timer.start(2000)

    def _position_volume_overlay(self) -> None:
        if not hasattr(self, "volume_overlay"):
            return
        target = self.cover if not self.cover.isHidden() else self.video_stage
        if target.isHidden():
            target = self.video_stage
        geometry = target.geometry()
        self.volume_overlay.move(
            geometry.x() + (geometry.width() - self.volume_overlay.width()) // 2,
            geometry.y() + (geometry.height() - self.volume_overlay.height()) // 2,
        )
        if self.volume_overlay.isVisible():
            self.volume_overlay.raise_()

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

    @staticmethod
    def _preview_bucket(position_ms: int) -> int:
        return max(0, int(round(max(0, position_ms) / 1000.0)))

    def _preview_source(self) -> str:
        path = str(self.item.get("path") or "")
        return path if path and Path(path).is_file() else ""

    def _preview_target(self, bucket: int) -> Path:
        file_id = re.sub(r"[^0-9A-Za-z_-]+", "_", str(self.item.get("id") or "video"))[:80]
        mtime = int(float(self.item.get("mtime") or 0))
        return data_dir() / "player-previews" / f"{file_id}_{mtime}_{bucket}.jpg"

    def _on_seek_hover(self, position: int, x: int) -> None:
        self._hover_ms = int(position)
        self._preview_popup.set_time(fmt_time(position))
        if self.item.get("kind") != "video":
            self._preview_popup.set_placeholder("音频")
        else:
            bucket = self._preview_bucket(position)
            cached = self._preview_cache.get(bucket)
            if cached:
                self._preview_popup.set_frame(cached)
            elif not self._preview_source():
                self._preview_popup.set_placeholder("无本地画面预览")
            else:
                target = self._preview_target(bucket)
                if target.is_file() and target.stat().st_size > 0:
                    self._preview_cache[bucket] = str(target)
                    self._preview_popup.set_frame(str(target))
                else:
                    self._preview_popup.set_placeholder("载入画面…")
        global_pos = self.position.mapToGlobal(QPoint(x, 0))
        self._preview_popup.show_at(global_pos.x(), global_pos.y())
        if self.item.get("kind") == "video" and self._preview_source():
            self._preview_debounce.start()

    def _hide_seek_preview(self) -> None:
        self._preview_debounce.stop()
        self._preview_popup.hide()

    def _request_seek_preview(self) -> None:
        if self._preview_closed or self.item.get("kind") != "video":
            return
        if not self._preview_popup.isVisible():
            return
        source = self._preview_source()
        if not source:
            return
        bucket = self._preview_bucket(self._hover_ms)
        if bucket in self._preview_cache:
            return
        target = self._preview_target(bucket)
        if target.is_file() and target.stat().st_size > 0:
            self._preview_cache[bucket] = str(target)
            if self._preview_popup.isVisible():
                self._preview_popup.set_frame(str(target))
            return
        if bucket in self._preview_pending:
            return
        self._preview_pending.add(bucket)
        item_id = str(self.item.get("id") or "")
        self._preview_executor.submit(
            self._extract_seek_preview,
            item_id,
            bucket,
            source,
            target,
        )

    def _extract_seek_preview(
        self,
        item_id: str,
        bucket: int,
        source: str,
        target: Path,
    ) -> None:
        path = ""
        tmp = target.with_name(f"{target.name}.{time.time_ns()}.tmp.jpg")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            cmd = [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                "-ss",
                str(bucket),
                "-i",
                source,
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-an",
                "-sn",
                "-vf",
                "scale=240:-2:flags=lanczos",
                "-q:v",
                "4",
                "-y",
                str(tmp),
            ]
            self._run_preview_command(cmd, timeout=15)
            if tmp.is_file() and tmp.stat().st_size > 0:
                tmp.replace(target)
                path = str(target)
        except Exception:  # noqa: BLE001
            path = ""
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        if self._preview_closed:
            return
        try:
            self.preview_ready.emit(item_id, bucket, path)
        except RuntimeError:
            pass

    def _on_preview_ready(self, item_id: str, bucket: int, path: str) -> None:
        self._preview_pending.discard(bucket)
        if self._preview_closed:
            return
        if item_id != str(self.item.get("id") or ""):
            return
        if not path:
            if self._preview_popup.isVisible() and self._preview_bucket(self._hover_ms) == bucket:
                self._preview_popup.set_placeholder("无法读取预览")
            return
        self._preview_cache[bucket] = path
        if (
            self._preview_popup.isVisible()
            and self._preview_bucket(self._hover_ms) == bucket
        ):
            self._preview_popup.set_frame(path)

    def _clear_seek_preview(self) -> None:
        self._preview_debounce.stop()
        self._hover_ms = 0
        self._preview_pending.clear()
        self._preview_cache.clear()
        self._preview_popup.set_placeholder("载入画面…")
        self._preview_popup.hide()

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
        self._position_volume_overlay()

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
        self._clear_seek_preview()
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
            external = SwitchMenuAction(
                self.subtitle_menu,
                f"外挂字幕：{self._external_subtitle_name}",
                self._external_subtitle_enabled,
                self._toggle_external_subtitles,
            )
            self.subtitle_menu.addAction(external)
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
            self._position_volume_overlay()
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
            self._adjust_volume(1)
        elif key == Qt.Key_Down:
            self._adjust_volume(-1)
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

    def _run_preview_command(self, cmd: list[str], timeout: float) -> None:
        with self._preview_process_lock:
            if self._preview_closed:
                return
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._preview_processes.add(proc)
        try:
            proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.communicate(timeout=2)
            except (OSError, subprocess.SubprocessError):
                pass
        finally:
            with self._preview_process_lock:
                self._preview_processes.discard(proc)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_resume()
        self._persist_volume(self.volume.value())
        self._resume_timer.stop()
        with self._preview_process_lock:
            self._preview_closed = True
            processes = list(self._preview_processes)
        for proc in processes:
            try:
                if proc.poll() is None:
                    proc.kill()
            except OSError:
                pass
        self._preview_debounce.stop()
        self._preview_popup.hide()
        self._preview_popup.deleteLater()
        self._preview_executor.shutdown(wait=False, cancel_futures=True)
        self.player.stop()
        event.accept()
