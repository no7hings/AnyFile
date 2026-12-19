"""AnyFile 设置窗口与资源目录卡片。"""

from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import EXTENSIONS, KIND_LABELS
from .desktop_utils import system_scale_factor
from .desktop_widgets import CapsuleSwitch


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

        close_row = QHBoxLayout()
        close_label = QLabel("关闭主窗口时")
        close_label.setObjectName("dockHint")
        close_row.addWidget(close_label)
        self.close_behavior_combo = QComboBox()
        self.close_behavior_combo.addItem("每次询问", "ask")
        self.close_behavior_combo.addItem("最小化到系统托盘", "minimize")
        self.close_behavior_combo.addItem("退出程序", "quit")
        current_close_action = str(
            self.window._settings().value("window/closeAction", "ask") or "ask"
        )
        close_index = self.close_behavior_combo.findData(current_close_action)
        if close_index >= 0:
            self.close_behavior_combo.setCurrentIndex(close_index)
        close_row.addWidget(self.close_behavior_combo)
        close_row.addStretch(1)
        layout.addLayout(close_row)

        close_hint = QLabel(
            "选择“每次询问”时，关闭弹窗可勾选“记住我的选择，下次不再询问”；"
            "选择“退出程序”会正常结束本地服务。"
        )
        close_hint.setObjectName("dockHint")
        close_hint.setWordWrap(True)
        layout.addWidget(close_hint)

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
        close_action = str(self.close_behavior_combo.currentData() or "ask")
        settings = self.window._settings()
        settings.setValue("ui/scale", value)
        settings.setValue("ui/followSystem", follow)
        settings.setValue("ui/theme", theme)
        settings.setValue("window/closeAction", close_action)
        self.window.apply_theme(theme)
        mode = f"跟随系统 + {value}%" if follow else f"绝对 {value}%"
        theme_name = "浅色" if theme == "light" else "深色"
        close_name = {
            "ask": "每次询问",
            "minimize": "最小化到系统托盘",
            "quit": "退出程序",
        }.get(close_action, "每次询问")
        self.interface_status.setText(
            f"配色已切换为{theme_name}；缩放：{mode}，重启 AnyFile 后生效；"
            f"关闭行为：{close_name}"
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
