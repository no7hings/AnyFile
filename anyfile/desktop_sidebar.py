"""AnyFile 侧边栏控件：分类树、标签 chip 和分割条。"""

from __future__ import annotations

import json
import time

from PySide6.QtCore import QEvent, QMimeData, QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QDrag, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QSplitterHandle,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .desktop_theme import theme_color
from .desktop_widgets import FlowLayout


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
