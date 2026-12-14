"""AnyFile 启动加载窗口。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .desktop_theme import get_ui_theme
from .desktop_utils import build_icon


class StartupSplash(QWidget):
    """在 QWebEngine 和服务初始化前先显示，并展示分阶段进度。"""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("AnyFile")
        self.setWindowIcon(build_icon())
        self.setFixedSize(520, 270)

        dark = get_ui_theme() != "light"
        if dark:
            card_bg, border = "#202023", "#3a3a40"
            title, subtitle, status = "#f2f2f5", "#9c9ca6", "#c7c7cf"
            accent, track = "#b8a9dd", "#34343a"
        else:
            card_bg, border = "#ffffff", "#d9d9e2"
            title, subtitle, status = "#222229", "#74747e", "#555560"
            accent, track = "#8b74c0", "#e7e7ee"

        self.setStyleSheet(
            f"""
            QFrame#startupCard {{
                background: {card_bg};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QLabel#startupTitle {{
                color: {title};
                font-size: 25px;
                font-weight: 700;
            }}
            QLabel#startupSubtitle {{
                color: {subtitle};
                font-size: 12px;
            }}
            QLabel#startupVersion {{
                color: {subtitle};
                font-size: 11px;
            }}
            QLabel#startupStatus {{
                color: {status};
                font-size: 12px;
            }}
            QLabel#startupPercent {{
                color: {accent};
                font-size: 12px;
                font-weight: 600;
            }}
            QProgressBar#startupProgress {{
                background: {track};
                border: none;
                border-radius: 4px;
            }}
            QProgressBar#startupProgress::chunk {{
                background: {accent};
                border-radius: 4px;
            }}
            """
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame(self)
        card.setObjectName("startupCard")
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(28, 26, 28, 22)
        layout.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(16)
        icon = QLabel()
        icon.setPixmap(build_icon().pixmap(64, 64))
        icon.setFixedSize(64, 64)
        header.addWidget(icon)

        heading = QVBoxLayout()
        heading.setSpacing(3)
        title_label = QLabel("AnyFile")
        title_label.setObjectName("startupTitle")
        heading.addWidget(title_label)
        subtitle_label = QLabel("本地文件工作台")
        subtitle_label.setObjectName("startupSubtitle")
        heading.addWidget(subtitle_label)
        heading.addStretch(1)
        header.addLayout(heading, 1)

        version = QLabel(f"v{__version__}")
        version.setObjectName("startupVersion")
        version.setAlignment(Qt.AlignRight | Qt.AlignTop)
        header.addWidget(version)
        layout.addLayout(header)
        layout.addStretch(1)

        status_row = QHBoxLayout()
        self.status_label = QLabel("正在准备启动…")
        self.status_label.setObjectName("startupStatus")
        status_row.addWidget(self.status_label, 1)
        self.percent_label = QLabel("0%")
        self.percent_label.setObjectName("startupPercent")
        status_row.addWidget(self.percent_label)
        layout.addLayout(status_row)

        self.progress = QProgressBar()
        self.progress.setObjectName("startupProgress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        layout.addWidget(self.progress)

        self._center_on_screen()

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        self.move(
            geometry.x() + (geometry.width() - self.width()) // 2,
            geometry.y() + (geometry.height() - self.height()) // 2,
        )

    def set_progress(self, value: int, message: str | None = None) -> None:
        value = max(0, min(100, int(value)))
        self.progress.setValue(value)
        self.percent_label.setText(f"{value}%")
        if message:
            self.status_label.setText(message)
        QApplication.processEvents()
