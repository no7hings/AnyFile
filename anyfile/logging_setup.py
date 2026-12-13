"""按日期滚动的应用日志。

日志位置：~/.any-file/logs/anyfile-YYYY-MM-DD.log
单个文件超过 2 MB 后追加 .1/.2；默认保留 7 天。
"""

from __future__ import annotations

import atexit
import logging
import re
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import data_dir

_LOGGER = logging.getLogger(__name__)
_CONFIGURED = False
_LOCK = threading.Lock()
_LOG_NAME_RE = re.compile(r"^anyfile-(\d{4}-\d{2}-\d{2})")
_DATE_FMT = "%Y-%m-%d"


class DailyRotatingHandler(logging.Handler):
    """按天打开新文件，并在当天文件过大时保留有限个备份。"""

    def __init__(
        self,
        folder: Path,
        retention_days: int = 7,
        max_bytes: int = 2 * 1024 * 1024,
        backup_count: int = 2,
    ):
        super().__init__()
        self.folder = Path(folder)
        self.retention_days = max(1, int(retention_days))
        self.max_bytes = max(64 * 1024, int(max_bytes))
        self.backup_count = max(1, int(backup_count))
        self._stream = None
        self._current_date: date | None = None
        self._current_path: Path | None = None
        self._write_lock = threading.RLock()
        self.terminator = "\n"
        self.folder.mkdir(parents=True, exist_ok=True)
        self._open_day(datetime.now().date())

    def _path_for(self, day: date) -> Path:
        return self.folder / f"anyfile-{day.strftime(_DATE_FMT)}.log"

    def _cleanup(self, today: date) -> None:
        cutoff = today - timedelta(days=self.retention_days)
        for path in self.folder.glob("anyfile-*.log*"):
            match = _LOG_NAME_RE.match(path.name)
            if not match:
                continue
            try:
                day = datetime.strptime(match.group(1), _DATE_FMT).date()
            except ValueError:
                continue
            if day < cutoff:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _open_day(self, day: date) -> None:
        if self._stream is not None:
            try:
                self._stream.close()
            except OSError:
                pass
        self._current_date = day
        self._current_path = self._path_for(day)
        self._stream = open(self._current_path, "a", encoding="utf-8", buffering=1)
        self._cleanup(day)

    def _rotate_size(self) -> None:
        if self._stream is not None:
            self._stream.close()
        assert self._current_path is not None
        for index in range(self.backup_count, 0, -1):
            source = self._current_path.with_name(
                f"{self._current_path.name}.{index}"
            )
            target = self._current_path.with_name(
                f"{self._current_path.name}.{index + 1}"
            )
            if not source.exists():
                continue
            try:
                if target.exists():
                    target.unlink()
                source.replace(target)
            except OSError:
                pass
        backup = self._current_path.with_name(f"{self._current_path.name}.1")
        try:
            if backup.exists():
                backup.unlink()
            self._current_path.replace(backup)
        except OSError:
            pass
        self._stream = open(self._current_path, "a", encoding="utf-8", buffering=1)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = self.format(record) + "\n"
            with self._write_lock:
                today = datetime.now().date()
                if today != self._current_date or self._stream is None:
                    self._open_day(today)
                try:
                    size = self._current_path.stat().st_size if self._current_path else 0
                except OSError:
                    size = 0
                if size + len(message.encode("utf-8")) > self.max_bytes:
                    self._rotate_size()
                assert self._stream is not None
                self._stream.write(message)
                self._stream.flush()
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def close(self) -> None:
        with self._write_lock:
            if self._stream is not None:
                try:
                    self._stream.close()
                except OSError:
                    pass
                self._stream = None
        super().close()


def _thread_excepthook(args) -> None:
    if args.exc_type is SystemExit:
        return
    _LOGGER.critical(
        "未捕获的线程异常：%s",
        args.thread.name if args.thread else "unknown",
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )


def _exception_hook(exc_type, exc_value, traceback) -> None:
    _LOGGER.critical(
        "未捕获的异常",
        exc_info=(exc_type, exc_value, traceback),
    )
    sys.__excepthook__(exc_type, exc_value, traceback)


def configure_logging() -> Path | None:
    """初始化全局日志；重复调用是安全的。"""
    global _CONFIGURED
    with _LOCK:
        if _CONFIGURED:
            return None
        log_dir = data_dir() / "logs"
        try:
            handler = DailyRotatingHandler(log_dir)
        except OSError as exc:
            print(f"[AnyFile] 无法创建日志目录 {log_dir}: {exc}", file=sys.stderr)
            return None
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        root.addHandler(handler)
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        logging.getLogger("PySide6").setLevel(logging.WARNING)
        sys.excepthook = _exception_hook
        threading.excepthook = _thread_excepthook
        atexit.register(handler.close)
        _CONFIGURED = True
        admin = False
        try:
            if sys.platform == "win32":
                import ctypes

                admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:  # noqa: BLE001
            pass
        try:
            import getpass
            user = getpass.getuser()
        except Exception:  # noqa: BLE001
            user = "unknown"
        _LOGGER.info(
            "日志已启动：%s；pid=%s user=%s admin=%s",
            log_dir,
            __import__("os").getpid(),
            user,
            admin,
        )
        return log_dir
