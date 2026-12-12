"""Agent API：给自动化 Agent 用来读取和整理自定义分类、标签。

所有接口都挂在 ``/api/agent`` 下，返回 JSON。默认只监听本机；
如果设置了环境变量 ``ANYFILE_AGENT_TOKEN``，则要求请求头带
``Authorization: Bearer <token>`` 或 ``X-Agent-Token: <token>``。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from flask import Blueprint, jsonify, request
from werkzeug.exceptions import HTTPException

from .library import Library

MAX_OPERATIONS = 50
MAX_FILES_PER_OPERATION = 1000


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalize_extensions(value: Any) -> str:
    if isinstance(value, str):
        parts = value.split(",")
    elif isinstance(value, list):
        parts = [str(part) for part in value]
    else:
        return ""
    cleaned = []
    for part in parts:
        ext = part.strip().lower().lstrip(".")
        if ext and ext not in cleaned:
            cleaned.append(ext)
    return ",".join(cleaned)


def _descendant_ids(nodes: list[dict], node_id: int) -> set[int]:
    children: dict[int | None, list[int]] = {}
    for node in nodes:
        children.setdefault(node["parent_id"], []).append(node["id"])
    result: set[int] = set()
    stack = [node_id]
    while stack:
        current = stack.pop()
        if current in result:
            continue
        result.add(current)
        stack.extend(children.get(current, []))
    return result


def _category_tree(nodes: list[dict], members: dict[int, list[str]], files: list[dict]) -> list[dict]:
    children: dict[int | None, list[dict]] = {}
    for node in nodes:
        children.setdefault(node["parent_id"], []).append(node)

    files_by_ext: dict[str, set[str]] = {}
    for item in files:
        files_by_ext.setdefault(item.get("ext", ""), set()).add(item["id"])

    direct: dict[int, set[str]] = {}
    for node in nodes:
        if node.get("is_group"):
            continue
        ids = set(members.get(node["id"], []))
        extensions = [
            part.strip().lower().lstrip(".")
            for part in str(node.get("extensions") or "").split(",")
            if part.strip()
        ]
        for extension in extensions:
            ids |= files_by_ext.get(extension, set())
        direct[node["id"]] = ids

    counts: dict[int, int] = {}

    def collect(node: dict) -> set[str]:
        ids = set(direct.get(node["id"], set()))
        for child in children.get(node["id"], []):
            ids |= collect(child)
        counts[node["id"]] = len(ids)
        return ids

    for root in children.get(None, []):
        collect(root)

    def build(parent_id: int | None) -> list[dict]:
        result = []
        for node in children.get(parent_id, []):
            result.append(
                {
                    "id": node["id"],
                    "name": node["name"],
                    "is_group": bool(node.get("is_group")),
                    "extensions": [
                        part.strip().lower().lstrip(".")
                        for part in str(node.get("extensions") or "").split(",")
                        if part.strip()
                    ],
                    "file_count": counts.get(node["id"], 0),
                    "children": build(node["id"]),
                }
            )
        return result

    return build(None)


def create_agent_api(library: Library) -> Blueprint:
    bp = Blueprint("agent_api", __name__, url_prefix="/api/agent")
    token = os.environ.get("ANYFILE_AGENT_TOKEN", "").strip()

    @bp.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):
        return jsonify(ok=False, error=exc.description), exc.code

    @bp.errorhandler(Exception)
    def _json_error(exc):
        return jsonify(ok=False, error=str(exc)), 500

    @bp.before_request
    def _check_token():
        if not token:
            return None
        provided = request.headers.get("X-Agent-Token", "").strip()
        authorization = request.headers.get("Authorization", "").strip()
        if authorization.lower().startswith("bearer "):
            provided = authorization[7:].strip()
        if provided != token:
            return jsonify(ok=False, error="unauthorized"), 401
        return None

    def _items_with_links() -> list[dict]:
        items = library.scan()
        tag_map = library.db.file_tag_map()
        category_map = library.db.category_file_map()
        file_category_map: dict[str, list[int]] = {}
        for category_id, file_ids in category_map.items():
            for file_id in file_ids:
                file_category_map.setdefault(file_id, []).append(category_id)
        tag_names = {tag["id"]: tag["name"] for tag in library.db.tags()}
        nodes = {node["id"]: node for node in library.db.category_nodes()}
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

    @bp.get("/manifest")
    def manifest():
        return jsonify(
            ok=True,
            name="AnyFile Agent API",
            version=1,
            auth="bearer" if token else "none",
            concepts={
                "basic_category": "按扩展名自动归类，由设置里的基础分类规则决定，不能手动给文件指定。",
                "custom_category": "数据库里的分类节点（id 为整数），可以手动给文件添加成员，也可以按扩展名自动匹配；is_group=true 的是分组，只能包含子分类。",
                "tag": "多选标签，一个文件可以有多个；与自定义分类相互独立。",
                "file_id": "扫描生成的文件 ID，路径变化后会变化；请从 /api/agent/files 获取。",
            },
            endpoints=[
                {"method": "GET", "path": "/api/agent/manifest", "description": "本清单"},
                {"method": "GET", "path": "/api/agent/overview", "description": "分类树、标签、数量概览"},
                {"method": "GET", "path": "/api/agent/files", "description": "按关键词/分类/标签/类型列出文件"},
                {"method": "GET", "path": "/api/agent/files/<file_id>", "description": "单个文件详情"},
                {"method": "GET", "path": "/api/agent/roots", "description": "资源目录列表"},
                {"method": "POST", "path": "/api/agent/roots", "description": "添加资源目录，Body: {path}"},
                {"method": "PUT", "path": "/api/agent/roots/<id>", "description": "显示/隐藏资源目录"},
                {"method": "DELETE", "path": "/api/agent/roots/<id>", "description": "移除资源目录（不删除磁盘文件）"},
                {"method": "GET", "path": "/api/agent/scan-status", "description": "扫描进度"},
                {"method": "POST", "path": "/api/agent/scan", "description": "触发扫描，Body: {refresh: true}"},
                {
                    "method": "POST",
                    "path": "/api/agent/apply",
                    "description": "批量执行整理操作，支持 dry_run",
                    "actions": [
                        "create_category",
                        "update_category",
                        "move_category",
                        "delete_category",
                        "create_tag",
                        "rename_tag",
                        "delete_tag",
                        "assign_category",
                        "assign_tag",
                    ],
                },
            ],
            limits={
                "operations_per_request": MAX_OPERATIONS,
                "files_per_operation": MAX_FILES_PER_OPERATION,
            },
            examples={
                "assign_category": {
                    "operations": [
                        {
                            "action": "assign_category",
                            "category_id": 3,
                            "file_ids": ["a1b2c3d4e5f6"],
                            "assign": True,
                        }
                    ]
                }
            },
        )

    @bp.get("/overview")
    def overview():
        files = _items_with_links()
        nodes = library.db.category_nodes()
        members = library.db.category_file_map()
        tags = library.db.tags()
        basic_counts: dict[str, int] = {category["key"]: 0 for category in library.basic_categories_payload()}
        for item in files:
            key = item.get("category") or item.get("kind")
            basic_counts[key] = basic_counts.get(key, 0) + 1
        tag_counts = {tag["id"]: 0 for tag in tags}
        for item in files:
            for tag_id in item["tag_ids"]:
                tag_counts[tag_id] = tag_counts.get(tag_id, 0) + 1
        return jsonify(
            ok=True,
            total_files=len(files),
            roots=library.roots_payload(),
            basic_categories=[
                {
                    "key": category["key"],
                    "name": category["name"],
                    "base": category["base"],
                    "extensions": category["extensions"],
                    "file_count": basic_counts.get(category["key"], 0),
                }
                for category in library.basic_categories_payload()
            ],
            custom_categories=_category_tree(nodes, members, files),
            tags=[
                {"id": tag["id"], "name": tag["name"], "file_count": tag_counts.get(tag["id"], 0)}
                for tag in tags
            ],
        )

    @bp.get("/files")
    def list_files():
        items = _items_with_links()
        query = (request.args.get("q") or "").strip().lower()
        compact_query = query.replace(" ", "")
        category = (request.args.get("category") or "").strip()
        tag_values = (request.args.get("tag") or request.args.get("tags") or "").strip()
        kind = (request.args.get("kind") or "").strip()
        try:
            limit = max(1, min(200, int(request.args.get("limit", 50))))
        except ValueError:
            limit = 50
        try:
            offset = max(0, int(request.args.get("offset", 0)))
        except ValueError:
            offset = 0

        nodes = {node["id"]: node for node in library.db.category_nodes()}
        members = library.db.category_file_map()
        selected_category_ids: set[int] = set()
        basic_key = ""
        if category:
            raw = category[7:] if category.startswith("custom:") else category
            if raw.isdigit() and int(raw) in nodes:
                selected_category_ids = _descendant_ids(list(nodes.values()), int(raw))
            elif category in {entry["key"] for entry in library.basic_categories_payload()}:
                basic_key = category
            else:
                return jsonify(ok=False, error="未知分类：" + category), 400

        tag_ids = set()
        for part in tag_values.split(","):
            part = part.strip()
            if part.isdigit():
                tag_ids.add(int(part))

        def matches_category(item: dict) -> bool:
            if basic_key:
                return (item.get("category") or item.get("kind")) == basic_key
            if not selected_category_ids:
                return True
            for category_id in selected_category_ids:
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
                haystack = f"{item['name']} {item['path']}".lower()
                pinyin_match = bool(compact_query) and (
                    compact_query in (item.get("pinyin") or "")
                    or compact_query in (item.get("pinyin_abbr") or "")
                )
                if query not in haystack and not pinyin_match:
                    continue
            if kind and item.get("kind") != kind:
                continue
            if not matches_category(item):
                continue
            if tag_ids and not tag_ids.intersection(item["tag_ids"]):
                continue
            filtered.append(item)

        filtered.sort(key=lambda entry: (entry.get("folder", "").lower(), entry.get("name", "").lower()))
        page = filtered[offset:offset + limit]
        return jsonify(
            ok=True,
            total=len(filtered),
            offset=offset,
            limit=limit,
            items=[
                {
                    "id": item["id"],
                    "name": item["name"],
                    "path": item["path"],
                    "folder": item.get("folder", ""),
                    "ext": item.get("ext", ""),
                    "kind": item.get("kind"),
                    "kind_label": item.get("kind_label"),
                    "category": item.get("category"),
                    "size": item.get("size", 0),
                    "mtime_text": item.get("mtime_text", ""),
                    "category_ids": item["category_ids"],
                    "categories": item["categories"],
                    "tag_ids": item["tag_ids"],
                    "tags": item["tags"],
                }
                for item in page
            ],
        )

    @bp.get("/files/<file_id>")
    def file_detail(file_id: str):
        item = library.get(file_id)
        if not item:
            return jsonify(ok=False, error="文件不存在"), 404
        item = dict(item)
        item["tag_ids"] = library.db.file_tag_ids(file_id)
        item["category_ids"] = library.db.file_category_ids(file_id)
        tags = {tag["id"]: tag["name"] for tag in library.db.tags()}
        nodes = {node["id"]: node for node in library.db.category_nodes()}
        item["tags"] = [tags.get(tag_id, "") for tag_id in item["tag_ids"]]
        item["categories"] = [
            nodes[category_id]["name"]
            for category_id in item["category_ids"]
            if category_id in nodes
        ]
        return jsonify(ok=True, item=item)

    @bp.get("/roots")
    def list_roots():
        return jsonify(ok=True, roots=library.roots_payload())

    @bp.post("/roots")
    def add_root():
        payload = request.get_json(silent=True) or {}
        raw = str(payload.get("path") or "").strip().strip('"')
        if not raw:
            return jsonify(ok=False, error="请输入文件夹路径"), 400
        path = Path(raw).expanduser()
        if not path.is_dir():
            return jsonify(ok=False, error="目录不存在或不可访问"), 400
        library.add_root(path, payload.get("filter"), bool(payload.get("dedupe")))
        return jsonify(ok=True, roots=library.roots_payload())

    @bp.put("/roots/<int:root_id>")
    def update_root(root_id: int):
        payload = request.get_json(silent=True) or {}
        changed = False
        hidden = payload.get("hidden")
        if isinstance(hidden, bool):
            if not library.set_root_hidden(root_id, hidden):
                return jsonify(ok=False, error="目录不存在"), 404
            changed = True
        if "filter" in payload:
            if not library.set_root_filter(root_id, payload.get("filter")):
                return jsonify(ok=False, error="目录不存在"), 404
            changed = True
        if isinstance(payload.get("dedupe"), bool):
            if not library.set_root_dedupe(root_id, payload["dedupe"]):
                return jsonify(ok=False, error="目录不存在"), 404
            changed = True
        if not changed:
            return jsonify(ok=False, error="hidden 或 filter 至少提供一个"), 400
        return jsonify(ok=True, roots=library.roots_payload())

    @bp.delete("/roots/<int:root_id>")
    def remove_root(root_id: int):
        if not library.remove_root(root_id):
            return jsonify(ok=False, error="目录不存在"), 404
        return jsonify(ok=True, roots=library.roots_payload())

    @bp.get("/scan-status")
    def scan_status():
        return jsonify(ok=True, status=library.scan_progress())

    @bp.post("/scan")
    def scan_now():
        payload = request.get_json(silent=True) or {}
        refresh = bool(payload.get("refresh") or request.args.get("refresh"))
        items = library.scan(force=refresh)
        return jsonify(ok=True, total=len(items), status=library.scan_progress())

    @bp.post("/apply")
    def apply_operations():
        library.scan()
        payload = request.get_json(silent=True) or {}
        operations = payload.get("operations")
        dry_run = bool(payload.get("dry_run"))
        if not isinstance(operations, list) or not operations:
            return jsonify(ok=False, error="operations 必须是非空数组"), 400
        if len(operations) > MAX_OPERATIONS:
            return jsonify(ok=False, error=f"一次最多 {MAX_OPERATIONS} 个操作"), 400

        nodes = {node["id"]: node for node in library.db.category_nodes()}
        tags = {tag["id"]: tag for tag in library.db.tags()}
        errors: list[dict] = []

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
                    parent = nodes.get(int(parent_id)) if str(parent_id).isdigit() else None
                    if not parent or not parent.get("is_group"):
                        errors.append({"index": index, "error": "parent_id 必须是已存在的分组"})
            elif action == "update_category":
                node_id = _as_int(operation.get("id"))
                if node_id not in nodes:
                    errors.append({"index": index, "error": "分类不存在"})
                if not name and "extensions" not in operation:
                    errors.append({"index": index, "error": "需要 name 或 extensions"})
            elif action == "move_category":
                node_id = _as_int(operation.get("id"))
                if node_id not in nodes:
                    errors.append({"index": index, "error": "分类不存在"})
                parent_id = operation.get("parent_id")
                if parent_id is not None:
                    parent = nodes.get(_as_int(parent_id))
                    if not parent or not parent.get("is_group"):
                        errors.append({"index": index, "error": "parent_id 必须是已存在的分组"})
            elif action == "delete_category":
                if _as_int(operation.get("id")) not in nodes:
                    errors.append({"index": index, "error": "分类不存在"})
            elif action in {"create_tag", "rename_tag"}:
                if not name:
                    errors.append({"index": index, "error": "标签名称不能为空"})
                if action == "rename_tag" and _as_int(operation.get("id")) not in tags:
                    errors.append({"index": index, "error": "标签不存在"})
            elif action == "delete_tag":
                if _as_int(operation.get("id")) not in tags:
                    errors.append({"index": index, "error": "标签不存在"})
            elif action in {"assign_category", "assign_tag"}:
                file_ids = operation.get("file_ids")
                if not isinstance(file_ids, list) or not file_ids:
                    errors.append({"index": index, "error": "file_ids 不能为空"})
                elif len(file_ids) > MAX_FILES_PER_OPERATION:
                    errors.append({"index": index, "error": "file_ids 过多"})
                else:
                    for file_id in file_ids:
                        if not library.get(str(file_id)):
                            errors.append({"index": index, "error": f"文件不存在：{file_id}"})
                            break
                if action == "assign_category":
                    node = nodes.get(_as_int(operation.get("category_id")))
                    if not node or node.get("is_group"):
                        errors.append({"index": index, "error": "category_id 必须是已存在的分类（非分组）"})
                else:
                    if _as_int(operation.get("tag_id")) not in tags:
                        errors.append({"index": index, "error": "标签不存在"})
            else:
                errors.append({"index": index, "error": f"未知 action：{action}"})

        if errors:
            return jsonify(ok=False, dry_run=dry_run, errors=errors), 400

        plan = [
            {
                "index": index,
                "action": operation.get("action"),
                "summary": operation.get("name") or operation.get("id") or "",
            }
            for index, operation in enumerate(operations)
        ]
        if dry_run:
            return jsonify(ok=True, dry_run=True, plan=plan)

        results = []
        for index, operation in enumerate(operations):
            action = operation.get("action")
            result: dict = {"index": index, "action": action, "ok": True}
            try:
                if action == "create_category":
                    parent_id = operation.get("parent_id")
                    category_id = library.db.add_category_node(
                        _as_int(parent_id) if parent_id is not None else None,
                        str(operation.get("name") or "").strip(),
                        _normalize_extensions(operation.get("extensions")),
                        bool(operation.get("is_group")),
                    )
                    result.update(id=category_id)
                elif action == "update_category":
                    library.db.update_category_node(
                        _as_int(operation["id"]),
                        str(operation["name"]).strip() if operation.get("name") else None,
                        _normalize_extensions(operation["extensions"])
                        if "extensions" in operation
                        else None,
                    )
                elif action == "move_category":
                    parent_id = operation.get("parent_id")
                    if not library.db.move_category_node(
                        _as_int(operation["id"]),
                        _as_int(parent_id) if parent_id is not None else None,
                    ):
                        raise ValueError("无法移动分类：目标必须是分组，且不能移动到自身或子级")
                elif action == "delete_category":
                    library.db.delete_category_node(_as_int(operation["id"]))
                elif action == "create_tag":
                    result.update(id=library.db.add_tag(str(operation["name"]).strip()))
                elif action == "rename_tag":
                    library.db.rename_tag(_as_int(operation["id"]), str(operation["name"]).strip())
                elif action == "delete_tag":
                    library.db.delete_tag(_as_int(operation["id"]))
                elif action == "assign_category":
                    assign = bool(operation.get("assign", True))
                    category_id = _as_int(operation["category_id"])
                    updated = 0
                    for file_id in operation["file_ids"]:
                        if assign:
                            if library.db.add_file_to_category(category_id, str(file_id)):
                                updated += 1
                        else:
                            library.db.remove_file_from_category(category_id, str(file_id))
                            updated += 1
                    result.update(count=updated)
                elif action == "assign_tag":
                    assign = bool(operation.get("assign", True))
                    tag_id = _as_int(operation["tag_id"])
                    updated = 0
                    for file_id in operation["file_ids"]:
                        if assign:
                            if library.db.add_file_tag(str(file_id), tag_id):
                                updated += 1
                        else:
                            library.db.remove_file_tag(str(file_id), tag_id)
                            updated += 1
                    result.update(count=updated)
            except Exception as exc:  # noqa: BLE001
                result.update(ok=False, error=str(exc))
            results.append(result)

        return jsonify(ok=all(result["ok"] for result in results), dry_run=False, results=results)

    return bp
