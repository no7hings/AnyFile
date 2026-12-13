"""AnyFile MCP server（stdio）。

启动方式::

    python -m anyfile.mcp_server

MCP 客户端（例如 DSH）通过 stdio 调用工具，让它读取分类/标签并整理文件。
服务器只监听标准输入输出，不额外开端口；数据目录与桌面版一致。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from .agent import _category_tree, _descendant_ids, _normalize_extensions
from .config import data_dir, media_root_from_env
from .library import Library

SERVER_NAME = "anyfile-organizer"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSION = "2024-11-05"

MAX_OPERATIONS = 50
MAX_FILES_PER_OPERATION = 1000


class _BatchRollback(Exception):
    pass


TOOLS: list[dict] = [
    {
        "name": "overview",
        "description": (
            "查看 AnyFile 资源概览：基础分类、自定义分类树（含文件数）、标签及数量。"
            "整理前先调用它了解现有分类和标签，避免重复创建。"
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_roots",
        "description": "列出当前已加入 AnyFile 的资源目录（含 id、路径、是否存在、是否隐藏）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "add_root",
        "description": "把一个本地文件夹加入资源目录；只影响索引，不移动磁盘文件。加入后调用 scan_library 刷新。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "绝对路径，例如 F:\\video\\film"},
                "filter": {
                    "type": "object",
                    "description": "可选扩展名白名单，例如 {\"include_ext\": [\"mkv\", \"mp4\"]}",
                },
                "dedupe": {"type": "boolean", "description": "是否按文件内容去重"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "update_root",
        "description": "修改资源目录的显示/隐藏状态或扩展名白名单。filter 传 {} 表示恢复全部文件。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "hidden": {"type": "boolean"},
                "filter": {
                    "type": "object",
                    "description": "例如 {\"include_ext\": [\"mkv\", \"mp4\"]}",
                },
                "dedupe": {"type": "boolean"},
            },
            "required": ["id"],
        },
    },
    {
        "name": "remove_root",
        "description": "从 AnyFile 移除资源目录（只移除索引关系，不删除磁盘文件）。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
    {
        "name": "ui_action",
        "description": (
            "模拟用户在 AnyFile 页面上的操作，例如切换分类、设置标签筛选、选中/打开文件、搜索、排序、翻页、刷新。"
            "命令会排入队列，由正在运行的网页执行。返回 command_id、executed 和 result。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "set_mode", "set_tag_filters", "select_file", "open_file",
                        "close_viewer", "set_query", "set_sort", "set_page",
                        "refresh", "open_settings", "set_density", "clear_filters",
                        "set_view_mode",
                    ],
                },
                "mode": {"type": "string", "description": "分类 key，如 all/video/custom:3/custom_group:7/tag:2"},
                "view_mode": {"type": "string", "enum": ["grid", "list"], "description": "资源视图模式"},
                "file_id": {"type": "string"},
                "tag_filters": {"type": "array", "items": {"type": "integer"}},
                "query": {"type": "string"},
                "sort": {"type": "string", "enum": ["name", "mtime", "size", "duration"]},
                "page": {"type": "integer"},
                "density": {"type": "integer"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "desktop_test",
        "description": (
            "测试正在运行的 AnyFile 桌面窗口：status 查看状态，screenshot 截图，"
            "reveal 调用真实的“打开文件夹”，logs 读取最新日志。不会修改文件。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status", "screenshot", "reveal", "logs"],
                    "default": "status",
                },
                "file_id": {"type": "string", "description": "reveal 时可用文件 id"},
                "path": {"type": "string", "description": "reveal 时可直接指定文件路径"},
                "lines": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
            },
            "required": ["action"],
        },
    },
    {
        "name": "scan_library",
        "description": "扫描全部资源目录并返回文件总数；大目录可能需要较长等待。",
        "inputSchema": {
            "type": "object",
            "properties": {"refresh": {"type": "boolean", "default": False}},
        },
    },
    {
        "name": "list_files",
        "description": (
            "列出/搜索文件，返回文件 id、名称、路径、基础分类、自定义分类和标签。"
            "给文件打分类/标签前先用它拿 file id。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "按文件名或路径搜索"},
                "category": {
                    "type": "string",
                    "description": "分类 key（如 video）或自定义分类 ID（如 custom:3 或 3）",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "标签 ID 列表，命中任意一个即返回",
                },
                "kind": {"type": "string", "description": "基础类型：video/image/audio/document/archive/code/other"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                "offset": {"type": "integer", "minimum": 0, "default": 0},
            },
        },
    },
    {
        "name": "list_tags",
        "description": "列出所有标签分组和标签，返回分组 id、标签 id、名称及所属分组。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_tag_group",
        "description": "创建标签分组；同名分组存在时返回原分组。",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "rename_tag_group",
        "description": "重命名标签分组。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}, "name": {"type": "string"}},
            "required": ["id", "name"],
        },
    },
    {
        "name": "delete_tag_group",
        "description": "删除标签分组；组内标签会变成未分组，不会被删除。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
    {
        "name": "create_category",
        "description": "创建自定义分类；is_group=true 时创建分组。extensions 用数组或逗号字符串。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "parent_id": {"type": ["integer", "null"], "description": "父分组 ID，可空"},
                "is_group": {"type": "boolean", "default": False},
                "extensions": {
                    "type": ["array", "string"],
                    "items": {"type": "string"},
                    "description": "自动归入该分类的扩展名，不带点",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "update_category",
        "description": "修改自定义分类的名称和/或扩展名。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "name": {"type": "string"},
                "extensions": {"type": ["array", "string"], "items": {"type": "string"}},
            },
            "required": ["id"],
        },
    },
    {
        "name": "move_category",
        "description": "把自定义分类/分组移动到另一个分组下（parent_id 为 null 时移到根层级）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "parent_id": {"type": ["integer", "null"]},
            },
            "required": ["id"],
        },
    },
    {
        "name": "delete_category",
        "description": "删除分类或分组（连同子分类）；只影响 AnyFile 的归档关系，不删除磁盘文件。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
    {
        "name": "create_tag",
        "description": "创建标签；已存在同名标签时返回原标签，可直接指定标签分组。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "group_id": {"type": ["integer", "null"], "description": "标签分组 ID；null 表示未分组"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "move_tag",
        "description": "把标签移动到另一个标签分组；group_id 传 null 表示移到未分组。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tag_id": {"type": "integer"},
                "group_id": {"type": ["integer", "null"]},
            },
            "required": ["tag_id", "group_id"],
        },
    },
    {
        "name": "rename_tag",
        "description": "重命名标签。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}, "name": {"type": "string"}},
            "required": ["id", "name"],
        },
    },
    {
        "name": "delete_tag",
        "description": "删除标签，并从所有文件上移除。",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
    {
        "name": "assign_category",
        "description": "给一批文件添加/移除自定义分类。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category_id": {"type": "integer"},
                "file_ids": {"type": "array", "items": {"type": "string"}},
                "assign": {"type": "boolean", "default": True},
            },
            "required": ["category_id", "file_ids"],
        },
    },
    {
        "name": "assign_tag",
        "description": "给一批文件添加/移除标签。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tag_id": {"type": "integer"},
                "file_ids": {"type": "array", "items": {"type": "string"}},
                "assign": {"type": "boolean", "default": True},
            },
            "required": ["tag_id", "file_ids"],
        },
    },
    {
        "name": "apply_operations",
        "description": (
            "一次执行多个整理操作，支持 dry_run。operation 与单个工具参数一致，"
            "action 可为 create_category/update_category/delete_category/create_tag/"
            "rename_tag/move_tag/delete_tag/create_tag_group/rename_tag_group/"
            "delete_tag_group/assign_category/assign_tag。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "dry_run": {"type": "boolean", "default": False},
                "operations": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["operations"],
        },
    },
]


class Organizer:
    def __init__(self, library: Library):
        self.library = library

    def _files(self) -> list[dict]:
        items = self.library.scan()
        tag_map = self.library.db.file_tag_map()
        category_map = self.library.db.category_file_map()
        file_category_map: dict[str, list[int]] = {}
        for category_id, file_ids in category_map.items():
            for file_id in file_ids:
                file_category_map.setdefault(file_id, []).append(category_id)
        tag_names = {tag["id"]: tag["name"] for tag in self.library.db.tags()}
        nodes = {node["id"]: node for node in self.library.db.category_nodes()}
        for item in items:
            item["tag_ids"] = tag_map.get(item["id"], [])
            item["category_ids"] = file_category_map.get(item["id"], [])
            item["tags"] = [tag_names.get(tag_id, "") for tag_id in item["tag_ids"]]
            item["categories"] = [
                nodes[category_id]["name"]
                for category_id in item["category_ids"]
                if category_id in nodes
            ]
        return items

    UI_ACTIONS = {
        "set_mode", "set_tag_filters", "select_file", "open_file",
        "close_viewer", "set_query", "set_sort", "set_page",
        "refresh", "open_settings", "set_density", "clear_filters",
        "set_view_mode",
    }

    def ui_action(self, arguments: dict) -> dict:
        action = str(arguments.get("action") or "").strip()
        if action not in self.UI_ACTIONS:
            raise ValueError(f"不支持的 UI 操作：{action}")
        args = {key: value for key, value in arguments.items() if key != "action"}
        command_id = self.library.db.enqueue_ui_command(action, args)
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            status = self.library.db.ui_command_status(command_id)
            if status and status["status"] in {"done", "error"}:
                return {"ok": status["status"] == "done", "command_id": command_id, **status}
            time.sleep(0.08)
        return {"ok": True, "command_id": command_id, "status": "queued", "executed": False}

    def list_tags(self) -> dict:
        return {
            "ok": True,
            "groups": self.library.db.tag_groups(),
            "tags": self.library.db.tags(),
        }

    def list_roots(self) -> dict:
        return {"roots": self.library.roots_payload()}

    def add_root(self, arguments: dict) -> dict:
        raw = str(arguments.get("path") or "").strip().strip('"')
        if not raw:
            raise ValueError("path 不能为空")
        path = Path(raw).expanduser()
        if not path.is_dir():
            raise ValueError(f"目录不存在或不可访问：{path}")
        self.library.add_root(path, arguments.get("filter"), bool(arguments.get("dedupe")))
        return {"ok": True, "path": str(path.resolve()), "roots": self.library.roots_payload()}

    def update_root(self, arguments: dict) -> dict:
        try:
            root_id = int(arguments.get("id"))
        except (TypeError, ValueError):
            raise ValueError("id 必须是整数") from None
        changed = False
        if isinstance(arguments.get("hidden"), bool):
            if not self.library.set_root_hidden(root_id, arguments["hidden"]):
                raise ValueError(f"资源目录不存在：{root_id}")
            changed = True
        if "filter" in arguments:
            if not self.library.set_root_filter(root_id, arguments.get("filter")):
                raise ValueError(f"资源目录不存在：{root_id}")
            changed = True
        if isinstance(arguments.get("dedupe"), bool):
            if not self.library.set_root_dedupe(root_id, arguments["dedupe"]):
                raise ValueError(f"资源目录不存在：{root_id}")
            changed = True
        if not changed:
            raise ValueError("hidden 或 filter 至少提供一个")
        return {"ok": True, "roots": self.library.roots_payload()}

    def remove_root(self, arguments: dict) -> dict:
        try:
            root_id = int(arguments.get("id"))
        except (TypeError, ValueError):
            raise ValueError("id 必须是整数") from None
        if not self.library.remove_root(root_id):
            raise ValueError(f"资源目录不存在：{root_id}")
        return {"ok": True, "roots": self.library.roots_payload()}

    def scan_library(self, arguments: dict) -> dict:
        refresh = bool(arguments.get("refresh", False))
        items = self.library.scan(force=refresh)
        return {
            "ok": True,
            "total": len(items),
            "status": self.library.scan_progress(),
        }

    def overview(self) -> dict:
        files = self._files()
        nodes = self.library.db.category_nodes()
        members = self.library.db.category_file_map()
        basic_counts: dict[str, int] = {
            category["key"]: 0 for category in self.library.basic_categories_payload()
        }
        for item in files:
            key = item.get("category") or item.get("kind")
            basic_counts[key] = basic_counts.get(key, 0) + 1
        tags = self.library.db.tags()
        tag_counts = {tag["id"]: 0 for tag in tags}
        for item in files:
            for tag_id in item["tag_ids"]:
                tag_counts[tag_id] = tag_counts.get(tag_id, 0) + 1
        return {
            "total_files": len(files),
            "roots": self.library.roots_payload(),
            "basic_categories": [
                {
                    "key": category["key"],
                    "name": category["name"],
                    "base": category["base"],
                    "extensions": category["extensions"],
                    "file_count": basic_counts.get(category["key"], 0),
                }
                for category in self.library.basic_categories_payload()
            ],
            "custom_categories": _category_tree(nodes, members, files),
            "tags": [
                {"id": tag["id"], "name": tag["name"], "file_count": tag_counts.get(tag["id"], 0)}
                for tag in tags
            ],
            "data_dir": str(data_dir()),
        }

    def list_files(self, arguments: dict) -> dict:
        items = self._files()
        query = str(arguments.get("q") or "").strip().lower()
        compact_query = query.replace(" ", "")
        category = str(arguments.get("category") or "").strip()
        kind = str(arguments.get("kind") or "").strip()
        try:
            limit = max(1, min(200, int(arguments.get("limit", 50))))
        except (TypeError, ValueError):
            limit = 50
        try:
            offset = max(0, int(arguments.get("offset", 0)))
        except (TypeError, ValueError):
            offset = 0
        tag_ids = {
            int(value)
            for value in (arguments.get("tags") or [])
            if str(value).lstrip("-").isdigit()
        }

        nodes = {node["id"]: node for node in self.library.db.category_nodes()}
        members = self.library.db.category_file_map()
        selected_ids: set[int] = set()
        basic_key = ""
        if category:
            raw = category[7:] if category.startswith("custom:") else category
            if raw.isdigit() and int(raw) in nodes:
                selected_ids = _descendant_ids(list(nodes.values()), int(raw))
            elif category in {
                entry["key"] for entry in self.library.basic_categories_payload()
            }:
                basic_key = category
            else:
                raise ValueError(f"未知分类：{category}")

        def matches(item: dict) -> bool:
            if basic_key:
                return (item.get("category") or item.get("kind")) == basic_key
            if not selected_ids:
                return True
            for category_id in selected_ids:
                node = nodes.get(category_id)
                if node and not node.get("is_group"):
                    extensions = [
                        part.strip().lower().lstrip(".")
                        for part in str(node.get("extensions") or "").split(",")
                        if part.strip()
                    ]
                    if extensions and item.get("ext") in extensions:
                        return True
                if item["id"] in members.get(category_id, []):
                    return True
            return False

        filtered = []
        for item in items:
            if query:
                haystack = f"{item.get('name', '')} {item.get('path', '')}".lower()
                pinyin_match = bool(compact_query) and (
                    compact_query in (item.get("pinyin") or "")
                    or compact_query in (item.get("pinyin_abbr") or "")
                )
                if query not in haystack and not pinyin_match:
                    continue
            if kind and item.get("kind") != kind:
                continue
            if not matches(item):
                continue
            if tag_ids and not tag_ids.intersection(item["tag_ids"]):
                continue
            filtered.append(item)

        filtered.sort(key=lambda entry: (entry.get("folder", "").lower(), entry.get("name", "").lower()))
        return {
            "total": len(filtered),
            "offset": offset,
            "limit": limit,
            "items": [
                {
                    "id": item["id"],
                    "name": item["name"],
                    "path": item["path"],
                    "folder": item.get("folder", ""),
                    "ext": item.get("ext", ""),
                    "kind": item.get("kind"),
                    "kind_label": item.get("kind_label"),
                    "category": item.get("category"),
                    "category_ids": item["category_ids"],
                    "categories": item["categories"],
                    "tag_ids": item["tag_ids"],
                    "tags": item["tags"],
                }
                for item in filtered[offset:offset + limit]
            ],
        }

    def _validate(self, operations: list[dict]) -> list[dict]:
        nodes = {node["id"]: node for node in self.library.db.category_nodes()}
        tags = {tag["id"]: tag for tag in self.library.db.tags()}
        groups = {group["id"]: group for group in self.library.db.tag_groups()}

        def valid_group(value) -> bool:
            if value in (None, ""):
                return True
            try:
                return int(value) in groups
            except (TypeError, ValueError):
                return False

        errors = []
        for index, operation in enumerate(operations):
            if not isinstance(operation, dict):
                errors.append({"index": index, "error": "操作必须是对象"})
                continue
            action = operation.get("action")
            name = str(operation.get("name") or "").strip()
            if action == "create_category":
                if not name:
                    errors.append({"index": index, "error": "分类名称不能为空"})
                parent_id = operation.get("parent_id")
                if parent_id is not None:
                    try:
                        parent = nodes.get(int(parent_id))
                    except (TypeError, ValueError):
                        parent = None
                    if not parent or not parent.get("is_group"):
                        errors.append({"index": index, "error": "parent_id 必须是已存在的分组"})
            elif action == "update_category":
                if not operation.get("id") or int(operation.get("id") or 0) not in nodes:
                    errors.append({"index": index, "error": "分类不存在"})
                if not name and "extensions" not in operation:
                    errors.append({"index": index, "error": "需要 name 或 extensions"})
            elif action == "move_category":
                if int(operation.get("id") or 0) not in nodes:
                    errors.append({"index": index, "error": "分类不存在"})
                parent_id = operation.get("parent_id")
                if parent_id is not None:
                    parent = nodes.get(int(parent_id))
                    if not parent or not parent.get("is_group"):
                        errors.append({"index": index, "error": "parent_id 必须是已存在的分组"})
            elif action == "delete_category":
                if int(operation.get("id") or 0) not in nodes:
                    errors.append({"index": index, "error": "分类不存在"})
            elif action == "create_tag":
                if not name:
                    errors.append({"index": index, "error": "标签名称不能为空"})
                if not valid_group(operation.get("group_id")):
                    errors.append({"index": index, "error": "标签分组不存在"})
            elif action == "rename_tag":
                if not name:
                    errors.append({"index": index, "error": "标签名称不能为空"})
                if int(operation.get("id") or 0) not in tags:
                    errors.append({"index": index, "error": "标签不存在"})
            elif action == "move_tag":
                if int(operation.get("id") or 0) not in tags:
                    errors.append({"index": index, "error": "标签不存在"})
                if not valid_group(operation.get("group_id")):
                    errors.append({"index": index, "error": "标签分组不存在"})
            elif action == "delete_tag":
                if int(operation.get("id") or 0) not in tags:
                    errors.append({"index": index, "error": "标签不存在"})
            elif action in {"create_tag_group", "rename_tag_group"}:
                if not name:
                    errors.append({"index": index, "error": "标签分组名称不能为空"})
                if action == "rename_tag_group" and int(operation.get("id") or 0) not in groups:
                    errors.append({"index": index, "error": "标签分组不存在"})
            elif action == "delete_tag_group":
                if int(operation.get("id") or 0) not in groups:
                    errors.append({"index": index, "error": "标签分组不存在"})
            elif action in {"assign_category", "assign_tag"}:
                file_ids = operation.get("file_ids")
                if not isinstance(file_ids, list) or not file_ids:
                    errors.append({"index": index, "error": "file_ids 不能为空"})
                elif len(file_ids) > MAX_FILES_PER_OPERATION:
                    errors.append({"index": index, "error": "file_ids 过多"})
                else:
                    for file_id in file_ids:
                        if not self.library.get(str(file_id)):
                            errors.append({"index": index, "error": f"文件不存在：{file_id}"})
                            break
                if action == "assign_category":
                    node = nodes.get(int(operation.get("category_id") or 0))
                    if not node or node.get("is_group"):
                        errors.append({"index": index, "error": "category_id 必须是分类（非分组）"})
                else:
                    if int(operation.get("tag_id") or 0) not in tags:
                        errors.append({"index": index, "error": "标签不存在"})
            else:
                errors.append({"index": index, "error": f"未知 action：{action}"})
        return errors

    def apply(self, operations: list[dict], dry_run: bool = False) -> dict:
        if not isinstance(operations, list) or not operations:
            raise ValueError("operations 必须是非空数组")
        if len(operations) > MAX_OPERATIONS:
            raise ValueError(f"一次最多 {MAX_OPERATIONS} 个操作")
        # 只有文件归档需要文件 ID；纯标签/分组操作不应触发全库扫描。
        if any(
            isinstance(operation, dict)
            and operation.get("action") in {"assign_category", "assign_tag"}
            for operation in operations
        ):
            self.library.scan()
        errors = self._validate(operations)
        if errors:
            return {"ok": False, "dry_run": dry_run, "errors": errors}
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "plan": [
                    {"index": index, "action": operation.get("action")}
                    for index, operation in enumerate(operations)
                ],
            }
        results = []
        try:
            with self.library.db.transaction():
                for index, operation in enumerate(operations):
                    action = operation.get("action")
                    result: dict[str, Any] = {"index": index, "action": action, "ok": True}
                    try:
                        if action == "create_category":
                            parent_id = operation.get("parent_id")
                            category_id = self.library.db.add_category_node(
                                int(parent_id) if parent_id is not None else None,
                                str(operation.get("name") or "").strip(),
                                _normalize_extensions(operation.get("extensions")),
                                bool(operation.get("is_group")),
                            )
                            result["id"] = category_id
                        elif action == "update_category":
                            self.library.db.update_category_node(
                                int(operation["id"]),
                                str(operation["name"]).strip() if operation.get("name") else None,
                                _normalize_extensions(operation["extensions"])
                                if "extensions" in operation
                                else None,
                            )
                        elif action == "move_category":
                            parent_id = operation.get("parent_id")
                            if not self.library.db.move_category_node(
                                int(operation["id"]),
                                int(parent_id) if parent_id is not None else None,
                            ):
                                raise ValueError("无法移动分类：目标必须是分组，且不能移动到自身或子级")
                        elif action == "delete_category":
                            self.library.db.delete_category_node(int(operation["id"]))
                        elif action == "create_tag":
                            group_value = operation.get("group_id")
                            group_id = (
                                int(group_value) if group_value not in (None, "") else None
                            )
                            result["id"] = self.library.db.add_tag(
                                str(operation.get("name")).strip(), group_id
                            )
                        elif action == "rename_tag":
                            self.library.db.rename_tag(int(operation["id"]), str(operation.get("name")).strip())
                        elif action == "move_tag":
                            group_value = operation.get("group_id")
                            group_id = (
                                int(group_value) if group_value not in (None, "") else None
                            )
                            if not self.library.db.set_tag_group(int(operation["id"]), group_id):
                                raise ValueError("无法移动标签：标签或分组不存在")
                        elif action == "delete_tag":
                            self.library.db.delete_tag(int(operation["id"]))
                        elif action == "create_tag_group":
                            result["id"] = self.library.db.add_tag_group(
                                str(operation.get("name")).strip()
                            )
                        elif action == "rename_tag_group":
                            if not self.library.db.rename_tag_group(
                                int(operation["id"]), str(operation.get("name")).strip()
                            ):
                                raise ValueError("标签分组不存在")
                        elif action == "delete_tag_group":
                            if not self.library.db.delete_tag_group(int(operation["id"])):
                                raise ValueError("标签分组不存在")
                        elif action == "assign_category":
                            category_id = int(operation["category_id"])
                            assign = bool(operation.get("assign", True))
                            updated = 0
                            for file_id in operation.get("file_ids") or []:
                                if assign:
                                    if self.library.db.add_file_to_category(category_id, str(file_id)):
                                        updated += 1
                                else:
                                    self.library.db.remove_file_from_category(category_id, str(file_id))
                                    updated += 1
                            result["count"] = updated
                        elif action == "assign_tag":
                            tag_id = int(operation["tag_id"])
                            assign = bool(operation.get("assign", True))
                            updated = 0
                            for file_id in operation.get("file_ids") or []:
                                if assign:
                                    if self.library.db.add_file_tag(str(file_id), tag_id):
                                        updated += 1
                                else:
                                    self.library.db.remove_file_tag(str(file_id), tag_id)
                                    updated += 1
                            result["count"] = updated
                    except Exception as exc:  # noqa: BLE001
                        result["ok"] = False
                        result["error"] = str(exc)
                    results.append(result)
                if not all(result["ok"] for result in results):
                    raise _BatchRollback
        except _BatchRollback:
            return {
                "ok": False,
                "dry_run": False,
                "rolled_back": True,
                "results": results,
            }
        return {"ok": all(result["ok"] for result in results), "dry_run": False, "results": results}

    def desktop_test(self, arguments: dict) -> dict:
        action = str(arguments.get("action") or "status")
        if action == "logs":
            try:
                lines = max(1, min(500, int(arguments.get("lines") or 100)))
            except (TypeError, ValueError):
                lines = 100
            files = sorted(
                (data_dir() / "logs").glob("anyfile-*.log*"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            ) if (data_dir() / "logs").is_dir() else []
            if not files:
                return {"ok": False, "error": "还没有日志文件"}
            latest = files[0]
            try:
                content = latest.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError as exc:
                return {"ok": False, "error": f"读取日志失败：{exc}"}
            return {
                "ok": True,
                "path": str(latest),
                "lines": content[-lines:],
            }

        bridge = getattr(self.library, "desktop_bridge", None)
        if bridge is None:
            return {"ok": False, "error": "当前进程没有桌面命令桥"}
        if not getattr(bridge, "attached", False):
            return {"ok": False, "error": "桌面窗口未连接，请先打开 AnyFile"}

        args: dict = {}
        if action == "reveal":
            path_value = str(arguments.get("path") or "")
            file_id = str(arguments.get("file_id") or "")
            if not path_value and file_id:
                item = self.library.get(file_id)
                if not item:
                    return {"ok": False, "error": f"找不到文件：{file_id}"}
                path_value = str(item.get("path") or "")
            if not path_value:
                return {"ok": False, "error": "需要 file_id 或 path"}
            args["path"] = path_value
        return bridge.submit(action, args, timeout=15.0)

    def call(self, name: str, arguments: dict) -> dict:
        if name == "overview":
            return self.overview()
        if name == "list_roots":
            return self.list_roots()
        if name == "ui_action":
            return self.ui_action(arguments)
        if name == "desktop_test":
            return self.desktop_test(arguments)
        if name == "add_root":
            return self.add_root(arguments)
        if name == "update_root":
            return self.update_root(arguments)
        if name == "remove_root":
            return self.remove_root(arguments)
        if name == "scan_library":
            return self.scan_library(arguments)
        if name == "list_files":
            return self.list_files(arguments)
        if name == "apply_operations":
            return self.apply(
                arguments.get("operations") or [],
                bool(arguments.get("dry_run")),
            )
        if name == "create_category":
            return self.apply(
                [
                    {
                        "action": "create_category",
                        "name": arguments.get("name"),
                        "parent_id": arguments.get("parent_id"),
                        "is_group": bool(arguments.get("is_group")),
                        "extensions": arguments.get("extensions"),
                    }
                ]
            )
        if name == "update_category":
            return self.apply(
                [
                    {
                        "action": "update_category",
                        "id": arguments.get("id"),
                        "name": arguments.get("name"),
                        "extensions": arguments.get("extensions"),
                    }
                ]
            )
        if name == "move_category":
            return self.apply(
                [
                    {
                        "action": "move_category",
                        "id": arguments.get("id"),
                        "parent_id": arguments.get("parent_id"),
                    }
                ]
            )
        if name == "delete_category":
            return self.apply([{"action": "delete_category", "id": arguments.get("id")}])
        if name == "list_tags":
            return self.list_tags()
        if name == "create_tag_group":
            return self.apply(
                [{"action": "create_tag_group", "name": arguments.get("name")}]
            )
        if name == "rename_tag_group":
            return self.apply(
                [{"action": "rename_tag_group", "id": arguments.get("id"), "name": arguments.get("name")}]
            )
        if name == "delete_tag_group":
            return self.apply([{"action": "delete_tag_group", "id": arguments.get("id")}])
        if name == "create_tag":
            return self.apply(
                [
                    {
                        "action": "create_tag",
                        "name": arguments.get("name"),
                        "group_id": arguments.get("group_id"),
                    }
                ]
            )
        if name == "move_tag":
            return self.apply(
                [
                    {
                        "action": "move_tag",
                        "id": arguments.get("tag_id"),
                        "group_id": arguments.get("group_id"),
                    }
                ]
            )
        if name == "rename_tag":
            return self.apply(
                [{"action": "rename_tag", "id": arguments.get("id"), "name": arguments.get("name")}]
            )
        if name == "delete_tag":
            return self.apply([{"action": "delete_tag", "id": arguments.get("id")}])
        if name == "assign_category":
            return self.apply(
                [
                    {
                        "action": "assign_category",
                        "category_id": arguments.get("category_id"),
                        "file_ids": arguments.get("file_ids"),
                        "assign": bool(arguments.get("assign", True)),
                    }
                ]
            )
        if name == "assign_tag":
            return self.apply(
                [
                    {
                        "action": "assign_tag",
                        "tag_id": arguments.get("tag_id"),
                        "file_ids": arguments.get("file_ids"),
                        "assign": bool(arguments.get("assign", True)),
                    }
                ]
            )
        raise ValueError(f"未知工具：{name}")


def _send(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _result(message_id: Any, result: dict) -> None:
    _send({"jsonrpc": "2.0", "id": message_id, "result": result})


def _error(message_id: Any, code: int, message: str) -> None:
    _send({"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": message}})


def main() -> int:
    library = Library(media_root_from_env())
    library.ensure_root()
    organizer = Organizer(library)
    print(
        f"[anyfile-mcp] {SERVER_NAME} {SERVER_VERSION} data={data_dir()}",
        file=sys.stderr,
        flush=True,
    )

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error"},
                }
            )
            continue

        method = message.get("method")
        message_id = message.get("id")
        params = message.get("params") or {}

        if method == "initialize":
            requested = params.get("protocolVersion") or PROTOCOL_VERSION
            _result(
                message_id,
                {
                    "protocolVersion": requested
                    if requested in {"2024-11-05", "2025-03-26", "2025-06-18"}
                    else PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            )
        elif method == "notifications/initialized":
            continue
        elif method == "ping":
            _result(message_id, {})
        elif method == "tools/list":
            _result(message_id, {"tools": TOOLS})
        elif method == "tools/call":
            name = str(params.get("name") or "")
            arguments = params.get("arguments") or {}
            try:
                payload = organizer.call(name, arguments)
            except Exception as exc:  # noqa: BLE001
                _result(
                    message_id,
                    {
                        "content": [{"type": "text", "text": f"调用失败：{exc}"}],
                        "isError": True,
                    },
                )
                continue
            is_error = bool(isinstance(payload, dict) and payload.get("ok") is False)
            _result(
                message_id,
                {
                    "content": [
                        {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
                    ],
                    "structuredContent": payload,
                    "isError": is_error,
                },
            )
        elif method == "resources/list":
            _result(message_id, {"resources": []})
        elif method == "prompts/list":
            _result(message_id, {"prompts": []})
        elif method == "logging/setLevel":
            _result(message_id, {})
        elif message_id is not None:
            _error(message_id, -32601, f"Method not found: {method}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
