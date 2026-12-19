"""AnyFile 核心：递归扫描任意文件、分类、元数据、缩略图、打开文件。"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import imageio_ffmpeg

from .config import (
    BASE_DIR,
    EXTENSIONS,
    KIND_COLORS,
    KIND_LABELS,
    KIND_TABS,
    MEDIA_KINDS,
    THUMBNAIL_KINDS,
    extension_of,
    kind_for,
    media_root_from_env,
    mime_for,
)
from .db import Database
from .pinyin import pinyin_index
from .config import data_dir, ensure_data_dir

# 本项目自身的运行时目录，即使把资源根目录指到项目根也跳过
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

logger = logging.getLogger(__name__)

from .desktop_bridge import DesktopBridge
from .windows_shell import open_folder_with_shell

PRIVATE_DIRS = {
    (BASE_DIR / "python").resolve(),
    (BASE_DIR / "static").resolve(),
    (BASE_DIR / "templates").resolve(),
    (BASE_DIR / "tools").resolve(),
}

SKIP_DIR_NAMES = {".git", ".svn", "$RECYCLE.BIN", "System Volume Information", "node_modules", "__pycache__"}
SKIP_FILE_NAMES = {"thumbs.db", "ehthumbs.db", "desktop.ini", "icon\r"}

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_LINE_RE = re.compile(r"Stream #\d+:\d+.*?Video:\s*([A-Za-z0-9_\-]+)")
_RES_RE = re.compile(r"(\d{2,5})x(\d{2,5})")

_CACHE_TTL = 15.0

_ICONS = {
    "video": '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M10 8.5v7l6-3.5z" fill="currentColor" stroke="none"/>',
    "image": '<rect x="3" y="4.5" width="18" height="15" rx="3"/><circle cx="8.5" cy="9.5" r="1.6"/><path d="M3.5 17l5-5 3.6 3.6 3.2-3.2 5.2 5.2"/>',
    "audio": '<path d="M9 17.5V6.5l10-2v11"/><circle cx="6.6" cy="17.6" r="2.6"/><circle cx="16.6" cy="15.4" r="2.6"/>',
    "document": '<path d="M6 3.5h8l4.5 4.5v12.5H6z"/><path d="M14 3.5V8h4.5"/><path d="M9 12h6M9 15.5h6"/>',
    "archive": '<path d="M3.5 7.5h17v12h-17z"/><path d="M2.5 4.5h19v3h-19z"/><path d="M10 11h4"/>',
    "code": '<path d="M9 8l-4 4 4 4"/><path d="M15 8l4 4-4 4"/><path d="M13 6l-2 12"/>',
    "other": '<path d="M6 3.5h8l4.5 4.5v12.5H6z"/><path d="M14 3.5V8h4.5"/>',
}


def placeholder_svg(kind: str, label: str, width: int = 480, height: int = 270) -> str:
    """缩略图不可用时返回的占位图（SVG），按文件类型显示图标。"""
    ext = html.escape((label or "").upper()[:10] or "FILE")
    color = KIND_COLORS.get(kind, "#a79bbd")
    icon = _ICONS.get(kind, _ICONS["other"])
    kind_text = html.escape(KIND_LABELS.get(kind, "文件"))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#1e1830"/><stop offset="1" stop-color="#0f0c16"/>'
        "</linearGradient></defs>"
        '<rect width="100%" height="100%" fill="url(#g)"/>'
        f'<g transform="translate({width / 2 - 24:.0f} {height / 2 - 46:.0f}) scale(2)" '
        f'stroke="{color}" stroke-width="1.4" fill="none" opacity="0.92" '
        f'stroke-linecap="round" stroke-linejoin="round">{icon}</g>'
        f'<text x="50%" y="{height / 2 + 46:.0f}" fill="{color}" font-size="13" '
        f'letter-spacing="3" text-anchor="middle" opacity="0.85" '
        f'font-family="Segoe UI,Microsoft YaHei,sans-serif">{ext}</text>'
        f'<text x="50%" y="{height / 2 + 70:.0f}" fill="#8d80a3" font-size="11" '
        f'letter-spacing="1" text-anchor="middle" '
        f'font-family="Segoe UI,Microsoft YaHei,sans-serif">{kind_text}</text>'
        "</svg>"
    )


def _as_float(value: Any) -> float | None:
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


def _file_time_text(value: Any, fmt: str = "%Y-%m-%d %H:%M") -> str:
    """格式化文件时间；损坏/越界的时间戳不能中断整批扫描。"""
    try:
        return time.strftime(fmt, time.localtime(float(value)))
    except (OSError, OverflowError, TypeError, ValueError):
        return ""


def _clean_launch_env() -> dict[str, str]:
    """移除 PySide6 注入的 PATH，避免 explorer / 外部程序加载错误 DLL。"""
    env = os.environ.copy()
    root = env.get("SystemRoot", r"C:\Windows")
    env["PATH"] = ";".join(
        [
            f"{root}\\System32",
            root,
            f"{root}\\System32\\Wbem",
            f"{root}\\System32\\WindowsPowerShell\\v1.0",
        ]
    )
    for key in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_SCALE_FACTOR"):
        env.pop(key, None)
    return env


_NON_ASCII_ESCAPE_RE = re.compile(r"(?:%[89A-Fa-f][0-9A-Fa-f])+")


def _explorer_target(path: Path) -> str:
    """生成 explorer.exe 使用的 file URL，行为对齐 DSH 的 path-opener。"""
    raw = os.path.abspath(os.fspath(path))
    if raw.startswith("\\\\?\\UNC\\"):
        raw = "\\\\" + raw[8:]
    elif raw.startswith("\\\\?\\"):
        raw = raw[4:]
    try:
        target = Path(raw).resolve(strict=False)
    except OSError:
        target = Path(raw)
    uri = target.as_uri()

    def decode_non_ascii(match: re.Match) -> str:
        token = match.group(0)
        try:
            return bytes(
                int(token[index + 1 : index + 3], 16)
                for index in range(0, len(token), 3)
            ).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return token

    uri = _NON_ASCII_ESCAPE_RE.sub(decode_non_ascii, uri)
    return uri.replace(",", "%2C").replace("=", "%3D")


def _windows_explorer_open(path: Path, *, select: bool = False) -> bool:
    """直接启动 explorer.exe；不经过 Shell COM，也不要求管理员权限。

    Windows Explorer 接管已有窗口时常常返回 1，因此 0 和 1 都视为成功。
    """
    args = ["explorer.exe", "/select,", _explorer_target(path)] if select else [
        "explorer.exe",
        _explorer_target(path),
    ]
    try:
        process = subprocess.Popen(
            args,
            env=_clean_launch_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        returncode = process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        logger.warning("explorer.exe 仍在运行，按已交接处理：%s", path)
        return True
    except OSError as exc:
        logger.warning("explorer.exe 启动失败：%s（%s）", path, exc)
        return False
    if returncode in (0, 1):
        return True
    logger.warning("explorer.exe 失败：%s（返回码 %s）", path, returncode)
    return False


def _windows_startfile(path: Path) -> bool:
    """兼容性备用：在 API 线程里初始化 COM 后调用 ShellExecute。"""
    initialized = False
    try:
        import ctypes

        ole32 = ctypes.windll.ole32
        initialized = ole32.CoInitialize(None) in (0, 1)
        os.startfile(str(path))  # type: ignore[attr-defined]
        return True
    except OSError as exc:
        logger.warning("os.startfile 失败：%s（%s）", path, exc)
        return False
    except Exception:  # noqa: BLE001
        logger.exception("os.startfile 异常：%s", path)
        return False
    finally:
        if initialized:
            try:
                ctypes.windll.ole32.CoUninitialize()
            except Exception:  # noqa: BLE001
                pass


def _windows_open_folder(path: Path) -> bool:
    return _windows_explorer_open(path) or _windows_startfile(path)


def _windows_reveal(path: Path) -> bool:
    """兼容性备用：通过 Shell 让已有资源管理器选中文件。"""
    ole32 = None
    initialized = False
    try:
        import ctypes
        from ctypes import wintypes

        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        initialized = ole32.CoInitialize(None) in (0, 1)
        shell32.SHParseDisplayName.argtypes = [
            wintypes.LPCWSTR,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.DWORD,
            ctypes.POINTER(wintypes.ULONG),
        ]
        shell32.SHParseDisplayName.restype = ctypes.c_long
        shell32.SHOpenFolderAndSelectItems.argtypes = [
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.DWORD,
        ]
        shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long

        folder_pidl = ctypes.c_void_p()
        file_pidl = ctypes.c_void_p()
        attrs = wintypes.ULONG()
        if shell32.SHParseDisplayName(
            str(path.parent), None, ctypes.byref(folder_pidl), 0, ctypes.byref(attrs)
        ) != 0:
            return False
        if shell32.SHParseDisplayName(
            str(path), None, ctypes.byref(file_pidl), 0, ctypes.byref(attrs)
        ) != 0:
            ole32.CoTaskMemFree(folder_pidl)
            return False
        pidls = (ctypes.c_void_p * 1)(file_pidl)
        result = shell32.SHOpenFolderAndSelectItems(folder_pidl, 1, pidls, 0)
        ole32.CoTaskMemFree(folder_pidl)
        ole32.CoTaskMemFree(file_pidl)
        if result != 0:
            logger.warning(
                "SHOpenFolderAndSelectItems 失败：0x%08X %s",
                result & 0xFFFFFFFF,
                path,
            )
        return result == 0
    except Exception:  # noqa: BLE001
        logger.exception("SHOpenFolderAndSelectItems 异常：%s", path)
        return False
    finally:
        if initialized and ole32 is not None:
            try:
                ole32.CoUninitialize()
            except Exception:  # noqa: BLE001
                pass


class Library:
    """管理多个资源目录下的文件索引。"""

    def __init__(
        self,
        root: Path | None = None,
        thumbnail_width: int = 480,
        probe_workers: int = 6,
        thumb_workers: int = 4,
        data_dir: Path | None = None,
        seed_root: bool = True,
    ):
        self.default_root = Path(root).expanduser().resolve() if root else media_root_from_env()
        self.thumbnail_width = thumbnail_width
        cache_dir = Path(data_dir).expanduser() if data_dir is not None else ensure_data_dir()
        self.data_dir = cache_dir
        self.thumbs_dir = cache_dir / "thumbs"
        self.previews_dir = cache_dir / "previews"
        self.previews_dir.mkdir(parents=True, exist_ok=True)
        self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        self.db = Database(cache_dir / "anyfile.db")
        self._basic_categories = self._load_basic_categories()
        self._basic_map = {item["key"]: item for item in self._basic_categories}
        self._roots = self._load_roots(seed=seed_root)

        self.desktop_bridge = DesktopBridge()
        self._probe_pool = ThreadPoolExecutor(max_workers=probe_workers, thread_name_prefix="probe")
        self._progress_lock = threading.Lock()
        self._scan_progress = {
            "active": False,
            "files": 0,
            "dirs": 0,
            "started": 0.0,
            "finished": 0.0,
        }
        self._thumb_pool = ThreadPoolExecutor(max_workers=thumb_workers, thread_name_prefix="thumb")

        self._lock = threading.RLock()
        self._scan_lock = threading.Lock()
        self._thumb_locks: dict[str, threading.Lock] = {}
        self._thumb_locks_guard = threading.Lock()
        self._signature_cache: dict[tuple[str, int, float], str] = {}
        self._closing = threading.Event()
        self._process_lock = threading.Lock()
        self._active_processes: set[subprocess.Popen] = set()

        self._items: list[dict] = []
        self._index: dict[str, dict] = {}
        self._scanned_at = 0.0

    # ------------------------------------------------------------------ 扫描

    @property
    def scanned_at(self) -> float:
        return self._scanned_at

    @property
    def scanned_at_text(self) -> str:
        if not self._scanned_at:
            return ""
        return _file_time_text(self._scanned_at, "%Y-%m-%d %H:%M:%S")

    @property
    def root(self) -> Path:
        """兼容旧接口：返回第一个可见资源目录。"""
        visible = self.db.root_paths(include_hidden=False)
        if visible:
            return Path(visible[0])
        return Path(self._roots[0]) if self._roots else self.default_root

    BASIC_BASES = ("video", "image", "audio", "document", "archive", "code", "other")

    def _default_basic_categories(self) -> list[dict]:
        categories = []
        for key in ("video", "image", "audio", "document", "archive", "code"):
            categories.append(
                {
                    "key": key,
                    "name": KIND_LABELS.get(key, key),
                    "extensions": sorted(
                        {str(value).lower().lstrip(".") for value in EXTENSIONS.get(key, set())}
                    ),
                    "base": key,
                    "builtin": True,
                }
            )
        categories.append(
            {
                "key": "other",
                "name": KIND_LABELS.get("other", "其他"),
                "extensions": [],
                "base": "other",
                "builtin": True,
            }
        )
        return categories

    def _load_basic_categories(self) -> list[dict]:
        categories = self._default_basic_categories()
        raw = self.db.get_setting("basic_categories")
        if raw:
            try:
                saved = json.loads(raw)
            except ValueError:
                saved = None
            if isinstance(saved, list):
                categories = self._normalize_categories(saved)
        else:
            # 兼容早期的 basic_labels / basic_extensions 设置
            try:
                labels = json.loads(self.db.get_setting("basic_labels") or "{}")
            except ValueError:
                labels = {}
            try:
                extensions = json.loads(self.db.get_setting("basic_extensions") or "{}")
            except ValueError:
                extensions = {}
            if isinstance(labels, dict):
                for category in categories:
                    value = labels.get(category["key"])
                    if isinstance(value, str) and value.strip():
                        category["name"] = value.strip()
            if isinstance(extensions, dict):
                for category in categories:
                    values = extensions.get(category["key"])
                    if isinstance(values, list):
                        category["extensions"] = sorted(
                            {str(value).lower().lstrip(".") for value in values if str(value).strip()}
                        )
        return categories

    def _normalize_categories(self, entries: list) -> list[dict]:
        defaults = {item["key"]: item for item in self._default_basic_categories()}
        categories: list[dict] = []
        seen: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("key") or "").strip()
            if not key or key in seen:
                continue
            base = str(entry.get("base") or "document").strip()
            if base not in self.BASIC_BASES:
                base = "document"
            name = str(entry.get("name") or "").strip() or key
            values = entry.get("extensions")
            extensions = []
            if isinstance(values, list):
                extensions = sorted(
                    {str(value).strip().lower().lstrip(".") for value in values if str(value).strip()}
                )
            builtin = bool(entry.get("builtin")) or key in defaults
            categories.append(
                {
                    "key": key,
                    "name": name,
                    "extensions": extensions,
                    "base": base,
                    "builtin": builtin,
                    "hidden": bool(entry.get("hidden")),
                }
            )
            seen.add(key)
        if "other" not in seen:
            categories.append(defaults["other"])
        return categories

    def kind_for(self, ext: str) -> str:
        ext = ext.lower().lstrip(".")
        for category in self._basic_categories:
            if category["base"] != "other" and ext in category["extensions"]:
                return category["key"]
        return "other"

    def basic_categories_payload(self) -> list[dict]:
        return [
            {
                "key": category["key"],
                "name": category["name"],
                "extensions": sorted(category["extensions"]),
                "base": category["base"],
                "builtin": category["builtin"],
                "hidden": bool(category.get("hidden")),
            }
            for category in self._basic_categories
        ]

    def update_basic_categories(self, entries: list) -> list[dict]:
        self._basic_categories = self._normalize_categories(entries)
        self._basic_map = {item["key"]: item for item in self._basic_categories}
        self.invalidate()
        self.db.set_setting(
            "basic_categories",
            json.dumps(self._basic_categories, ensure_ascii=False),
        )
        self.db.bump_revision()
        return self.basic_categories_payload()

    def default_apps(self) -> dict[str, str]:
        raw = self.db.get_setting("default_apps")
        if not raw:
            return {}
        try:
            loaded = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        if not isinstance(loaded, dict):
            return {}
        valid = {category["key"] for category in self._basic_categories}
        return {
            str(key): str(value)
            for key, value in loaded.items()
            if key in valid and value
        }

    def set_default_apps(self, apps: dict) -> dict[str, str]:
        valid = {category["key"] for category in self._basic_categories}
        cleaned: dict[str, str] = {}
        if isinstance(apps, dict):
            for key, value in apps.items():
                if key not in valid:
                    continue
                path = str(value or "").strip()
                if path:
                    cleaned[str(key)] = path
        self.db.set_setting("default_apps", json.dumps(cleaned, ensure_ascii=False))
        return cleaned

    def extensions_payload(self) -> dict[str, list[str]]:
        return {
            category["key"]: sorted(category["extensions"]) for category in self._basic_categories
        }

    def update_extensions(self, overrides: dict) -> dict[str, list[str]]:
        categories = [dict(category) for category in self._basic_categories]
        for category in categories:
            values = overrides.get(category["key"])
            if isinstance(values, list):
                category["extensions"] = sorted(
                    {str(value).strip().lower().lstrip(".") for value in values if str(value).strip()}
                )
        self.update_basic_categories(categories)
        return self.extensions_payload()

    def update_basic_labels(self, overrides: dict) -> dict[str, str]:
        categories = [dict(category) for category in self._basic_categories]
        for category in categories:
            value = overrides.get(category["key"])
            if isinstance(value, str) and value.strip():
                category["name"] = value.strip()
        self.update_basic_categories(categories)
        return {category["key"]: category["name"] for category in self._basic_categories}

    def _load_roots(self, seed: bool = True) -> list[str]:
        paths = self.db.root_paths()
        initialized = self.db.get_setting("roots_initialized") == "1"
        if not paths and seed and not initialized:
            try:
                self.default_root.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            self.db.add_root(str(self.default_root))
            paths = [str(self.default_root)]
        if not initialized:
            self.db.set_setting("roots_initialized", "1")
        return paths

    def ensure_root(self) -> Path:
        """首次启动时保证至少有一个可用的资源目录。"""
        self._roots = self._load_roots()
        return self.root

    @staticmethod
    def normalize_root_filter(value) -> dict:
        """标准化目录过滤规则：目前支持 include_ext（不带点的扩展名列表）。"""
        if isinstance(value, str):
            try:
                value = json.loads(value or "{}")
            except (TypeError, ValueError):
                value = {}
        if not isinstance(value, dict):
            return {}
        raw = value.get("include_ext", value.get("extensions", []))
        if isinstance(raw, str):
            parts = raw.split(",")
        elif isinstance(raw, list):
            parts = [str(part) for part in raw]
        else:
            parts = []
        extensions = []
        for part in parts:
            ext = part.strip().lower().lstrip(".")
            if ext and ext not in extensions:
                extensions.append(ext)
        return {"include_ext": extensions} if extensions else {}

    def roots_payload(self) -> list[dict]:
        result = []
        for row in self.db.roots():
            path = Path(row["path"])
            result.append({
                "id": row["id"],
                "path": row["path"],
                "name": path.name or row["path"],
                "exists": path.is_dir(),
                "hidden": bool(row.get("hidden")),
                "filter": self.normalize_root_filter(row.get("filter")),
                "dedupe": bool(row.get("dedupe")),
            })
        return result

    def set_root_hidden(self, root_id: int, hidden: bool) -> bool:
        if not self.db.set_root_hidden(root_id, hidden):
            return False
        self._roots = self.db.root_paths()
        self.invalidate()
        return True

    def set_root_filter(self, root_id: int, value) -> bool:
        normalized = self.normalize_root_filter(value)
        if not self.db.set_root_filter(root_id, json.dumps(normalized, ensure_ascii=False)):
            return False
        self.invalidate()
        return True

    def set_root_dedupe(self, root_id: int, dedupe: bool) -> bool:
        if not self.db.set_root_dedupe(root_id, dedupe):
            return False
        self.invalidate()
        return True

    def add_root(self, path: Path, filter_value=None, dedupe: bool = False) -> dict:
        resolved = Path(path).expanduser().resolve()
        normalized = self.normalize_root_filter(filter_value)
        root_id = self.db.add_root(
            str(resolved), json.dumps(normalized, ensure_ascii=False), dedupe
        )
        if normalized:
            self.db.set_root_filter(root_id, json.dumps(normalized, ensure_ascii=False))
        if dedupe:
            self.db.set_root_dedupe(root_id, True)
        self.db.set_setting("roots_initialized", "1")
        self._roots = self.db.root_paths()
        self.invalidate()
        return {"ok": True, "path": str(resolved)}

    def remove_root(self, root_id: int) -> bool:
        removed = self.db.remove_root(root_id)
        if removed is None:
            return False
        self.db.set_setting("roots_initialized", "1")
        self._roots = self._load_roots(seed=False)
        self.invalidate()
        return True

    def scan_progress(self) -> dict:
        with self._progress_lock:
            progress = dict(self._scan_progress)
        if not progress.get("active"):
            progress["percent"] = 100 if progress.get("finished") else 0
            return progress
        if progress.get("phase") == "counting":
            progress["percent"] = 0
            return progress
        total_files = int(progress.get("total_files") or 0)
        done_files = int(progress.get("files") or 0)
        if total_files > 0:
            progress["percent"] = max(0, min(99, int(done_files * 100 / total_files)))
            return progress
        total_dirs = int(progress.get("total_dirs") or 0)
        done_dirs = int(progress.get("dirs") or 0)
        if total_dirs > 0:
            progress["percent"] = max(0, min(99, int(done_dirs * 100 / total_dirs)))
        else:
            progress["percent"] = 0
        return progress

    def _progress_update(self, *, dirs: int = 0, files: int = 0) -> None:
        with self._progress_lock:
            if dirs:
                self._scan_progress["dirs"] += dirs
            if files:
                self._scan_progress["files"] += files

    def invalidate(self) -> None:
        """让下一次扫描失效，但不阻塞当前请求。"""
        with self._lock:
            self._scanned_at = 0.0
            self._items = []

    def scan(self, force: bool = False) -> list[dict]:
        """递归扫描所有资源目录，返回按目录、文件名排序的条目列表。"""
        with self._scan_lock:
            if not force and self._items and (time.time() - self._scanned_at) < _CACHE_TTL:
                return list(self._items)

            with self._progress_lock:
                self._scan_progress = {
                    "active": True,
                    "files": 0,
                    "dirs": 0,
                    "total_files": 0,
                    "total_dirs": 0,
                    "phase": "counting",
                    "percent": 0,
                    "started": time.time(),
                    "finished": 0.0,
                }
            try:
                return self._scan_locked(force)
            finally:
                with self._progress_lock:
                    self._scan_progress["active"] = False
                    self._scan_progress["phase"] = "done"
                    self._scan_progress["percent"] = 100
                    self._scan_progress["finished"] = time.time()

    def _scan_locked(self, force: bool) -> list[dict]:
            if force:
                self._roots = self.db.root_paths() or self._roots
            with self._progress_lock:
                self._scan_progress["phase"] = "counting"
            root_filters = self._root_filters()
            total_files, total_dirs = self._count_scan_targets(root_filters)
            with self._progress_lock:
                self._scan_progress["total_files"] = total_files
                self._scan_progress["total_dirs"] = total_dirs
                self._scan_progress["phase"] = "scanning"
            items = self._walk(root_filters=root_filters)
            with self._progress_lock:
                self._scan_progress["phase"] = "saving"
            items = self._dedupe_items(items)
            # 先取旧索引快照，再同步：新文件不会带着空元数据被误判为“已缓存”
            cached_map = self.db.meta_map()
            hidden_roots = {
                row["path"] for row in self.db.roots() if row.get("hidden")
            }
            self.db.sync(items, keep_roots=hidden_roots)
            with self._progress_lock:
                self._scan_progress["phase"] = "metadata"
            self._attach_metadata(items, cached_map)
            self._apply_aliases(items)
            self._apply_notes(items)

            with self._lock:
                self._items = items
                self._index = {item["id"]: item for item in items}
                self._scanned_at = time.time()

            self.db.bump_revision()
            return list(items)

    def _root_filters(self) -> dict[str, set[str]]:
        filters: dict[str, set[str]] = {}
        for row in self.db.roots():
            normalized = self.normalize_root_filter(row.get("filter"))
            extensions = set(normalized.get("include_ext") or [])
            if extensions:
                filters[str(row["path"])] = extensions
        return filters

    def _count_scan_targets(
        self, root_filters: dict[str, set[str]]
    ) -> tuple[int, int]:
        """统计本轮扫描目标数；只做目录枚举，用于进度条。"""
        seen_dirs: set[str] = set()
        seen_files: set[str] = set()
        total_files = 0
        total_dirs = 0
        for root_str in self.db.root_paths(include_hidden=False):
            root_path = Path(root_str)
            if not root_path.is_dir():
                continue
            try:
                root_key = str(root_path.resolve()).lower()
            except OSError:
                root_key = str(root_path).lower()
            if root_key in seen_dirs:
                continue
            seen_dirs.add(root_key)
            stack: list[tuple[str, Path]] = [(root_str, root_path)]
            while stack:
                current_root, directory = stack.pop()
                total_dirs += 1
                try:
                    entries = list(os.scandir(directory))
                except OSError:
                    continue
                allowed_ext = root_filters.get(current_root)
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            child = Path(entry.path)
                            if not self._enter_dir(child):
                                continue
                            try:
                                key = str(child.resolve()).lower()
                            except OSError:
                                continue
                            if key in seen_dirs:
                                continue
                            seen_dirs.add(key)
                            stack.append((current_root, child))
                        elif entry.is_file(follow_symlinks=True):
                            if self._skip_file(entry.name):
                                continue
                            if (
                                allowed_ext
                                and extension_of(entry.name).lstrip(".")
                                not in allowed_ext
                            ):
                                continue
                            file_path = Path(entry.path)
                            try:
                                file_key = str(file_path.resolve()).lower()
                            except OSError:
                                continue
                            if file_key in seen_files:
                                continue
                            seen_files.add(file_key)
                            total_files += 1
                    except OSError:
                        continue
        return total_files, total_dirs

    def _walk(
        self, root_filters: dict[str, set[str]] | None = None
    ) -> list[dict]:
        items: list[dict] = []
        seen_files: set[str] = set()
        seen_dirs: set[str] = set()
        lock = threading.Lock()
        condition = threading.Condition()
        pending = [0]
        tasks: queue.Queue = queue.Queue()

        def enqueue(task) -> None:
            with condition:
                pending[0] += 1
            tasks.put(task)

        def process_dir(root: str, directory: Path) -> None:
            self._progress_update(dirs=1)
            try:
                entries = list(os.scandir(directory))
            except OSError:
                return
            files: list[Path] = []
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        child = Path(entry.path)
                        if not self._enter_dir(child):
                            continue
                        key = str(child.resolve()).lower()
                        with lock:
                            if key in seen_dirs:
                                continue
                            seen_dirs.add(key)
                        enqueue(("dir", (root, child)))
                    elif entry.is_file(follow_symlinks=True):
                        if not self._skip_file(entry.name):
                            files.append(Path(entry.path))
                except OSError:
                    continue
            chunk_size = 128
            for offset in range(0, len(files), chunk_size):
                enqueue(("files", (root, files[offset:offset + chunk_size])))

        def process_files(root: str, paths: list[Path]) -> None:
            root_path = Path(root)
            local: list[dict] = []
            allowed_ext = root_filters.get(root)
            for path in paths:
                if allowed_ext and extension_of(path.name).lstrip(".") not in allowed_ext:
                    continue
                try:
                    stat = path.stat()
                    key = str(path.resolve()).lower()
                except OSError:
                    continue
                with lock:
                    if key in seen_files:
                        continue
                    seen_files.add(key)

                rel = path.relative_to(root_path).as_posix()
                folder = path.parent.relative_to(root_path).as_posix()
                ext = extension_of(path.name)
                category_key = self.kind_for(ext)
                category = self._basic_map.get(category_key) or self._basic_map.get("other") or {}
                base = category.get("base", "other")
                pinyin, pinyin_abbr = pinyin_index(f"{path.stem} {folder}")
                mtime = stat.st_mtime
                ctime = stat.st_ctime
                vid = hashlib.sha1(f"{root}|{rel}".encode("utf-8")).hexdigest()[:12]

                item = {
                    "id": vid,
                    "root": root,
                    "root_name": root_path.name or root,
                    "name": path.name,
                    "rel": rel,
                    "folder": folder,
                    "ext": ext.lstrip("."),
                    "category": category_key,
                    "kind": base,
                    "kind_label": category.get("name", "其他"),
                    "size": stat.st_size,
                    "mtime": mtime,
                    "mtime_text": _file_time_text(mtime),
                    "ctime": ctime,
                    "ctime_text": _file_time_text(ctime),
                    "mime": mime_for(ext),
                    "pinyin": pinyin,
                    "pinyin_abbr": pinyin_abbr,
                    "thumb": None,
                    "stream": None,
                    "raw": f"/api/raw/{vid}",
                    "path": str(path),
                }
                if base in THUMBNAIL_KINDS:
                    item["thumb"] = f"/api/raw/{vid}" if ext == ".svg" else f"/api/thumb/{vid}?v={int(mtime)}"
                if base == "image":
                    if ext in {".svg", ".gif"}:
                        item["preview"] = f"/api/raw/{vid}"
                    else:
                        item["preview"] = f"/api/preview/{vid}?v={int(mtime)}"
                if base in {"video", "audio"}:
                    item["stream"] = f"/api/stream/{vid}"
                local.append(item)

            if local:
                with lock:
                    items.extend(local)
                self._progress_update(files=len(local))

        def worker() -> None:
            while True:
                task = tasks.get()
                try:
                    if task is None:
                        return
                    operation, payload = task
                    try:
                        if operation == "dir":
                            process_dir(*payload)
                        else:
                            root, paths = payload
                            for path in paths:
                                try:
                                    process_files(root, [path])
                                except Exception as exc:  # noqa: BLE001
                                    logger.warning("跳过无法索引的文件 %s：%s", path, exc)
                    except Exception:  # noqa: BLE001
                        logger.exception("扫描任务异常：%s", operation)
                finally:
                    tasks.task_done()
                    if task is not None:
                        with condition:
                            pending[0] -= 1
                            if pending[0] == 0:
                                condition.notify_all()

        if root_filters is None:
            root_filters = self._root_filters()

        worker_count = max(4, min(16, (os.cpu_count() or 4) * 2))
        threads = [threading.Thread(target=worker, daemon=True) for _ in range(worker_count)]
        for thread in threads:
            thread.start()

        for root_str in self.db.root_paths(include_hidden=False):
            root_path = Path(root_str)
            if not root_path.is_dir():
                continue
            try:
                key = str(root_path.resolve()).lower()
            except OSError:
                key = str(root_path).lower()
            with lock:
                if key in seen_dirs:
                    continue
                seen_dirs.add(key)
            enqueue(("dir", (root_str, root_path)))

        with condition:
            while pending[0] > 0:
                condition.wait(timeout=0.2)

        for _ in threads:
            tasks.put(None)
        for thread in threads:
            thread.join(timeout=5)

        items.sort(key=lambda it: (it["folder"].lower(), it["name"].lower()))
        return items

    def _content_signature(self, item: dict, full: bool = False) -> str | None:
        path = Path(item["path"])
        size = int(item.get("size") or 0)
        mtime = float(item.get("mtime") or 0)
        key = (str(path), size, mtime, full)
        cached = self._signature_cache.get(key)
        if cached:
            return cached
        digest = hashlib.sha1()
        digest.update(str(size).encode("ascii"))
        try:
            with path.open("rb") as handle:
                if full or size <= 16 * 1024 * 1024:
                    while True:
                        chunk = handle.read(1024 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
                else:
                    digest.update(handle.read(1024 * 1024))
                    handle.seek(max(0, size - 1024 * 1024))
                    digest.update(handle.read(1024 * 1024))
        except OSError:
            return None
        signature = digest.hexdigest()
        self._signature_cache[key] = signature
        return signature

    def _dedupe_items(self, items: list[dict]) -> list[dict]:
        dedupe_roots = {
            str(row["path"]) for row in self.db.roots() if row.get("dedupe")
        }
        if not dedupe_roots:
            return items
        by_size: dict[int, list[dict]] = {}
        for item in items:
            by_size.setdefault(int(item.get("size") or 0), []).append(item)
        drop_ids: set[str] = set()
        for group in by_size.values():
            if len(group) < 2:
                continue
            if not any(item.get("root") in dedupe_roots for item in group):
                continue
            by_signature: dict[str, list[dict]] = {}
            for item in group:
                signature = self._content_signature(item)
                if signature is not None:
                    by_signature.setdefault(signature, []).append(item)
            for candidates in by_signature.values():
                if len(candidates) < 2:
                    continue
                groups = [candidates]
                # 大文件的头尾签名只用于找候选；候选内部再算完整哈希，避免中间内容不同被误删索引。
                if int(candidates[0].get("size") or 0) > 16 * 1024 * 1024:
                    by_full: dict[str, list[dict]] = {}
                    for item in candidates:
                        signature = self._content_signature(item, full=True)
                        if signature is not None:
                            by_full.setdefault(signature, []).append(item)
                    groups = [group for group in by_full.values() if len(group) >= 2]
                for members in groups:
                    dedupe_members = [item for item in members if item.get("root") in dedupe_roots]
                    if not dedupe_members:
                        continue
                    other_members = [item for item in members if item.get("root") not in dedupe_roots]
                    if other_members:
                        # 非去重目录保留原索引，去重目录的副本全部让位
                        drop_ids.update(item["id"] for item in dedupe_members)
                    else:
                        # 全是去重目录时保留一份
                        drop_ids.update(item["id"] for item in dedupe_members[1:])
        if not drop_ids:
            return items
        return [item for item in items if item["id"] not in drop_ids]

    def _enter_dir(self, path: Path) -> bool:
        name = path.name
        if name.startswith(".") or name in SKIP_DIR_NAMES:
            return False
        try:
            resolved = path.resolve()
            if resolved in PRIVATE_DIRS:
                return False
            try:
                if resolved == data_dir() or resolved.is_relative_to(data_dir()):
                    return False
            except (OSError, ValueError):
                pass
        except OSError:
            return False
        return True

    @staticmethod
    def _skip_file(name: str) -> bool:
        lowered = name.lower()
        if lowered.startswith((".", "~$")):
            return True
        return lowered in SKIP_FILE_NAMES

    # -------------------------------------------------------------- 元数据

    def _attach_metadata(self, items: list[dict], cached_map: dict[str, dict]) -> None:
        pending: list[dict] = []
        for item in items:
            if item["kind"] not in MEDIA_KINDS:
                continue
            cached = cached_map.get(item["id"])
            if (
                cached
                and cached.get("probed")
                and cached.get("size") == item["size"]
                and _as_float(cached.get("mtime")) == _as_float(item["mtime"])
            ):
                self._apply_meta(item, cached)
            else:
                pending.append(item)

        if pending:
            list(self._probe_pool.map(self._probe_and_store, pending))

    @staticmethod
    def _apply_meta(item: dict, meta: dict) -> None:
        item["duration"] = _as_float(meta.get("duration"))
        item["width"] = meta.get("width") or None
        item["height"] = meta.get("height") or None
        item["vcodec"] = meta.get("vcodec") or None

    def _probe_and_store(self, item: dict) -> None:
        meta = self._probe(item["path"])
        if self._closing.is_set():
            return
        duration = _as_float(meta.get("duration")) if item["kind"] in {"video", "audio"} else None
        item["duration"] = duration
        item["width"] = meta.get("width") or None
        item["height"] = meta.get("height") or None
        item["vcodec"] = meta.get("vcodec") or None
        self.db.set_meta(item["id"], item["duration"], item["width"], item["height"], item["vcodec"])

    def _run_child(
        self,
        cmd: list[str],
        *,
        timeout: float,
        text: bool = False,
        encoding: str | None = None,
        errors: str | None = None,
    ):
        """运行可被关闭流程取消的子进程，并在 Library.close 中强制结束。"""
        with self._process_lock:
            if self._closing.is_set():
                raise OSError("AnyFile 正在关闭")
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=text,
                encoding=encoding,
                errors=errors,
                creationflags=_NO_WINDOW,
            )
            self._active_processes.add(proc)
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            return proc.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                stdout, stderr = proc.communicate(timeout=2)
            except (OSError, subprocess.SubprocessError):
                empty = "" if text else b""
                stdout, stderr = empty, empty
            return -1, stdout, stderr
        finally:
            with self._process_lock:
                self._active_processes.discard(proc)

    def _probe(self, path: str) -> dict:
        """用 ffmpeg 读取时长 / 分辨率 / 编码（无需 ffprobe）。"""
        cmd = [self.ffmpeg, "-hide_banner", "-nostdin", "-i", str(path)]
        try:
            _, _, stderr = self._run_child(
                cmd,
                timeout=25,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except (OSError, subprocess.SubprocessError):
            return {}

        output = stderr or ""
        meta: dict[str, Any] = {}

        match = _DURATION_RE.search(output)
        if match:
            hours, minutes, seconds = match.groups()
            meta["duration"] = round(int(hours) * 3600 + int(minutes) * 60 + float(seconds), 3)

        for line in output.splitlines():
            if "Video:" not in line or "Stream #" not in line:
                continue
            codec_match = _VIDEO_LINE_RE.search(line)
            if codec_match:
                meta["vcodec"] = codec_match.group(1)
            res_match = _RES_RE.search(line)
            if res_match:
                meta["width"] = int(res_match.group(1))
                meta["height"] = int(res_match.group(2))
            break
        return meta

    # ------------------------------------------------------------ 条目查询

    def get(self, file_id: str) -> dict | None:
        with self._lock:
            item = self._index.get(file_id)
        if item:
            return item
        with self._lock:
            empty = not self._index
        if empty:
            self.scan()
            with self._lock:
                return self._index.get(file_id)
        return None

    # ------------------------------------------------------------ 缩略图

    def thumb_path(self, item: dict) -> Path:
        return self.thumbs_dir / f'{item["id"]}_{int(item["mtime"])}.jpg'

    def preview_path(self, item: dict) -> Path:
        return self.previews_dir / f'{item["id"]}_{int(item["mtime"])}.jpg'

    def ensure_preview(self, item: dict) -> Path | None:
        if item.get("kind") != "image":
            return None
        source = Path(item["path"])
        if not source.is_file():
            return None
        if source.suffix.lower() in {".svg", ".gif"}:
            return None
        target = self.preview_path(item)
        if target.is_file() and target.stat().st_size > 0:
            return target
        lock = self._thumb_lock(f'preview:{item["id"]}')
        with lock:
            if target.is_file() and target.stat().st_size > 0:
                return target
            tmp = target.with_suffix(".tmp.jpg")
            try:
                self._run_child(
                    [
                        self.ffmpeg,
                        "-y",
                        "-i",
                        str(source),
                        "-vf",
                        "scale='min(1600,iw)':-2:flags=lanczos",
                        "-frames:v",
                        "1",
                        "-q:v",
                        "3",
                        str(tmp),
                    ],
                    timeout=30,
                )
                if tmp.is_file() and tmp.stat().st_size > 0:
                    tmp.replace(target)
                    return target
            except (OSError, subprocess.SubprocessError):
                pass
            finally:
                try:
                    if tmp.exists():
                        tmp.unlink()
                except OSError:
                    pass
        return None

    def _thumb_lock(self, key: str) -> threading.Lock:
        with self._thumb_locks_guard:
            lock = self._thumb_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._thumb_locks[key] = lock
            return lock

    def _apply_aliases(self, items: list[dict]) -> None:
        aliases = self.db.alias_map()
        if not aliases:
            return
        for item in items:
            alias = aliases.get(item["id"])
            if not alias:
                continue
            item["original_name"] = item["name"]
            item["name"] = alias
            full, abbr = pinyin_index(alias)
            item["pinyin"] = full + (item.get("pinyin") or "")
            item["pinyin_abbr"] = abbr + (item.get("pinyin_abbr") or "")

    def _apply_notes(self, items: list[dict]) -> None:
        notes = self.db.note_map()
        if not notes:
            return
        for item in items:
            note = notes.get(item["id"])
            if note:
                item["note"] = note

    def set_note(self, file_id: str, note: str) -> str:
        text = str(note or "").strip()
        if text:
            self.db.set_note(file_id, text)
        else:
            self.db.remove_note(file_id)
        with self._lock:
            item = self._index.get(file_id)
            if item is not None:
                if text:
                    item["note"] = text
                else:
                    item.pop("note", None)
        return text

    def ensure_thumbnail(self, item: dict) -> Path | None:
        """返回缩略图路径；缓存命中直接复用，否则用 ffmpeg 生成 16:9 裁切图。"""
        if item.get("kind") not in THUMBNAIL_KINDS:
            return None

        out = self.thumb_path(item)
        if out.is_file() and out.stat().st_size > 0:
            return out

        with self._thumb_lock(item["id"]):
            if out.is_file() and out.stat().st_size > 0:
                return out

            self.thumbs_dir.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".tmp.jpg")
            is_video = item.get("kind") == "video"
            duration = item.get("duration") or 0
            timestamp = min(max(duration * 0.1, 0.5), 8.0) if duration else 1.0

            ok = self._run_ffmpeg_thumb(item["path"], tmp, is_video, timestamp)
            if not ok and is_video and timestamp > 0.05:
                ok = self._run_ffmpeg_thumb(item["path"], tmp, is_video, 0.0)

            if not ok:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                return None

            try:
                os.replace(tmp, out)
            except OSError:
                return None

            self._drop_stale_thumbs(item["id"], out.name)
            return out

    def _run_ffmpeg_thumb(self, source: str, target: Path, is_video: bool, timestamp: float) -> bool:
        width, height = self.thumbnail_width, int(self.thumbnail_width * 9 / 16)
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
        if is_video:
            cmd += ["-ss", f"{max(timestamp, 0):.3f}"]
        cmd += ["-i", str(source), "-map", "0:v:0", "-frames:v", "1", "-an", "-sn"]
        cmd += [
            "-vf",
            f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1",
            "-q:v", "4", "-y", str(target),
        ]
        try:
            self._run_child(cmd, timeout=45)
        except (OSError, subprocess.SubprocessError):
            return False
        try:
            return target.is_file() and target.stat().st_size > 0
        except OSError:
            return False

    def _drop_stale_thumbs(self, file_id: str, keep_name: str) -> None:
        try:
            for old in self.thumbs_dir.glob(f"{file_id}_*.jpg"):
                if old.name != keep_name:
                    old.unlink(missing_ok=True)
        except OSError:
            pass

    # ------------------------------------------------------------ 系统操作

    @staticmethod
    def delete_file(path: Path) -> bool:
        """删除文件：Windows 优先放进回收站，其他平台直接删除。"""
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                class SHFILEOPSTRUCTW(ctypes.Structure):
                    _fields_ = [
                        ("hwnd", wintypes.HWND),
                        ("wFunc", wintypes.UINT),
                        ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR),
                        ("fFlags", ctypes.c_ushort),
                        ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p),
                        ("lpszProgressTitle", wintypes.LPCWSTR),
                    ]

                operation = SHFILEOPSTRUCTW()
                operation.hwnd = None
                operation.wFunc = 3  # FO_DELETE
                operation.pFrom = str(path) + "\0"
                operation.pTo = None
                operation.fFlags = 0x40 | 0x10 | 0x4  # ALLOWUNDO | NOCONFIRMATION | SILENT
                result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
                if result == 0 and not operation.fAnyOperationsAborted:
                    return True
            except OSError:
                pass
            return False

        try:
            path.unlink()
            return True
        except OSError:
            return False

    @staticmethod
    def open_file(path: Path, app_path: str | None = None) -> bool:
        if app_path:
            try:
                executable = Path(os.path.expandvars(app_path)).expanduser()
                if sys.platform == "darwin" and executable.suffix == ".app":
                    subprocess.Popen(["open", "-a", str(executable), str(path)])
                    return True
                if executable.is_file():
                    subprocess.Popen(
                        [str(executable), str(path)],
                        env=_clean_launch_env(),
                        cwd=str(path.parent),
                        creationflags=_NO_WINDOW,
                    )
                    return True
            except OSError:
                pass
        try:
            if sys.platform == "win32":
                if _windows_explorer_open(path):
                    return True
                return _windows_startfile(path)
            if sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
            return True
        except OSError:
            return False

    @staticmethod
    def reveal(path: Path) -> bool:
        if sys.platform == "win32":
            logger.info("尝试通过 explorer.exe 定位：%s", path)
            if _windows_explorer_open(path, select=True):
                logger.info("explorer.exe /select 成功：%s", path)
                return True
            # 兼容旧环境：再尝试 Shell COM 和 ShellExecute 备用路径。
            if _windows_reveal(path):
                logger.info("SHOpenFolderAndSelectItems 成功：%s", path)
                return True
            if open_folder_with_shell(path.parent):
                logger.info("Shell.Application 打开目录成功：%s", path.parent)
                return True
            opened = _windows_open_folder(path.parent)
            if opened:
                logger.info("打开父目录成功：%s", path.parent)
                return True
            logger.warning("打开文件夹最终失败：%s", path)
            return False
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path.parent)])
            return True
        except OSError:
            return False

    @staticmethod
    def open_folder(path: Path) -> bool:
        try:
            if sys.platform == "win32":
                if _windows_explorer_open(path):
                    return True
                return _windows_startfile(path)
            if sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
            return True
        except OSError:
            return False

    def close(self) -> None:
        """结束媒体探测子进程和线程池，关闭数据库；切换空间/退出时调用。"""
        closing = getattr(self, "_closing", None)
        if closing is not None:
            closing.set()
        process_lock = getattr(self, "_process_lock", None)
        active_processes = getattr(self, "_active_processes", set())
        if process_lock is not None:
            with process_lock:
                processes = list(active_processes)
        else:
            processes = list(active_processes)
        for proc in processes:
            try:
                if proc.poll() is None:
                    proc.kill()
            except OSError:
                pass
        for pool_name in ("_probe_pool", "_thumb_pool"):
            pool = getattr(self, pool_name, None)
            if pool is None:
                continue
            try:
                pool.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                pool.shutdown(wait=False)
        try:
            self.db.close()
        except Exception:  # noqa: BLE001
            pass


def tabs_payload() -> list[dict]:
    return [dict(tab) for tab in KIND_TABS]
