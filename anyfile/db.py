"""AnyFile 的 SQLite 存储：资源目录、文件索引与媒体元数据。"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable

SCHEMA_ROOTS = """
CREATE TABLE IF NOT EXISTS roots (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    path     TEXT UNIQUE NOT NULL,
    added_at REAL NOT NULL,
    hidden   INTEGER NOT NULL DEFAULT 0,
    filter   TEXT NOT NULL DEFAULT '{}',
    dedupe   INTEGER NOT NULL DEFAULT 0
);
"""

SCHEMA_FILES = """
CREATE TABLE IF NOT EXISTS files (
    id        TEXT PRIMARY KEY,
    root      TEXT NOT NULL,
    rel       TEXT NOT NULL,
    name      TEXT NOT NULL,
    folder    TEXT NOT NULL,
    ext       TEXT NOT NULL,
    kind      TEXT NOT NULL,
    size      INTEGER NOT NULL,
    mtime     REAL NOT NULL,
    duration  REAL,
    width     INTEGER,
    height    INTEGER,
    vcodec    TEXT,
    probed    INTEGER NOT NULL DEFAULT 0,
    seen_at   REAL,
    UNIQUE(root, rel)
);
CREATE INDEX IF NOT EXISTS idx_files_kind ON files(kind);
CREATE INDEX IF NOT EXISTS idx_files_root ON files(root);
CREATE INDEX IF NOT EXISTS idx_files_mtime ON files(mtime);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS category_nodes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id  INTEGER,
    name       TEXT NOT NULL,
    extensions TEXT NOT NULL DEFAULT '',
    is_group   INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_category_nodes_parent ON category_nodes(parent_id);
CREATE TABLE IF NOT EXISTS category_files (
    category_id INTEGER NOT NULL,
    file_id     TEXT NOT NULL,
    PRIMARY KEY (category_id, file_id)
);
CREATE INDEX IF NOT EXISTS idx_category_files_file ON category_files(file_id);
CREATE TABLE IF NOT EXISTS tag_groups (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT UNIQUE NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tags (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT UNIQUE NOT NULL,
    group_id   INTEGER,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS file_tags (
    file_id TEXT NOT NULL,
    tag_id  INTEGER NOT NULL,
    PRIMARY KEY (file_id, tag_id)
);
CREATE TABLE IF NOT EXISTS file_aliases (
    file_id    TEXT PRIMARY KEY,
    alias      TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS file_notes (
    file_id    TEXT PRIMARY KEY,
    note       TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS file_favorites (
    file_id      TEXT PRIMARY KEY,
    favorited_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_file_tags_tag ON file_tags(tag_id);
CREATE TABLE IF NOT EXISTS quick_views (
    mode TEXT PRIMARY KEY,
    sort INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS change_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ui_commands (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    action     TEXT NOT NULL,
    args       TEXT NOT NULL DEFAULT '{}',
    status     TEXT NOT NULL DEFAULT 'pending',
    result     TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
PRAGMA user_version = 12;
"""


class _TransactionConnection:
    """在显式事务中屏蔽每个 DB 方法自己的 commit。"""

    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection

    def __getattr__(self, name):
        return getattr(self._connection, name)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None


class Database:
    """单连接 + 线程锁，足够本地单用户场景使用。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        had_database = self.path.is_file() and self.path.stat().st_size > 0
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=15)
        self._conn.row_factory = sqlite3.Row
        self._in_transaction = False
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA_ROOTS)
            self._migrate_roots()
            self._migrate_files()
            self._conn.executescript(SCHEMA_FILES)
            self._migrate_tags()
            self._drop_legacy_category_tables()
            self._migrate_category_nodes()
            self._adopt_orphan_categories()
            self._seed_quick_views()
            self._conn.commit()
            self._ensure_revision_triggers()
            self._conn.execute(
                "UPDATE ui_commands SET status = 'pending' WHERE status = 'processing'"
            )
            self._conn.commit()
        self.prune_history()
        if had_database:
            self._backup_startup()

    def _ensure_revision_triggers(self) -> None:
        """任何分类/标签/资源目录变更都写入 change_log，供 UI 实时刷新。"""
        tables = (
            "category_nodes",
            "category_files",
            "tag_groups",
            "tags",
            "file_tags",
            "file_aliases",
            "file_notes",
            "file_favorites",
            "quick_views",
            "roots",
        )
        for table in tables:
            for operation in ("INSERT", "UPDATE", "DELETE"):
                name = f"anyfile_rev_{table}_{operation.lower()}"
                self._conn.execute(
                    f"""CREATE TRIGGER IF NOT EXISTS {name}
                    AFTER {operation} ON {table}
                    BEGIN
                        INSERT INTO change_log(created_at)
                        VALUES (CAST(strftime('%s','now') AS REAL));
                    END"""
                )
        self._conn.commit()

    def bump_revision(self) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO change_log(created_at) VALUES (CAST(strftime('%s','now') AS REAL))"
            )
            self._conn.commit()

    def prune_history(self, keep_changes: int = 5000, command_days: int = 7) -> None:
        """删除过期的 revision 和已完成的 UI 命令，避免数据库无限增长。"""
        cutoff = time.time() - max(1, command_days) * 86400
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM change_log ORDER BY id DESC LIMIT 1 OFFSET ?",
                (max(1, keep_changes),),
            ).fetchone()
            if row is not None:
                self._conn.execute("DELETE FROM change_log WHERE id < ?", (row["id"],))
            self._conn.execute(
                "DELETE FROM ui_commands WHERE status IN ('done', 'error') AND updated_at < ?",
                (cutoff,),
            )

    @contextmanager
    def transaction(self):
        """把多个 DB 方法包成一个原子事务；事务期间其他线程会被阻塞。"""
        with self._lock:
            if self._in_transaction:
                raise RuntimeError("不支持嵌套事务")
            connection = self._conn
            connection.execute("BEGIN IMMEDIATE")
            self._conn = _TransactionConnection(connection)
            self._in_transaction = True
            try:
                yield self
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
            finally:
                self._in_transaction = False
                self._conn = connection

    def enqueue_ui_command(self, action: str, args: dict) -> int:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "INSERT INTO ui_commands (action, args, status, created_at, updated_at) "
                "VALUES (?, ?, 'pending', ?, ?)",
                (action, json.dumps(args, ensure_ascii=False), time.time(), time.time()),
            )
            return int(cursor.lastrowid)

    def claim_ui_command(self) -> dict | None:
        with self._lock, self._conn:
            now = time.time()
            self._conn.execute(
                "UPDATE ui_commands SET status = 'error', result = ?, updated_at = ? "
                "WHERE status = 'processing' AND updated_at < ?",
                (
                    json.dumps({"error": "页面长时间未响应"}, ensure_ascii=False),
                    now,
                    now - 30,
                ),
            )
            row = self._conn.execute(
                "SELECT id, action, args FROM ui_commands "
                "WHERE status = 'pending' ORDER BY id LIMIT 1"
            ).fetchone()
            if not row:
                return None
            self._conn.execute(
                "UPDATE ui_commands SET status = 'processing', updated_at = ? WHERE id = ?",
                (time.time(), row["id"]),
            )
            try:
                args = json.loads(row["args"] or "{}")
            except ValueError:
                args = {}
            return {"id": row["id"], "action": row["action"], "args": args}

    def finish_ui_command(self, command_id: int, ok: bool, result: dict | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE ui_commands SET status = ?, result = ?, updated_at = ? WHERE id = ?",
                (
                    "done" if ok else "error",
                    json.dumps(result or {}, ensure_ascii=False),
                    time.time(),
                    command_id,
                ),
            )
        self.prune_history()

    def ui_command_status(self, command_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, action, status, result FROM ui_commands WHERE id = ?",
                (command_id,),
            ).fetchone()
        if not row:
            return None
        try:
            result = json.loads(row["result"] or "{}")
        except ValueError:
            result = {}
        return {
            "id": row["id"],
            "action": row["action"],
            "status": row["status"],
            "result": result,
        }

    def content_revision(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COALESCE(MAX(id), 0) AS rev FROM change_log").fetchone()
        return int(row["rev"] if row else 0)

    def _backup_startup(self) -> None:
        """每次启动备份一次数据库，最多保留 10 份，防止误清理/迁移丢数据。"""
        backup_dir = self.path.parent / "backups"
        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            existing = sorted(
                backup_dir.glob("anyfile-*.db"), key=lambda item: item.stat().st_mtime
            )
            if existing and time.time() - existing[-1].stat().st_mtime < 6 * 3600:
                return
        except OSError:
            return
        target = backup_dir / f"anyfile-{time.strftime('%Y%m%d-%H%M%S')}.db"
        temporary = target.with_suffix(".tmp")
        try:
            with self._lock:
                with sqlite3.connect(str(temporary)) as destination:
                    self._conn.backup(destination)
            temporary.replace(target)
            for old in sorted(backup_dir.glob("anyfile-*.db"), key=lambda item: item.stat().st_mtime)[:-10]:
                old.unlink(missing_ok=True)
        except (OSError, sqlite3.Error):
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def _seed_quick_views(self) -> None:
        marker = self._conn.execute(
            "SELECT value FROM settings WHERE key = ?", ("quick_views_seeded",)
        ).fetchone()
        if marker:
            return
        count = self._conn.execute("SELECT COUNT(*) AS total FROM quick_views").fetchone()["total"]
        if not count:
            self._conn.executemany(
                "INSERT OR IGNORE INTO quick_views (mode, sort) VALUES (?, ?)",
                [(mode, index) for index, mode in enumerate(
                    ["video", "image", "audio", "document", "other"]
                )],
            )
        self._conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            ("quick_views_seeded", "1"),
        )

    def _migrate_category_nodes(self) -> None:
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(category_nodes)")}
        if "is_group" in columns:
            return
        self._conn.execute(
            "ALTER TABLE category_nodes ADD COLUMN is_group INTEGER NOT NULL DEFAULT 0"
        )
        # 旧数据里“有子节点且没有扩展名”的节点视为分组，其余视为分类
        self._conn.execute(
            "UPDATE category_nodes SET is_group = 1 "
            "WHERE extensions = '' AND id IN ("
            "SELECT parent_id FROM category_nodes WHERE parent_id IS NOT NULL)"
        )

    def _adopt_orphan_categories(self) -> None:
        """把以前误建在根级的分类收进「我的分类」分组。"""
        rows = self._conn.execute(
            "SELECT id FROM category_nodes WHERE parent_id IS NULL AND is_group = 0"
        ).fetchall()
        if not rows:
            return
        group = self._conn.execute(
            "SELECT id FROM category_nodes WHERE parent_id IS NULL AND extensions = '' AND name = ?",
            ("我的分类",),
        ).fetchone()
        if group is None:
            self._conn.execute(
                "INSERT INTO category_nodes (parent_id, name, extensions, is_group, created_at) VALUES (NULL, ?, '', 1, ?)",
                ("我的分类", time.time()),
            )
            group = self._conn.execute(
                "SELECT id FROM category_nodes WHERE parent_id IS NULL AND name = ?", ("我的分类",)
            ).fetchone()
        ids = [row["id"] for row in rows]
        placeholders = ",".join("?" for _ in ids)
        self._conn.execute(
            f"UPDATE category_nodes SET parent_id = ? WHERE id IN ({placeholders})",
            [group["id"], *ids],
        )

    def _drop_legacy_category_tables(self) -> None:
        tables = {
            row["name"]
            for row in self._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "category_groups" in tables:
            self._conn.execute("DROP TABLE category_groups")
        if "categories" in tables:
            self._conn.execute("DROP TABLE categories")

    def _migrate_files(self) -> None:
        """旧版单目录索引没有 root 列，直接重建文件表（元数据缓存可丢）。"""
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(files)")}
        if columns and ("root" not in columns or "probed" not in columns):
            self._conn.execute("DROP TABLE files")

    def _migrate_tags(self) -> None:
        columns = {
            row["name"] for row in self._conn.execute("PRAGMA table_info(tags)").fetchall()
        }
        if "group_id" not in columns:
            self._conn.execute("ALTER TABLE tags ADD COLUMN group_id INTEGER")

    # ------------------------------------------------------------- 资源目录

    def _migrate_roots(self) -> None:
        columns = {
            row["name"] for row in self._conn.execute("PRAGMA table_info(roots)").fetchall()
        }
        if "hidden" not in columns:
            self._conn.execute(
                "ALTER TABLE roots ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0"
            )
        if "filter" not in columns:
            self._conn.execute(
                "ALTER TABLE roots ADD COLUMN filter TEXT NOT NULL DEFAULT '{}'"
            )
        if "dedupe" not in columns:
            self._conn.execute(
                "ALTER TABLE roots ADD COLUMN dedupe INTEGER NOT NULL DEFAULT 0"
            )

    def roots(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, path, added_at, hidden, filter, dedupe FROM roots ORDER BY id"
            ).fetchall()
        return [dict(row) for row in rows]

    def add_root(self, path: str, filter_json: str = "{}", dedupe: bool = False) -> int:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO roots (path, added_at, filter, dedupe) VALUES (?, ?, ?, ?)",
                (path, time.time(), filter_json, 1 if dedupe else 0),
            )
            row = self._conn.execute("SELECT id FROM roots WHERE path = ?", (path,)).fetchone()
        return int(row["id"])

    def remove_root(self, root_id: int) -> str | None:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT path FROM roots WHERE id = ?", (root_id,)).fetchone()
            if not row:
                return None
            self._conn.execute("DELETE FROM roots WHERE id = ?", (root_id,))
        return row["path"]

    def root_paths(self, include_hidden: bool = True) -> list[str]:
        return [
            row["path"]
            for row in self.roots()
            if include_hidden or not row.get("hidden")
        ]

    def set_root_hidden(self, root_id: int, hidden: bool) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM roots WHERE id = ?", (root_id,)).fetchone()
            if not row:
                return False
            self._conn.execute(
                "UPDATE roots SET hidden = ? WHERE id = ?", (1 if hidden else 0, root_id)
            )
        return True

    def set_root_filter(self, root_id: int, filter_json: str) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM roots WHERE id = ?", (root_id,)).fetchone()
            if not row:
                return False
            self._conn.execute(
                "UPDATE roots SET filter = ? WHERE id = ?", (filter_json, root_id)
            )
        return True

    def set_root_dedupe(self, root_id: int, dedupe: bool) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM roots WHERE id = ?", (root_id,)).fetchone()
            if not row:
                return False
            self._conn.execute(
                "UPDATE roots SET dedupe = ? WHERE id = ?", (1 if dedupe else 0, root_id)
            )
        return True

    # ------------------------------------------------------------- 元数据

    def meta_map(self) -> dict[str, dict]:
        """id -> 已缓存的媒体元数据。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, size, mtime, duration, width, height, vcodec, probed FROM files"
            ).fetchall()
        return {row["id"]: dict(row) for row in rows}

    # ------------------------------------------------------------- 同步

    def sync(self, items: Iterable[dict], keep_roots: set[str] | None = None) -> tuple[int, int]:
        """把扫描结果写入数据库，返回 (新增/变更数, 删除数)。"""
        items = list(items)
        now = time.time()
        with self._lock, self._conn:
            existing = {
                (row["root"], row["rel"]): (row["size"], row["mtime"], row["kind"])
                for row in self._conn.execute("SELECT root, rel, size, mtime, kind FROM files")
            }

            seen: set[tuple[str, str]] = set()
            upserts = []
            for item in items:
                key = (item["root"], item["rel"])
                seen.add(key)
                previous = existing.get(key)
                if (
                    previous
                    and previous[0] == item["size"]
                    and abs(previous[1] - item["mtime"]) < 0.001
                    and previous[2] == item["kind"]
                ):
                    continue
                upserts.append((
                    item["id"], item["root"], item["rel"], item["name"], item["folder"],
                    item["ext"], item["kind"], item["size"], item["mtime"], now,
                ))

            removed = [
                key
                for key in existing
                if key not in seen and (not keep_roots or key[0] not in keep_roots)
            ]

            if upserts:
                self._conn.executemany(
                    """
                    INSERT INTO files (id, root, rel, name, folder, ext, kind, size, mtime,
                                       duration, width, height, vcodec, probed, seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, 0, ?)
                    ON CONFLICT(root, rel) DO UPDATE SET
                        id = excluded.id,
                        name = excluded.name,
                        folder = excluded.folder,
                        ext = excluded.ext,
                        kind = excluded.kind,
                        size = excluded.size,
                        mtime = excluded.mtime,
                        duration = NULL,
                        width = NULL,
                        height = NULL,
                        vcodec = NULL,
                        probed = 0,
                        seen_at = excluded.seen_at
                    """,
                    upserts,
                )
            if removed:
                self._conn.executemany(
                    "DELETE FROM files WHERE root = ? AND rel = ?", [(root, rel) for root, rel in removed]
                )

        return len(upserts), len(removed)

    def set_meta(self, file_id: str, duration: float | None, width: int | None,
                 height: int | None, vcodec: str | None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE files SET duration = ?, width = ?, height = ?, vcodec = ?, probed = 1 WHERE id = ?",
                (duration, width, height, vcodec, file_id),
            )

    # ------------------------------------------------------------- 自定义分类

    def category_nodes(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, parent_id, name, extensions, is_group FROM category_nodes ORDER BY id"
            ).fetchall()
        return [dict(row) for row in rows]

    def add_category_node(
        self, parent_id: int | None, name: str, extensions: str, is_group: bool = False
    ) -> int:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO category_nodes (parent_id, name, extensions, is_group, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (parent_id, name, extensions, 1 if is_group else 0, time.time()),
            )
            row = self._conn.execute(
                "SELECT id FROM category_nodes ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return int(row["id"])

    def delete_category_node(self, node_id: int) -> bool:
        with self._lock, self._conn:
            exists = self._conn.execute(
                "SELECT id FROM category_nodes WHERE id = ?", (node_id,)
            ).fetchone()
            if not exists:
                return False
            rows = self._conn.execute("SELECT id, parent_id FROM category_nodes").fetchall()
            children: dict[int | None, list[int]] = {}
            for row in rows:
                children.setdefault(row["parent_id"], []).append(row["id"])
            stack = [node_id]
            targets: list[int] = []
            while stack:
                current = stack.pop()
                targets.append(current)
                stack.extend(children.get(current, []))
            placeholders = ",".join("?" for _ in targets)
            self._conn.execute(
                f"DELETE FROM category_nodes WHERE id IN ({placeholders})", targets
            )
            self._conn.execute(
                f"DELETE FROM category_files WHERE category_id IN ({placeholders})", targets
            )
            for target in targets:
                self._conn.execute(
                    "DELETE FROM quick_views WHERE mode = ?", (f"custom:{target}",)
                )
        return True

    def category_file_map(self) -> dict[int, list[str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT category_id, file_id FROM category_files"
            ).fetchall()
        result: dict[int, list[str]] = {}
        for row in rows:
            result.setdefault(int(row["category_id"]), []).append(row["file_id"])
        return result

    def file_category_ids(self, file_id: str) -> list[int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT category_id FROM category_files WHERE file_id = ?", (file_id,)
            ).fetchall()
        return [int(row["category_id"]) for row in rows]

    def move_category_node(self, node_id: int, parent_id: int | None) -> bool:
        with self._lock, self._conn:
            node = self._conn.execute(
                "SELECT id FROM category_nodes WHERE id = ?", (node_id,)
            ).fetchone()
            if not node:
                return False
            if parent_id is not None:
                parent = self._conn.execute(
                    "SELECT id, is_group FROM category_nodes WHERE id = ?", (parent_id,)
                ).fetchone()
                if not parent or not parent["is_group"]:
                    return False
                if int(parent_id) == int(node_id):
                    return False
            rows = self._conn.execute("SELECT id, parent_id FROM category_nodes").fetchall()
            children: dict[int | None, list[int]] = {}
            for row in rows:
                children.setdefault(row["parent_id"], []).append(row["id"])
            stack = [node_id]
            descendants: set[int] = set()
            while stack:
                current = stack.pop()
                if current in descendants:
                    continue
                descendants.add(current)
                stack.extend(children.get(current, []))
            if parent_id is not None and int(parent_id) in descendants:
                return False
            self._conn.execute(
                "UPDATE category_nodes SET parent_id = ? WHERE id = ?",
                (parent_id, node_id),
            )
        return True

    def add_file_to_category(self, category_id: int, file_id: str) -> bool:
        with self._lock, self._conn:
            node = self._conn.execute(
                "SELECT is_group FROM category_nodes WHERE id = ?", (category_id,)
            ).fetchone()
            if node is None or node["is_group"]:
                return False
            self._conn.execute("DELETE FROM category_files WHERE file_id = ?", (file_id,))
            self._conn.execute(
                "INSERT OR IGNORE INTO category_files (category_id, file_id) VALUES (?, ?)",
                (category_id, file_id),
            )
        return True

    def remove_file_from_category(self, category_id: int, file_id: str) -> bool:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM category_files WHERE category_id = ? AND file_id = ?",
                (category_id, file_id),
            )
        return True

    def tag_groups(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, name FROM tag_groups ORDER BY id"
            ).fetchall()
        return [dict(row) for row in rows]

    def tags(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT t.id, t.name, t.group_id, g.name AS group_name "
                "FROM tags t LEFT JOIN tag_groups g ON g.id = t.group_id "
                "ORDER BY CASE WHEN t.group_id IS NULL THEN 1 ELSE 0 END, t.group_id, t.id"
            ).fetchall()
        return [dict(row) for row in rows]

    def add_tag(self, name: str, group_id: int | None = None) -> int:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO tags (name, group_id, created_at) VALUES (?, ?, ?)",
                (name, group_id, time.time()),
            )
            row = self._conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
            if group_id is not None and row is not None:
                self._conn.execute(
                    "UPDATE tags SET group_id = ? WHERE id = ?", (group_id, row["id"])
                )
        return int(row["id"])

    def add_tag_group(self, name: str) -> int:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO tag_groups (name, created_at) VALUES (?, ?)",
                (name, time.time()),
            )
            row = self._conn.execute(
                "SELECT id FROM tag_groups WHERE name = ?", (name,)
            ).fetchone()
        return int(row["id"])

    def rename_tag_group(self, group_id: int, name: str) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM tag_groups WHERE id = ?", (group_id,)
            ).fetchone()
            if not row:
                return False
            self._conn.execute(
                "UPDATE tag_groups SET name = ? WHERE id = ?", (name, group_id)
            )
        return True

    def delete_tag_group(self, group_id: int) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM tag_groups WHERE id = ?", (group_id,)
            ).fetchone()
            if not row:
                return False
            self._conn.execute(
                "UPDATE tags SET group_id = NULL WHERE group_id = ?", (group_id,)
            )
            self._conn.execute("DELETE FROM tag_groups WHERE id = ?", (group_id,))
        return True

    def set_tag_group(self, tag_id: int, group_id: int | None) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM tags WHERE id = ?", (tag_id,)
            ).fetchone()
            if not row:
                return False
            if group_id is not None:
                group = self._conn.execute(
                    "SELECT id FROM tag_groups WHERE id = ?", (group_id,)
                ).fetchone()
                if not group:
                    return False
            self._conn.execute(
                "UPDATE tags SET group_id = ? WHERE id = ?", (group_id, tag_id)
            )
        return True

    def rename_tag(self, tag_id: int, name: str) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM tags WHERE id = ?", (tag_id,)).fetchone()
            if not row:
                return False
            self._conn.execute("UPDATE tags SET name = ? WHERE id = ?", (name, tag_id))
        return True

    def rename_category_node(self, node_id: int, name: str) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM category_nodes WHERE id = ?", (node_id,)
            ).fetchone()
            if not row:
                return False
            self._conn.execute(
                "UPDATE category_nodes SET name = ? WHERE id = ?", (name, node_id)
            )
        return True

    def update_category_node(
        self, node_id: int, name: str | None = None, extensions: str | None = None
    ) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id FROM category_nodes WHERE id = ?", (node_id,)
            ).fetchone()
            if not row:
                return False
            if name is not None:
                self._conn.execute(
                    "UPDATE category_nodes SET name = ? WHERE id = ?", (name, node_id)
                )
            if extensions is not None:
                self._conn.execute(
                    "UPDATE category_nodes SET extensions = ? WHERE id = ?",
                    (extensions, node_id),
                )
        return True

    def delete_tag(self, tag_id: int) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM tags WHERE id = ?", (tag_id,)).fetchone()
            if not row:
                return False
            self._conn.execute("DELETE FROM file_tags WHERE tag_id = ?", (tag_id,))
            self._conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
            self._conn.execute("DELETE FROM quick_views WHERE mode = ?", (f"tag:{tag_id}",))
        return True

    def alias_map(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT file_id, alias FROM file_aliases").fetchall()
        return {row["file_id"]: row["alias"] for row in rows}

    def set_alias(self, file_id: str, alias: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO file_aliases (file_id, alias, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(file_id) DO UPDATE SET alias = excluded.alias, updated_at = excluded.updated_at",
                (file_id, alias, time.time()),
            )

    def remove_alias(self, file_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM file_aliases WHERE file_id = ?", (file_id,))

    def note_map(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT file_id, note FROM file_notes").fetchall()
        return {row["file_id"]: row["note"] for row in rows}

    def set_note(self, file_id: str, note: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO file_notes (file_id, note, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(file_id) DO UPDATE SET note = excluded.note, updated_at = excluded.updated_at",
                (file_id, note, time.time()),
            )

    def remove_note(self, file_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM file_notes WHERE file_id = ?", (file_id,))

    def favorite_ids(self) -> set[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT file_id FROM file_favorites"
            ).fetchall()
        return {str(row["file_id"]) for row in rows}

    def set_favorite(self, file_id: str, favorite: bool) -> bool:
        with self._lock, self._conn:
            exists = self._conn.execute(
                "SELECT 1 FROM files WHERE id = ?", (file_id,)
            ).fetchone()
            if exists is None:
                return False
            if favorite:
                self._conn.execute(
                    "INSERT INTO file_favorites (file_id, favorited_at) VALUES (?, ?) "
                    "ON CONFLICT(file_id) DO UPDATE SET favorited_at = excluded.favorited_at",
                    (file_id, time.time()),
                )
            else:
                self._conn.execute(
                    "DELETE FROM file_favorites WHERE file_id = ?", (file_id,)
                )
        return True

    def file_tag_map(self) -> dict[str, list[int]]:
        with self._lock:
            rows = self._conn.execute("SELECT file_id, tag_id FROM file_tags").fetchall()
        result: dict[str, list[int]] = {}
        for row in rows:
            result.setdefault(row["file_id"], []).append(int(row["tag_id"]))
        return result

    def file_tag_ids(self, file_id: str) -> list[int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT tag_id FROM file_tags WHERE file_id = ?", (file_id,)
            ).fetchall()
        return [int(row["tag_id"]) for row in rows]

    def add_file_tag(self, file_id: str, tag_id: int) -> bool:
        with self._lock, self._conn:
            tag = self._conn.execute("SELECT id FROM tags WHERE id = ?", (tag_id,)).fetchone()
            if tag is None:
                return False
            self._conn.execute(
                "INSERT OR IGNORE INTO file_tags (file_id, tag_id) VALUES (?, ?)",
                (file_id, tag_id),
            )
        return True

    def remove_file_tag(self, file_id: str, tag_id: int) -> bool:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM file_tags WHERE file_id = ? AND tag_id = ?", (file_id, tag_id)
            )
        return True

    def quick_views(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT mode FROM quick_views ORDER BY sort, rowid"
            ).fetchall()
        return [row["mode"] for row in rows]

    def add_quick_view(self, mode: str) -> None:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(sort), -1) + 1 AS next FROM quick_views"
            ).fetchone()
            self._conn.execute(
                "INSERT OR IGNORE INTO quick_views (mode, sort) VALUES (?, ?)",
                (mode, int(row["next"])),
            )

    def remove_quick_view(self, mode: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM quick_views WHERE mode = ?", (mode,))

    def get_setting(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()
