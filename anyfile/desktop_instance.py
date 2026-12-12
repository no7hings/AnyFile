"""桌面端单窗口守卫：同一数据目录只允许一个主窗口。"""

from __future__ import annotations

import ctypes
import json
import os
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .config import data_dir


class DesktopInstance(QObject):
    """第一个实例持有锁文件；后续实例通过激活标记让它恢复并置顶。

    使用文件锁而不是本地 socket，避免 Windows 命名管道/沙箱差异，
    也让“主窗口已最小化时恢复”由已有的 Qt 主线程安全处理。
    """

    activation_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        root = data_dir()
        root.mkdir(parents=True, exist_ok=True)
        self.lock_path = root / "desktop.lock"
        self.activate_path = root / "desktop.activate"
        self.primary = False
        self.pending_activation = False
        self._timer = QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._check_activation_marker)

        for _ in range(2):
            try:
                fd = os.open(
                    self.lock_path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                )
            except FileExistsError:
                pid = self._read_lock_pid()
                # 第一个进程可能刚创建文件还没写完 PID；短暂等待，避免误删活锁。
                for _ in range(10):
                    if pid:
                        break
                    time.sleep(0.05)
                    pid = self._read_lock_pid()
                if pid and self._pid_alive(pid):
                    self._request_activation(pid)
                    return
                try:
                    self.lock_path.unlink(missing_ok=True)
                except OSError:
                    return
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {"pid": os.getpid(), "started": time.time()},
                        ensure_ascii=False,
                    )
                )
            self.primary = True
            self._timer.start()
            self._check_activation_marker()
            return

    def _read_lock_pid(self) -> int:
        try:
            payload = json.loads(self.lock_path.read_text(encoding="utf-8"))
            return int(payload.get("pid") or 0)
        except (OSError, ValueError, TypeError):
            return 0

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        if os.name == "nt":
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            try:
                ctypes.windll.kernel32.CloseHandle(handle)
            except Exception:  # noqa: BLE001
                pass
            return True
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

    def _request_activation(self, pid: int) -> None:
        """通知已经存在的主窗口，并把它带到前台。"""
        if os.name == "nt":
            try:
                ctypes.windll.user32.AllowSetForegroundWindow(pid)
            except Exception:  # noqa: BLE001
                pass
        try:
            marker = self.activate_path.with_name(
                f"desktop.activate.{os.getpid()}.tmp"
            )
            marker.write_text(str(time.time()), encoding="utf-8")
            os.replace(marker, self.activate_path)
        except OSError:
            try:
                marker.unlink(missing_ok=True)
            except (OSError, UnboundLocalError):
                pass

    def _check_activation_marker(self) -> None:
        if not self.primary:
            return
        try:
            if not self.activate_path.is_file():
                return
            self.activate_path.unlink(missing_ok=True)
        except OSError:
            return
        self.pending_activation = True
        self.activation_requested.emit()

    def take_pending_activation(self) -> bool:
        pending = self.pending_activation
        self.pending_activation = False
        return pending

    def close(self) -> None:
        self._timer.stop()
        if self.primary:
            try:
                self.lock_path.unlink(missing_ok=True)
            except OSError:
                pass
        self.primary = False
