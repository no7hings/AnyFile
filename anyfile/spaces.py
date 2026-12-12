from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from .config import ensure_data_dir, media_root_from_env
from .library import Library

DEFAULT_SPACE_ID = "default"
DEFAULT_SPACE_NAME = "默认空间"
SPACE_ID_RE = re.compile(r"^[0-9a-f]{12}$")
MAX_SPACE_NAME = 40


class SpaceManager:
    """按空间管理独立 Library/DB；默认空间沿用现有 anyfile.db。"""

    def __init__(self, initial_root: Path | None = None):
        self.base_dir = ensure_data_dir()
        self.initial_root = Path(initial_root).expanduser().resolve() if initial_root else None
        self.registry_path = self.base_dir / "spaces.json"
        self.spaces_dir = self.base_dir / "spaces"
        self._lock = threading.RLock()
        self._libraries: dict[str, Library] = {}
        self._default_initial_root_added = False
        self._data = self._load_registry()
        self.active_id = self._valid_active(self._data.get("active"))
        self._data["active"] = self.active_id
        self._save_registry()
        self._libraries[self.active_id] = self._open_space(self.active_id)

    # ------------------------------------------------------------ 注册表

    def _default_registry(self) -> dict:
        return {
            "version": 1,
            "active": DEFAULT_SPACE_ID,
            "spaces": [
                {
                    "id": DEFAULT_SPACE_ID,
                    "name": DEFAULT_SPACE_NAME,
                    "created_at": time.time(),
                    "sort": 0,
                }
            ],
        }

    def _load_registry(self) -> dict:
        if not self.registry_path.is_file():
            return self._default_registry()
        try:
            raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            try:
                self.registry_path.replace(
                    self.registry_path.with_name(
                        f"spaces.json.corrupt-{time.strftime('%Y%m%d-%H%M%S')}"
                    )
                )
            except OSError:
                pass
            return self._default_registry()
        if not isinstance(raw, dict):
            return self._default_registry()
        spaces = []
        seen = set()
        for entry in raw.get("spaces") or []:
            if not isinstance(entry, dict):
                continue
            space_id = str(entry.get("id") or "")
            if space_id != DEFAULT_SPACE_ID and not SPACE_ID_RE.fullmatch(space_id):
                continue
            if space_id in seen:
                continue
            name = str(entry.get("name") or "").strip()
            if not name:
                continue
            seen.add(space_id)
            spaces.append(
                {
                    "id": space_id,
                    "name": name[:MAX_SPACE_NAME],
                    "created_at": float(entry.get("created_at") or time.time()),
                    "sort": int(entry.get("sort") or 0),
                }
            )
        if not any(space["id"] == DEFAULT_SPACE_ID for space in spaces):
            spaces.insert(0, self._default_registry()["spaces"][0])
        spaces.sort(key=lambda space: (space.get("sort", 0), space.get("created_at", 0)))
        return {"version": 1, "active": raw.get("active"), "spaces": spaces}

    def _save_registry(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.registry_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, self.registry_path)

    def _valid_active(self, value) -> str:
        ids = {space["id"] for space in self._data.get("spaces", [])}
        return str(value) if value in ids else DEFAULT_SPACE_ID

    # ------------------------------------------------------------ 空间目录

    def space_dir(self, space_id: str) -> Path:
        if space_id == DEFAULT_SPACE_ID:
            return self.base_dir
        if not SPACE_ID_RE.fullmatch(space_id):
            raise ValueError("空间 ID 无效")
        return self.spaces_dir / space_id

    def _open_space(self, space_id: str) -> Library:
        if space_id == DEFAULT_SPACE_ID:
            library = Library(self.initial_root or media_root_from_env(), data_dir=self.base_dir)
            library.ensure_root()
            if self.initial_root is not None and not self._default_initial_root_added:
                library.add_root(self.initial_root)
                self._default_initial_root_added = True
            return library
        directory = self.space_dir(space_id)
        directory.mkdir(parents=True, exist_ok=True)
        return Library(data_dir=directory, seed_root=False)

    def _get_library(self, space_id: str) -> Library:
        library = self._libraries.get(space_id)
        if library is None:
            if not any(space["id"] == space_id for space in self._data["spaces"]):
                raise KeyError(space_id)
            library = self._open_space(space_id)
            self._libraries[space_id] = library
        return library

    # ------------------------------------------------------------ 公开操作

    def list_spaces(self) -> list[dict]:
        with self._lock:
            return [
                {
                    "id": space["id"],
                    "name": space["name"],
                    "active": space["id"] == self.active_id,
                }
                for space in self._data["spaces"]
            ]

    def active_name(self) -> str:
        for space in self._data["spaces"]:
            if space["id"] == self.active_id:
                return space["name"]
        return DEFAULT_SPACE_NAME

    def create_space(self, name: str) -> dict:
        name = str(name or "").strip()[:MAX_SPACE_NAME]
        if not name:
            raise ValueError("空间名称不能为空")
        with self._lock:
            if any(space["name"] == name for space in self._data["spaces"]):
                raise ValueError("已有同名空间")
            space_id = uuid.uuid4().hex[:12]
            directory = self.space_dir(space_id)
            directory.mkdir(parents=True, exist_ok=False)
            try:
                library = Library(data_dir=directory, seed_root=False)
            except Exception:
                try:
                    directory.rmdir()
                except OSError:
                    pass
                raise
            self._libraries[space_id] = library
            entry = {
                "id": space_id,
                "name": name,
                "created_at": time.time(),
                "sort": len(self._data["spaces"]),
            }
            self._data["spaces"].append(entry)
            self._save_registry()
            return {"id": space_id, "name": name, "active": False}

    def rename_space(self, space_id: str, name: str) -> dict:
        name = str(name or "").strip()[:MAX_SPACE_NAME]
        if not name:
            raise ValueError("空间名称不能为空")
        with self._lock:
            target = next(
                (space for space in self._data["spaces"] if space["id"] == space_id),
                None,
            )
            if target is None:
                raise KeyError(space_id)
            if any(
                space["id"] != space_id and space["name"] == name
                for space in self._data["spaces"]
            ):
                raise ValueError("已有同名空间")
            target["name"] = name
            self._save_registry()
            return {"id": space_id, "name": name, "active": space_id == self.active_id}

    def delete_space(self, space_id: str) -> dict:
        if space_id == DEFAULT_SPACE_ID:
            raise ValueError("默认空间不能删除")
        with self._lock:
            target = next(
                (space for space in self._data["spaces"] if space["id"] == space_id),
                None,
            )
            if target is None:
                raise KeyError(space_id)
            directory = self.space_dir(space_id)
            library = self._libraries.pop(space_id, None)
            if library is not None:
                library.close()
            if directory.exists():
                trash = self.base_dir / "spaces-trash"
                trash.mkdir(parents=True, exist_ok=True)
                destination = trash / f"{space_id}-{time.strftime('%Y%m%d-%H%M%S')}"
                try:
                    shutil.move(str(directory), str(destination))
                except OSError:
                    try:
                        self._libraries[space_id] = self._open_space(space_id)
                    except Exception:  # noqa: BLE001
                        pass
                    raise
            self._data["spaces"] = [
                space for space in self._data["spaces"] if space["id"] != space_id
            ]
            if self.active_id == space_id:
                self.active_id = DEFAULT_SPACE_ID
                self._data["active"] = DEFAULT_SPACE_ID
                self._get_library(DEFAULT_SPACE_ID)
            self._save_registry()
            return {
                "id": space_id,
                "active": self.active_id,
                "active_name": self.active_name(),
            }

    def activate(self, space_id: str) -> dict:
        with self._lock:
            if not any(space["id"] == space_id for space in self._data["spaces"]):
                raise KeyError(space_id)
            self._get_library(space_id)
            self.active_id = space_id
            self._data["active"] = space_id
            self._save_registry()
            return {"id": space_id, "name": self.active_name(), "active": True}

    def add_root(self, path, filter_value=None, dedupe: bool = False) -> bool:
        """当前空间添加根目录，并阻止同一路径出现在其他空间。"""
        normalized = os.path.normcase(str(Path(path).expanduser().resolve()))
        with self._lock:
            for space in self._data["spaces"]:
                if space["id"] == self.active_id:
                    continue
                other = self._get_library(space["id"])
                for root in other.roots_payload():
                    if os.path.normcase(str(Path(root["path"]).resolve())) == normalized:
                        raise ValueError("该文件夹已属于其他空间")
            return self.current.add_root(path, filter_value, bool(dedupe))

    def close(self) -> None:
        for library in list(self._libraries.values()):
            library.close()
        self._libraries.clear()

    @property
    def current(self) -> Library:
        return self._libraries[self.active_id]

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        current = self.__dict__.get("_libraries", {}).get(self.__dict__.get("active_id"))
        if current is None:
            raise AttributeError(name)
        return getattr(current, name)
