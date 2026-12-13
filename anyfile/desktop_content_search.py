"""AnyFile 独立的文档内容搜索窗口。"""

from __future__ import annotations

import html
import json
import logging
import time
import urllib.error
import urllib.request

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .desktop_theme import get_ui_theme
from .desktop_utils import human_size
from .library import Library

logger = logging.getLogger(__name__)


class ContentSearchWindow(QWidget):
    """非模态搜索工具：只展示进度，结束后弹出结果窗口。"""

    def __init__(self, window) -> None:
        super().__init__(window, Qt.Window)
        self.window = window
        self.base_url = window.base_url
        self._job_id = ""
        self._running = False
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._poll)
        self._result_dialog: ContentSearchResultsDialog | None = None

        self.setWindowTitle("文档内容搜索 · AnyFile")
        self.resize(620, 330)
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        title = QLabel("搜索当前空间所有文档的文本内容")
        title.setObjectName("contentSearchTitle")
        layout.addWidget(title)
        self.space_hint = QLabel("当前空间：")
        self.space_hint.setObjectName("dockHint")
        self.space_hint.setWordWrap(True)
        layout.addWidget(self.space_hint)
        hint = QLabel(
            "支持 TXT、Markdown、CSV、日志、代码、DOCX、XLSX、PPTX；"
            "只读取文件，不会修改或移动任何内容。"
        )
        hint.setObjectName("dockHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        query_row = QHBoxLayout()
        query_row.setSpacing(8)
        self.query_input = QLineEdit()
        self.query_input.setPlaceholderText("输入要搜索的文字…")
        self.query_input.setClearButtonEnabled(True)
        self.query_input.returnPressed.connect(self.start_search)
        query_row.addWidget(self.query_input, 1)
        self.case_check = QCheckBox("区分大小写")
        query_row.addWidget(self.case_check)
        layout.addLayout(query_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)

        self.status = QLabel("输入关键词后开始搜索。")
        self.status.setObjectName("dockHint")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.cancel_button = QPushButton("取消")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_search)
        actions.addWidget(self.cancel_button)
        self.start_button = QPushButton("开始搜索")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start_search)
        actions.addWidget(self.start_button)
        layout.addLayout(actions)

        self.query_input.setFocus()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        super().showEvent(event)
        name = str(getattr(self.window, "_space_name", "") or "当前空间")
        self.setWindowTitle(f"文档内容搜索 · {name} · AnyFile")
        self.space_hint.setText(f"当前空间：{name}；搜索会扫描该空间索引中的所有文本文档。")
        self.query_input.setFocus()

    def start_search(self) -> None:
        if self._running:
            return
        query = self.query_input.text().strip()
        if not query:
            self.status.setText("请输入要搜索的内容。")
            self.query_input.setFocus()
            return
        try:
            payload = json.dumps(
                {
                    "query": query,
                    "case_sensitive": self.case_check.isChecked(),
                    "max_results": 100,
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                f"{self.base_url}/api/content-search",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"启动搜索失败：{exc}")
            return
        if not data.get("ok"):
            self.status.setText(str(data.get("error") or "启动搜索失败"))
            return
        job = data.get("job") or {}
        if self._result_dialog is not None:
            self._result_dialog.close()
            self._result_dialog = None
        self._job_id = str(job.get("id") or "")
        self._running = True
        self._set_controls(True)
        self.progress.setRange(0, 0)
        self.status.setText("正在读取当前空间的文件…")
        self._timer.start()

    def cancel_search(self) -> None:
        if not self._running or not self._job_id:
            return
        self.cancel_button.setEnabled(False)
        self.status.setText("正在取消搜索…")
        try:
            request = urllib.request.Request(
                f"{self.base_url}/api/content-search/{self._job_id}/cancel",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=5):
                pass
        except Exception:  # noqa: BLE001
            pass

    def _poll(self) -> None:
        if not self._job_id:
            self._timer.stop()
            return
        try:
            with urllib.request.urlopen(
                f"{self.base_url}/api/content-search/{self._job_id}",
                timeout=8,
            ) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            self._finish_with_error(f"无法获取搜索进度：{exc}")
            return
        if not data.get("ok"):
            self._finish_with_error(str(data.get("error") or "搜索任务不存在"))
            return
        job = data.get("job") or {}
        status = str(job.get("status") or "")
        phase = str(job.get("phase") or "")
        processed = int(job.get("processed") or 0)
        total = int(job.get("total_files") or 0)
        matched = int(job.get("matched_files") or 0)
        if status in {"queued", "running", "cancelling"}:
            if phase == "searching" and total:
                self.progress.setRange(0, 100)
                self.progress.setValue(int(job.get("percent") or 0))
                self.status.setText(
                    f"正在搜索 {processed}/{total} 个文档，"
                    f"已匹配 {matched} 个文件…"
                )
            else:
                self.progress.setRange(0, 0)
                self.status.setText("正在读取当前空间的文件…")
            return
        self._running = False
        self._timer.stop()
        self._set_controls(False)
        if status == "done":
            self.progress.setRange(0, 100)
            self.progress.setValue(100)
            self.status.setText(
                f"搜索完成：{matched} 个文件，"
                f"{int(job.get('match_count') or 0)} 处匹配。"
            )
            self._show_results(job)
        elif status == "cancelled":
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            self.status.setText("搜索已取消。")
        else:
            self._finish_with_error(str(job.get("error") or "搜索失败"))

    def _show_results(self, job: dict) -> None:
        if self._result_dialog is not None:
            self._result_dialog.close()
        self._result_dialog = ContentSearchResultsDialog(
            self.window,
            job,
            on_locate=self.window.locate_content_search_result,
        )
        self._result_dialog.show()
        self._result_dialog.raise_()
        self._result_dialog.activateWindow()

    def _finish_with_error(self, message: str) -> None:
        self._running = False
        self._timer.stop()
        self._set_controls(False)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status.setText(message)

    def _set_controls(self, running: bool) -> None:
        self.query_input.setEnabled(not running)
        self.case_check.setEnabled(not running)
        self.start_button.setEnabled(not running)
        self.cancel_button.setEnabled(running)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        if self._running:
            self.cancel_search()
        self._timer.stop()
        super().closeEvent(event)


class ContentSearchResultsDialog(QDialog):
    """搜索结果窗口：左侧文件，右侧显示命中行前后 5 行。"""

    def __init__(self, window, job: dict, on_locate=None) -> None:
        super().__init__(window, Qt.Window)
        self.window = window
        self.job = job
        self.on_locate = on_locate
        self.results = list(job.get("results") or [])
        self.setWindowTitle(f"搜索结果 · {job.get('query', '')} · AnyFile")
        self.resize(1040, 720)
        self.setMinimumSize(760, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel("文档内容搜索结果")
        title.setObjectName("contentSearchTitle")
        layout.addWidget(title)

        elapsed = max(0.0, float(job.get("finished_at") or 0) - float(job.get("started_at") or 0))
        summary = QLabel(
            f"“{job.get('query', '')}” · "
            f"{len(self.results)} 个文件 · "
            f"{int(job.get('match_count') or 0)} 处匹配 · "
            f"耗时 {elapsed:.1f} 秒"
        )
        summary.setObjectName("dockHint")
        layout.addWidget(summary)
        if job.get("truncated"):
            note = QLabel("结果较多，仅展示前 100 个文件。")
            note.setObjectName("dockHint")
            layout.addWidget(note)

        splitter = QSplitter(Qt.Horizontal)
        self.file_list = QListWidget()
        self.file_list.setMinimumWidth(280)
        self.file_list.currentRowChanged.connect(self._render_current)
        self.file_list.itemDoubleClicked.connect(lambda _item: self._locate_current())
        self.file_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.file_list.customContextMenuRequested.connect(self._file_context_menu)
        splitter.addWidget(self.file_list)

        self.preview = QTextBrowser()
        self.preview.setOpenExternalLinks(False)
        splitter.addWidget(self.preview)
        splitter.setSizes([320, 700])
        layout.addWidget(splitter, 1)

        footer = QHBoxLayout()
        self.locate_button = QPushButton("在主窗口定位")
        self.locate_button.clicked.connect(self._locate_current)
        self.locate_button.setEnabled(False)
        footer.addWidget(self.locate_button)
        footer.addStretch(1)
        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.close)
        footer.addWidget(close_button)
        layout.addLayout(footer)

        for result in self.results:
            item = QListWidgetItem(
                f"{result.get('name', '')}\n"
                f"{int(result.get('match_count') or 0)} 处 · {result.get('folder', '')}"
            )
            item.setData(Qt.UserRole, result)
            item.setSizeHint(QSize(0, 48))
            item.setToolTip(str(result.get("path") or ""))
            self.file_list.addItem(item)
        if self.results:
            self.file_list.setCurrentRow(0)
        else:
            self.preview.setHtml(self._empty_html())
        self._apply_browser_style()

    def _apply_browser_style(self) -> None:
        dark = get_ui_theme() == "dark"
        self.preview.setStyleSheet(
            "QTextBrowser { border: 1px solid #3a3a3a; border-radius: 4px;"
            " background: #1e1e1e; color: #e6e6ea; padding: 8px; }"
            if dark
            else "QTextBrowser { border: 1px solid #d9d9e2; border-radius: 4px;"
            " background: #ffffff; color: #26262c; padding: 8px; }"
        )

    def _render_current(self, row: int) -> None:
        if row < 0 or row >= len(self.results):
            self.locate_button.setEnabled(False)
            return
        self.locate_button.setEnabled(self.on_locate is not None)
        result = self.results[row]
        dark = get_ui_theme() == "dark"
        bg = "#1e1e1e" if dark else "#ffffff"
        fg = "#e6e6ea" if dark else "#26262c"
        muted = "#8f8f96" if dark else "#73737c"
        match_bg = "#3a3150" if dark else "#eee8f8"
        match_fg = "#ffffff" if dark else "#3f3260"
        ext = str(result.get("ext") or "").upper()
        size_text = human_size(float(result.get("size") or 0))
        mtime_text = str(result.get("mtime_text") or "")
        if not mtime_text:
            mtime = float(result.get("mtime") or 0)
            if mtime > 0:
                mtime_text = time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime))
        meta_parts = [part for part in (ext, size_text, f"修改 {mtime_text}" if mtime_text else "") if part]
        parts = [
            f'<html><body style="background:{bg};color:{fg};">',
            f'<h2 style="margin:0 0 4px;font-size:16px;">'
            f'{html.escape(str(result.get("name") or ""))}</h2>',
            f'<p style="color:{muted};font-size:11px;margin:0 0 4px;">'
            f'{" · ".join(html.escape(part) for part in meta_parts)}</p>',
            f'<p style="color:{muted};font-size:11px;margin:0 0 14px;">'
            f'{html.escape(str(result.get("folder") or ""))}</p>',
        ]
        for snippet in result.get("snippets") or []:
            parts.append(
                f'<div style="color:{muted};font-size:11px;margin:12px 0 4px;">'
                f'第 {snippet.get("start_line")}-{snippet.get("end_line")} 行</div>'
            )
            parts.append(
                '<pre style="margin:0;padding:8px;background:'
                + ("#252525" if dark else "#f7f7fa")
                + ';border-radius:4px;white-space:pre-wrap;font-size:11px;line-height:1.55;">'
            )
            for line in snippet.get("lines") or []:
                number = int(line.get("number") or 0)
                text = html.escape(str(line.get("text") or ""))
                if line.get("match"):
                    parts.append(
                        f'<span style="background:{match_bg};color:{match_fg};">'
                        f'{number:>5} | {text}</span>\n'
                    )
                else:
                    parts.append(f'<span style="color:{muted};">{number:>5} | </span>{text}\n')
            parts.append("</pre>")
        parts.append("</body></html>")
        self.preview.setHtml("".join(parts))
        self.preview.verticalScrollBar().setValue(0)

    def _empty_html(self) -> str:
        dark = get_ui_theme() == "dark"
        color = "#8f8f96" if dark else "#73737c"
        return (
            f'<html><body style="background:{"#1e1e1e" if dark else "#ffffff"};'
            f'color:{color};"><p style="padding:24px;">没有找到匹配的文本内容。</p>'
            "</body></html>"
        )

    def _file_context_menu(self, position) -> None:
        item = self.file_list.itemAt(position)
        if item is None:
            return
        self.file_list.setCurrentItem(item)
        result = item.data(Qt.UserRole) or {}
        menu = QMenu(self)
        open_action = menu.addAction("打开文件")
        folder_action = menu.addAction("打开文件夹")
        chosen = menu.exec(self.file_list.viewport().mapToGlobal(position))
        if chosen is open_action:
            self._open_result_file(result)
        elif chosen is folder_action:
            self._open_result_folder(result)

    def _post_result_action(self, result: dict, action: str) -> dict:
        file_id = str(result.get("file_id") or "")
        if not file_id:
            return {"ok": False, "error": "文件信息已失效"}
        request = urllib.request.Request(
            f"{self.window.base_url}/api/{action}/{file_id}",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def _open_result_file(self, result: dict) -> None:
        try:
            data = self._post_result_action(result, "open")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "打开文件", f"打开失败：{exc}")
            return
        if not data.get("ok"):
            QMessageBox.warning(self, "打开文件", str(data.get("error") or "打开失败"))

    def _open_result_folder(self, result: dict) -> None:
        path_value = str(result.get("path") or "")
        path = Path(path_value)
        logger.info("搜索结果打开文件夹：%s", path)
        if path_value and path.exists():
            if Library.reveal(path):
                return
            opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
            logger.warning(
                "搜索结果本地 Shell 打开失败，QDesktopServices=%s，目录=%s",
                opened,
                path.parent,
            )
            if opened:
                return
        else:
            logger.warning("搜索结果路径不存在：%s", path)
        QMessageBox.warning(self, "打开文件夹", "无法打开所在文件夹")

    def _locate_current(self) -> None:
        item = self.file_list.currentItem()
        if item is None:
            return
        result = item.data(Qt.UserRole) or {}
        file_id = str(result.get("file_id") or "")
        if not file_id or self.on_locate is None:
            return
        self.on_locate(file_id)
        self.close()
