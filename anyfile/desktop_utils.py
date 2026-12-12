"""AnyFile 桌面通用工具：大小/时间格式化和字幕解析。"""

from __future__ import annotations

import ctypes
import re
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF

from .config import data_dir


def human_size(size: float) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size or 0)
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024
        index += 1
    digits = 0 if value >= 100 or index == 0 else 1
    return f"{value:.{digits}f} {units[index]}"

def fmt_time(milliseconds: int) -> str:
    total = max(0, int(milliseconds // 1000))
    hours, minutes, seconds = total // 3600, (total % 3600) // 60, total % 60
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"

def _subtitle_millis(value: str) -> int:
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    if len(parts) == 2:
        hours = 0
        minutes, seconds = parts
    elif len(parts) >= 3:
        hours, minutes, seconds = parts[-3], parts[-2], parts[-1]
    else:
        return 0
    try:
        return int(float(hours) * 3600000 + float(minutes) * 60000 + float(seconds) * 1000)
    except ValueError:
        return 0

def _clean_subtitle_text(text: str) -> str:
    text = re.sub(r"\{[^}]*\}", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("\\N", "\n").replace("\\n", "\n")
    return text.strip()

def parse_subtitle_file(path: Path) -> list[tuple[int, int, str]]:
    try:
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    cues: list[tuple[int, int, str]] = []
    if path.suffix.lower() in {".ass", ".ssa"}:
        for line in raw.splitlines():
            if not line.startswith("Dialogue:"):
                continue
            parts = line.split(",", 9)
            if len(parts) != 10:
                continue
            start = _subtitle_millis(parts[1])
            end = _subtitle_millis(parts[2])
            text = _clean_subtitle_text(parts[9])
            if text and end > start:
                cues.append((start, end, text))
    else:
        for block in re.split(r"\n\s*\n", raw):
            lines = [line for line in block.splitlines() if line.strip()]
            if not lines:
                continue
            time_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
            if time_index is None:
                continue
            left, _, right = lines[time_index].partition("-->")
            start = _subtitle_millis(left)
            end = _subtitle_millis(right.split()[0] if right.split() else "")
            text = _clean_subtitle_text("\n".join(lines[time_index + 1:]))
            if text and end > start:
                cues.append((start, end, text))
    cues.sort(key=lambda cue: cue[0])
    return cues

def find_subtitle_file(video_path: str) -> Path | None:
    if not video_path:
        return None
    path = Path(video_path)
    if not path.parent.is_dir():
        return None
    candidates: list[Path] = []
    for suffix in (".srt", ".ass", ".ssa", ".vtt"):
        exact = path.with_suffix(suffix)
        if exact.is_file():
            candidates.append(exact)
        candidates.extend(sorted(path.parent.glob(f"{path.stem}.*{suffix}")))
    unique = []
    for candidate in candidates:
        if candidate not in unique and candidate.is_file():
            unique.append(candidate)
    return unique[0] if unique else None


def build_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    gradient = QLinearGradient(0, 0, 64, 64)
    gradient.setColorAt(0, QColor("#d3c7e6"))
    gradient.setColorAt(0.5, QColor("#a58fd6"))
    gradient.setColorAt(1, QColor("#8b74c0"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(2, 2, 60, 60, 4, 4)
    painter.setPen(QPen(QColor("#1a1026"), 4))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(20, 16, 24, 32, 4, 4)
    painter.drawLine(25, 26, 39, 26)
    painter.drawLine(25, 34, 35, 34)
    painter.end()
    return QIcon(pixmap)

def copy_file_to_clipboard(path: str) -> bool:
    """把文件以 CF_HDROP 放进 Windows 剪贴板，可在资源管理器里直接粘贴。"""
    if sys.platform != "win32":
        return False
    try:
        header = struct.pack("<IiiII", 20, 0, 0, 0, 1)
        payload = path.encode("utf-16-le") + b"\x00\x00"
        total = len(header) + len(payload)
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]

        handle = kernel32.GlobalAlloc(0x0042, total)
        if not handle:
            return False
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            kernel32.GlobalFree(handle)
            return False
        ctypes.memmove(pointer, header, len(header))
        ctypes.memmove(pointer + len(header), payload, len(payload))
        kernel32.GlobalUnlock(handle)

        if not user32.OpenClipboard(None):
            kernel32.GlobalFree(handle)
            return False
        user32.EmptyClipboard()
        if not user32.SetClipboardData(15, handle):
            user32.CloseClipboard()
            kernel32.GlobalFree(handle)
            return False
        user32.CloseClipboard()
        return True
    except Exception:  # noqa: BLE001
        return False


def configured_theme() -> str:
    try:
        settings = QSettings(str(data_dir() / "settings.ini"), QSettings.IniFormat)
        value = str(settings.value("ui/theme", "dark"))
    except (TypeError, ValueError, OSError):
        return "dark"
    return "light" if value == "light" else "dark"

def configured_follow_system() -> bool:
    try:
        settings = QSettings(str(data_dir() / "settings.ini"), QSettings.IniFormat)
        return bool(settings.value("ui/followSystem", True, type=bool))
    except (TypeError, ValueError, OSError):
        return True

def system_scale_factor() -> float:
    """Windows 系统 DPI 缩放，例如 125% 返回 1.25。"""
    if sys.platform != "win32":
        return 1.0
    try:
        dpi = int(ctypes.windll.user32.GetDpiForSystem())
    except Exception:  # noqa: BLE001
        try:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = int(ctypes.windll.gdi32.GetDeviceCaps(hdc, 88))
            ctypes.windll.user32.ReleaseDC(0, hdc)
        except Exception:  # noqa: BLE001
            dpi = 96
    return max(0.5, dpi / 96.0)

def configured_ui_scale() -> int:
    """读取 UI 缩放（50–200，步进 25），默认 100。"""
    try:
        settings = QSettings(str(data_dir() / "settings.ini"), QSettings.IniFormat)
        value = int(settings.value("ui/scale", 100))
    except (TypeError, ValueError, OSError):
        return 100
    value = max(50, min(200, value))
    return int(round(value / 25.0) * 25)
