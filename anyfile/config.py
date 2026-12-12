"""AnyFile 配置：路径、文件分类、MIME 映射。"""

from __future__ import annotations

import mimetypes
import os
import shutil
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MEDIA_ROOT = BASE_DIR / "资源文件夹"

# 所有用户数据（数据库、缩略图、界面状态、WebEngine 缓存）都放在 ~/.any-file
PREFERRED_DATA_DIR = Path.home() / ".any-file"
LOCAL_DATA_DIR = (
    Path(os.environ["LOCALAPPDATA"]) / "AnyFile" if os.environ.get("LOCALAPPDATA") else None
)
LEGACY_DATA_DIR = BASE_DIR / "data"
_data_dir: Path | None = None

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8848

# 文件分类：视频、图片、音频、文档、压缩包、代码、其他
EXTENSIONS: dict[str, set[str]] = {
    "video": {
        ".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".flv",
        ".mpg", ".mpeg", ".ts", ".m2ts", ".mts", ".3gp", ".ogv", ".rmvb",
        ".rm", ".asf", ".vob", ".divx",
    },
    "image": {
        ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff",
        ".ico", ".avif", ".heic", ".heif", ".svg", ".psd",
    },
    "audio": {
        ".mp3", ".flac", ".wav", ".aac", ".ogg", ".oga", ".m4a", ".wma",
        ".opus", ".ape", ".aiff", ".aif", ".mid", ".midi", ".amr",
    },
    "document": {
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt",
        ".md", ".markdown", ".rtf", ".csv", ".epub", ".mobi", ".odt", ".ods",
        ".odp", ".pages", ".numbers", ".key",
    },
    "archive": {
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".cab",
        ".tgz", ".zst",
    },
    "code": {
        ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css",
        ".scss", ".json", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg",
        ".c", ".h", ".cpp", ".hpp", ".cs", ".java", ".go", ".rs", ".php",
        ".rb", ".sh", ".bat", ".ps1", ".sql", ".lua", ".vue", ".kt", ".swift",
    },
}

KIND_LABELS = {
    "video": "视频",
    "image": "图片",
    "audio": "音频",
    "document": "文档",
    "archive": "压缩包",
    "code": "代码",
    "other": "其他",
}

# 前端模式标签（“其他”合并压缩包 / 代码 / 未知类型）
KIND_TABS = [
    {"key": "all", "label": "全部"},
    {"key": "video", "label": "视频"},
    {"key": "image", "label": "图片"},
    {"key": "audio", "label": "音频"},
    {"key": "document", "label": "文档"},
    {"key": "other", "label": "其他"},
]

# 这些类型可以用 ffmpeg 生成缩略图 / 读取时长与分辨率
MEDIA_KINDS = {"video", "image", "audio"}
THUMBNAIL_KINDS = {"video", "image"}

MIME_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/x-m4v",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".avi": "video/x-msvideo",
    ".wmv": "video/x-ms-wmv",
    ".flv": "video/x-flv",
    ".mpg": "video/mpeg",
    ".mpeg": "video/mpeg",
    ".ts": "video/mp2t",
    ".m2ts": "video/mp2t",
    ".mts": "video/mp2t",
    ".3gp": "video/3gpp",
    ".ogv": "video/ogg",
    ".rmvb": "video/vnd.rn-realvideo",
    ".rm": "video/vnd.rn-realvideo",
    ".asf": "video/x-ms-asf",
    ".vob": "video/dvd",
    ".divx": "video/divx",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".ico": "image/x-icon",
    ".avif": "image/avif",
    ".heic": "image/heic",
    ".svg": "image/svg+xml",
    ".psd": "image/vnd.adobe.photoshop",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".m4a": "audio/mp4",
    ".wma": "audio/x-ms-wma",
    ".opus": "audio/opus",
    ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".markdown": "text/markdown; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".zip": "application/zip",
    ".rar": "application/vnd.rar",
    ".7z": "application/x-7z-compressed",
    ".tar": "application/x-tar",
    ".gz": "application/gzip",
    ".iso": "application/x-iso9660-image",
    ".exe": "application/vnd.microsoft.portable-executable",
}

# 类型 -> 前端图标配色（同时用于占位图）
KIND_COLORS = {
    "video": "#bda8ff",
    "image": "#f5a8cf",
    "audio": "#7fe0cf",
    "document": "#ffc98a",
    "archive": "#8fb8ff",
    "code": "#9fe6a8",
    "other": "#a79bbd",
}


def extension_of(name: str) -> str:
    return os.path.splitext(name)[1].lower()


def kind_for(ext: str) -> str:
    for kind, extensions in EXTENSIONS.items():
        if ext in extensions:
            return kind
    return "other"


def mime_for(ext: str) -> str:
    if ext in MIME_TYPES:
        return MIME_TYPES[ext]
    guessed, _ = mimetypes.guess_type(f"file{ext}")
    return guessed or "application/octet-stream"


def media_root_from_env() -> Path:
    """默认资源目录，可用环境变量 ANYFILE_ROOT 覆盖。"""
    raw = os.environ.get("ANYFILE_ROOT", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return DEFAULT_MEDIA_ROOT


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _migrate_legacy(target: Path) -> None:
    """旧版项目内 data/ 存在时，把索引与缩略图复制到新的数据目录。"""
    try:
        if target.resolve() == LEGACY_DATA_DIR.resolve():
            return
        if (target / "anyfile.db").exists() or not (LEGACY_DATA_DIR / "anyfile.db").exists():
            return
        shutil.copy2(LEGACY_DATA_DIR / "anyfile.db", target / "anyfile.db")
        legacy_thumbs = LEGACY_DATA_DIR / "thumbs"
        if legacy_thumbs.is_dir():
            shutil.copytree(legacy_thumbs, target / "thumbs", dirs_exist_ok=True)
    except OSError:
        pass


def data_dir() -> Path:
    """返回可写的数据目录；~/.any-file 不可写时按顺序回退。"""
    global _data_dir
    if _data_dir is not None:
        return _data_dir

    candidates: list[Path] = []
    env_value = os.environ.get("ANYFILE_DATA", "").strip()
    if env_value:
        candidates.append(Path(env_value).expanduser())
    candidates.append(PREFERRED_DATA_DIR)
    if LOCAL_DATA_DIR is not None:
        candidates.append(LOCAL_DATA_DIR)
    candidates.append(LEGACY_DATA_DIR)
    candidates.append(Path(tempfile.gettempdir()) / "AnyFile")

    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if not _writable(resolved):
            continue
        _data_dir = resolved
        if not env_value and resolved != PREFERRED_DATA_DIR:
            print(
                f"[AnyFile] 无法写入 {PREFERRED_DATA_DIR}，数据目录改用 {resolved}",
                flush=True,
            )
        _migrate_legacy(resolved)
        return resolved

    raise OSError("找不到可写的数据目录")


def ensure_data_dir() -> Path:
    return data_dir()
