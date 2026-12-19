"""AnyFile 桌面通用控件：流式布局、分类委托、Dock 标题、详情面板。"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from .desktop_theme import theme_color
from .desktop_utils import human_size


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
    def _draw_star(painter, left: int, top: int, color: str) -> None:
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        center_x = left + 6.5
        center_y = top + 6.5
        points = []
        for index in range(10):
            radius = 6.0 if index % 2 == 0 else 2.6
            angle = -math.pi / 2 + index * math.pi / 5
            points.append(
                QPointF(
                    center_x + math.cos(angle) * radius,
                    center_y + math.sin(angle) * radius,
                )
            )
        painter.drawPolygon(QPolygonF(points))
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

        if index.data(Qt.UserRole) == "favorites":
            self._draw_star(
                painter,
                pill.left() + 18,
                pill.top() + (pill.height() - 13) // 2,
                theme_color("accent"),
            )
        else:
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
        self.setFixedHeight(30)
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
        close_button.setText("✕")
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
        self.menu_button.setText("•••")
        self.menu_button.setToolTip("更多操作")
        self.menu_button.setCursor(Qt.PointingHandCursor)
        self.menu_button.setPopupMode(QToolButton.InstantPopup)

        self.menu = QMenu(self.menu_button)
        self.open_action = self.menu.addAction("用默认程序打开")
        self.open_action.triggered.connect(window.open_current)
        self.reveal_action = self.menu.addAction("打开文件夹")
        self.reveal_action.triggered.connect(window.reveal_current)
        self.copy_action = self.menu.addAction("复制完整路径")
        self.copy_action.triggered.connect(window.copy_current_path)
        self.favorite_action = SwitchMenuAction(
            self.menu,
            "收藏",
            False,
            self._toggle_favorite,
        )
        self.menu.addAction(self.favorite_action)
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

    def _toggle_favorite(self, checked: bool) -> None:
        item = self._current
        if not item or not item.get("id"):
            return
        self.window._update_favorite_files([str(item["id"])], bool(checked))

    def _set_enabled(self, enabled: bool) -> None:
        self.menu_button.setEnabled(enabled)
        self.tag_edit_button.setEnabled(enabled)
        self.tag_add_button.setEnabled(enabled)
        self.note_edit.setEnabled(enabled)
        for action in (self.open_action, self.reveal_action, self.copy_action):
            action.setEnabled(enabled)
        self.favorite_action.setEnabled(enabled)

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
        self.favorite_action.setChecked(False)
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
        self.favorite_action.setChecked(False)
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
        self.favorite_action.setChecked(bool(item.get("favorite")))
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
                switch = SwitchMenuAction(
                    self.tag_menu,
                    str(tag.get("name", "")),
                    int(tag["id"]) in current,
                    lambda checked, tag_id=int(tag["id"]): self._assign_tag(
                        tag_id, checked
                    ),
                )
                self.tag_menu.addAction(switch)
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
        track = QRectF(0, 0, 32, 18)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme_color("accent") if checked else theme_color("line")))
        painter.drawRoundedRect(track, 9, 9)
        if self.underMouse():
            painter.setPen(QPen(QColor(theme_color("accent")), 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(QRectF(0.5, 0.5, 31, 17), 8.5, 8.5)
        knob_x = 16 if checked else 2
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#ffffff" if checked else theme_color("folder")))
        painter.drawEllipse(QRectF(knob_x, 2, 14, 14))


class SwitchMenuAction(QWidgetAction):
    """菜单里的开关项统一使用胶囊开关，不再显示勾选记号。"""

    def __init__(
        self,
        parent,
        text: str,
        checked: bool = False,
        on_toggled=None,
    ):
        super().__init__(parent)
        self._on_toggled = on_toggled
        row = QWidget()
        row.setObjectName("menuSwitchRow")
        row.setMinimumWidth(190)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(8)
        self._label = QLabel(text)
        self._label.setObjectName("menuSwitchLabel")
        self._label.setCursor(Qt.PointingHandCursor)
        self._switch = CapsuleSwitch()
        self._switch.setAccessibleName(text)
        self._switch.setChecked(bool(checked))
        self._switch.toggled.connect(self._handle_toggled)
        layout.addWidget(self._label)
        layout.addStretch(1)
        layout.addWidget(self._switch)
        self._label.installEventFilter(self)
        self.setDefaultWidget(row)

    def _handle_toggled(self, checked: bool) -> None:
        if self._on_toggled is not None:
            self._on_toggled(bool(checked))

    def isChecked(self) -> bool:
        return self._switch.isChecked()

    def setChecked(self, checked: bool) -> None:
        self._switch.blockSignals(True)
        self._switch.setChecked(bool(checked))
        self._switch.blockSignals(False)

    def switch(self) -> CapsuleSwitch:
        return self._switch

    def toggle(self) -> None:
        self._switch.toggle()

    def eventFilter(self, watched, event) -> bool:
        if watched is self._label and event.type() == QEvent.MouseButtonRelease:
            if self.isEnabled():
                self._switch.click()
            return True
        return super().eventFilter(watched, event)
