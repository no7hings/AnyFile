"""GUI 与 MCP 进程之间的轻量命令桥。"""

from __future__ import annotations

import itertools
import queue
import threading
from typing import Any


class DesktopBridge:
    """MCP 线程提交命令，Qt 主线程执行并回传结果。"""

    def __init__(self) -> None:
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._lock = threading.Lock()
        self._events: dict[int, threading.Event] = {}
        self._results: dict[int, dict[str, Any]] = {}
        self._cancelled: set[int] = set()
        self._ids = itertools.count(1)
        self._attached = False

    @property
    def attached(self) -> bool:
        return self._attached

    def attach(self) -> None:
        self._attached = True

    def detach(self) -> None:
        self._attached = False
        with self._lock:
            events = list(self._events.values())
            self._events.clear()
        for event in events:
            event.set()

    def submit(
        self,
        action: str,
        arguments: dict[str, Any] | None = None,
        timeout: float = 10.0,
    ) -> dict[str, Any]:
        if not self._attached:
            return {"ok": False, "error": "桌面窗口未连接，请先启动 AnyFile 桌面版"}
        command_id = next(self._ids)
        event = threading.Event()
        with self._lock:
            self._events[command_id] = event
        self._queue.put(
            {
                "id": command_id,
                "action": action,
                "arguments": dict(arguments or {}),
            }
        )
        if not event.wait(timeout):
            with self._lock:
                self._events.pop(command_id, None)
                self._cancelled.add(command_id)
            return {"ok": False, "error": f"桌面窗口 {timeout:g} 秒内未响应"}
        with self._lock:
            result = self._results.pop(command_id, None)
            self._events.pop(command_id, None)
        return result or {"ok": False, "error": "桌面窗口未返回结果"}

    def poll(self) -> list[dict[str, Any]]:
        commands: list[dict[str, Any]] = []
        while True:
            try:
                commands.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return commands

    def complete(self, command_id: int, result: dict[str, Any]) -> None:
        with self._lock:
            if command_id in self._cancelled:
                self._cancelled.discard(command_id)
                return
            self._results[command_id] = result
            event = self._events.pop(command_id, None)
        if event is not None:
            event.set()
