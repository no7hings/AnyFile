"""AnyFile Flask 应用：页面 + 文件库 API。"""

from __future__ import annotations

__version__ = "1.0.0"

import hashlib
import json
import threading
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, Response, abort, jsonify, request, send_file, send_from_directory

from .config import ASSET_DIR, KIND_LABELS, data_dir, media_root_from_env
from .content_search import ContentSearchManager
from .documents import (
    DOCUMENT_EXTENSIONS,
    TEXT_CHUNK_DEFAULT,
    TEXT_CHUNK_MAX,
    TEXT_EXTENSIONS,
    extract_document,
    read_text_chunk,
    text_format,
)
from .library import Library, placeholder_svg
from .spaces import SpaceManager


def origin_allowed(origin: str | None, host: str, fetch_site: str | None) -> bool:
    """本地服务的写请求只接受同源浏览器或无 Origin 的原生/MCP 客户端。"""
    if fetch_site == "cross-site":
        return False
    if not origin:
        return True
    if origin == "null":
        return False
    origin_host = urlsplit(origin).netloc.lower()
    return bool(origin_host) and origin_host == str(host or "").lower()


def clean_quick_views(library) -> list[str]:
    """移除已删除分类/标签的快速查看项，空列表时恢复默认基础分类。"""
    db = library.db
    categories = library.basic_categories_payload()
    valid = {category["key"] for category in categories}
    for node in db.category_nodes():
        if not node.get("is_group"):
            valid.add(f"custom:{node['id']}")
    for tag in db.tags():
        valid.add(f"tag:{tag['id']}")
    for mode in db.quick_views():
        if mode not in valid:
            db.remove_quick_view(mode)
    if not db.quick_views():
        preferred = {"video", "image", "audio", "document", "other"}
        for category in categories:
            if category["key"] in preferred:
                db.add_quick_view(category["key"])
    return db.quick_views()


def basic_labels(library) -> dict[str, str]:
    return {
        category["key"]: category["name"]
        for category in library.basic_categories_payload()
    }


def category_tree(nodes: list[dict], file_map: dict[int, list[str]] | None = None) -> list[dict]:
    file_map = file_map or {}
    by_parent: dict[int | None, list[dict]] = {}
    for node in nodes:
        by_parent.setdefault(node["parent_id"], []).append(node)

    def build(parent_id: int | None) -> list[dict]:
        result = []
        for node in by_parent.get(parent_id, []):
            extensions = [
                part.strip().lower().lstrip(".")
                for part in str(node["extensions"]).split(",")
                if part.strip()
            ]
            result.append({
                "id": node["id"],
                "name": node["name"],
                "extensions": extensions,
                "is_group": bool(node.get("is_group")),
                "file_ids": file_map.get(node["id"], []),
                "children": build(node["id"]),
            })
        return result

    return build(None)


def create_app(root: Path | None = None) -> Flask:
    app = Flask(
        __name__,
        static_folder=str(ASSET_DIR / "static"),
        template_folder=str(ASSET_DIR / "templates"),
    )
    app.json.ensure_ascii = False
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

    @app.before_request
    def guard_state_changing_requests():
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return None
        if not (request.path.startswith("/api/") or request.path == "/mcp"):
            return None
        if origin_allowed(
            request.headers.get("Origin"),
            request.host,
            request.headers.get("Sec-Fetch-Site"),
        ):
            return None
        return jsonify(ok=False, error="拒绝跨站请求"), 403

    media_root = Path(root).expanduser().resolve() if root else media_root_from_env()
    library = SpaceManager(initial_root=media_root)
    app.extensions["library"] = library
    content_search = ContentSearchManager(lambda: library.current)
    app.extensions["content_search"] = content_search

    from .agent import create_agent_api

    app.register_blueprint(create_agent_api(library))

    from .mcp_http import register_mcp_routes

    register_mcp_routes(app, library)

    # ------------------------------------------------------------------ 页面

    def static_version() -> str:
        latest = 0
        for path in (ASSET_DIR / "static").rglob("*"):
            if path.is_file():
                try:
                    latest = max(latest, int(path.stat().st_mtime))
                except OSError:
                    continue
        return str(latest)

    @app.get("/")
    def index():
        # 页面里的 {{ }} 属于 Vue，不能交给 Jinja；这里手动给静态资源加版本号
        html = (Path(app.template_folder) / "index.html").read_text(encoding="utf-8")
        version = static_version()
        for asset in (
            "/static/css/style.css",
            "/static/vendor/vue.global.prod.js",
            "/static/js/app.js",
        ):
            html = html.replace(f'"{asset}"', f'"{asset}?v={version}"')
        response = Response(html, mimetype="text/html")
        response.headers["Cache-Control"] = "no-store"
        return response

    # ------------------------------------------------------------------ API

    @app.get("/api/ui/commands/next")
    def api_next_ui_command():
        command = library.db.claim_ui_command()
        return jsonify(ok=True, command=command)

    @app.post("/api/ui/commands/<int:command_id>/result")
    def api_finish_ui_command(command_id: int):
        payload = request.get_json(silent=True) or {}
        library.db.finish_ui_command(
            command_id,
            bool(payload.get("ok")),
            payload.get("result") if isinstance(payload.get("result"), dict) else {},
        )
        return jsonify(ok=True)

    @app.get("/api/revision")
    def api_revision():
        def signature(value) -> str:
            payload = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
            return hashlib.sha1(payload.encode("utf-8")).hexdigest()

        return jsonify(
            revision=library.db.content_revision(),
            categories=signature(
                {
                    "nodes": library.db.category_nodes(),
                    "files": library.db.category_file_map(),
                    "basic": library.basic_categories_payload(),
                }
            ),
            tags=signature(
                {
                    "tags": library.db.tags(),
                    "groups": library.db.tag_groups(),
                }
            ),
        )

    @app.post("/api/content-search")
    def api_content_search_start():
        payload = request.get_json(silent=True) or {}
        try:
            job = content_search.start(
                str(payload.get("query") or ""),
                case_sensitive=bool(payload.get("case_sensitive")),
                max_results=int(payload.get("max_results") or 100),
            )
        except (TypeError, ValueError) as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, job=job)

    @app.get("/api/content-search/<job_id>")
    def api_content_search_status(job_id: str):
        try:
            job = content_search.snapshot(
                job_id,
                include_results=True,
            )
        except KeyError:
            return jsonify(ok=False, error="搜索任务不存在"), 404
        return jsonify(ok=True, job=job)

    @app.post("/api/content-search/<job_id>/cancel")
    def api_content_search_cancel(job_id: str):
        try:
            job = content_search.cancel(job_id)
        except KeyError:
            return jsonify(ok=False, error="搜索任务不存在"), 404
        return jsonify(ok=True, job=job)

    @app.get("/api/health")
    def health():
        return jsonify(
            ok=True,
            root=str(library.root),
            exists=library.root.is_dir(),
            data_dir=str(data_dir()),
            mcp="/mcp",
            mcp_url=f"{request.host_url.rstrip('/')}/mcp",
        )

    @app.get("/api/spaces")
    def api_spaces():
        return jsonify(
            ok=True,
            spaces=library.list_spaces(),
            active=library.active_id,
            active_name=library.active_name(),
        )

    @app.post("/api/spaces")
    def api_create_space():
        payload = request.get_json(silent=True) or {}
        try:
            space = library.create_space(str(payload.get("name") or ""))
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, space=space, spaces=library.list_spaces())

    @app.put("/api/spaces/<space_id>")
    def api_rename_space(space_id: str):
        payload = request.get_json(silent=True) or {}
        try:
            space = library.rename_space(space_id, str(payload.get("name") or ""))
        except KeyError:
            return jsonify(ok=False, error="空间不存在"), 404
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(
            ok=True,
            space=space,
            spaces=library.list_spaces(),
            active_name=library.active_name(),
        )

    @app.delete("/api/spaces/<space_id>")
    def api_delete_space(space_id: str):
        try:
            result = library.delete_space(space_id)
        except KeyError:
            return jsonify(ok=False, error="空间不存在"), 404
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        content_search.cancel_all()
        return jsonify(
            ok=True,
            active=result["active"],
            active_name=result["active_name"],
            spaces=library.list_spaces(),
        )

    @app.post("/api/spaces/<space_id>/activate")
    def api_activate_space(space_id: str):
        try:
            space = library.activate(space_id)
        except KeyError:
            return jsonify(ok=False, error="空间不存在"), 404
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        content_search.cancel_all()
        return jsonify(
            ok=True,
            space=space,
            spaces=library.list_spaces(),
            active_name=library.active_name(),
        )

    @app.get("/api/files")
    def api_files():
        refresh = request.args.get("refresh", "").lower() in {"1", "true", "yes"}
        items = library.scan(force=refresh)
        tag_map = library.db.file_tag_map()
        category_map = library.db.category_file_map()
        favorite_ids = library.db.favorite_ids()
        file_categories: dict[str, list[int]] = {}
        for category_id, file_ids in category_map.items():
            for file_id in file_ids:
                file_categories.setdefault(file_id, []).append(category_id)
        for item in items:
            item["tag_ids"] = tag_map.get(item["id"], [])
            item["category_ids"] = file_categories.get(item["id"], [])
            item["favorite"] = item["id"] in favorite_ids
        total_size = sum(item["size"] for item in items)
        roots = library.roots_payload()
        visible_roots = [root for root in roots if not root.get("hidden")]
        return jsonify(
            roots=roots,
            root=visible_roots[0]["path"] if visible_roots else "",
            exists=any(root["exists"] for root in visible_roots),
            count=len(items),
            total_size=total_size,
            scanned_at=library.scanned_at_text,
            items=items,
        )

    @app.after_request
    def api_no_store(response):
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/scan-status")
    def api_scan_status():
        return jsonify(library.scan_progress())

    @app.get("/api/ui-state")
    def api_ui_state():
        raw = library.db.get_setting("ui")
        state = {}
        if raw:
            try:
                parsed = json.loads(raw)
                state = parsed if isinstance(parsed, dict) else {}
            except ValueError:
                state = {}
        return jsonify(state=state)

    @app.put("/api/ui-state")
    def api_save_ui_state():
        payload = request.get_json(silent=True) or {}
        state = payload.get("state", payload)
        if not isinstance(state, dict):
            return jsonify(ok=False, error="state 必须是对象"), 400
        library.db.set_setting("ui", json.dumps(state, ensure_ascii=False))
        return jsonify(ok=True)

    @app.get("/api/basic-categories")
    def api_basic_categories():
        return jsonify(categories=library.basic_categories_payload())

    @app.get("/api/default-apps")
    def api_default_apps():
        return jsonify(
            apps=library.default_apps(),
            categories=library.basic_categories_payload(),
        )

    @app.put("/api/default-apps")
    def api_update_default_apps():
        payload = request.get_json(silent=True) or {}
        apps = payload.get("apps")
        if not isinstance(apps, dict):
            return jsonify(ok=False, error="apps 必须是对象"), 400
        return jsonify(ok=True, apps=library.set_default_apps(apps))

    @app.put("/api/basic-categories")
    def api_update_basic_categories():
        payload = request.get_json(silent=True) or {}
        categories = payload.get("categories")
        if not isinstance(categories, list):
            return jsonify(ok=False, error="categories 必须是数组"), 400
        updated = library.update_basic_categories(categories)
        return jsonify(ok=True, categories=updated)

    @app.get("/api/basic-extensions")
    def api_basic_extensions():
        return jsonify(extensions=library.extensions_payload())

    @app.put("/api/basic-extensions")
    def api_update_basic_extensions():
        payload = request.get_json(silent=True) or {}
        extensions = payload.get("extensions")
        if not isinstance(extensions, dict):
            return jsonify(ok=False, error="extensions 必须是对象"), 400
        library.update_extensions(extensions)
        return jsonify(ok=True, extensions=library.extensions_payload())

    @app.get("/api/basic-labels")
    def api_basic_labels():
        return jsonify(labels=basic_labels(library))

    @app.put("/api/basic-labels")
    def api_update_basic_labels():
        payload = request.get_json(silent=True) or {}
        labels = basic_labels(library)
        updates = payload.get("labels")
        if isinstance(updates, dict):
            candidates = updates
        else:
            kind = str(payload.get("kind") or "")
            name = str(payload.get("name") or "").strip()
            candidates = {kind: name}
        changed = False
        for kind, value in candidates.items():
            if kind in labels and isinstance(value, str) and value.strip():
                changed = True
        if not changed:
            return jsonify(ok=False, error="没有可更新的名称"), 400
        library.update_basic_labels(candidates)
        return jsonify(ok=True, labels=basic_labels(library))

    @app.get("/api/categories")
    def api_categories():
        return jsonify(tree=category_tree(library.db.category_nodes(), library.db.category_file_map()))

    @app.post("/api/categories")
    def api_add_category():
        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify(ok=False, error="分类名称不能为空"), 400

        parent_raw = payload.get("parent_id")
        parent_id = None
        if parent_raw not in (None, "", "null"):
            try:
                parent_id = int(parent_raw)
            except (TypeError, ValueError):
                return jsonify(ok=False, error="上级分类无效"), 400
            known = {node["id"] for node in library.db.category_nodes()}
            if parent_id not in known:
                return jsonify(ok=False, error="上级分类不存在"), 400

        raw_extensions = payload.get("extensions") or ""
        if isinstance(raw_extensions, list):
            parts = raw_extensions
        else:
            parts = str(raw_extensions).split(",")
        extensions: list[str] = []
        for part in parts:
            ext = str(part).strip().lower().lstrip(".")
            if ext and ext not in extensions:
                extensions.append(ext)

        is_group = payload.get("is_group")
        if is_group is None:
            is_group = not extensions
        category_id = library.db.add_category_node(
            parent_id, name, ",".join(extensions), bool(is_group)
        )
        return jsonify(
            ok=True,
            id=category_id,
            tree=category_tree(library.db.category_nodes(), library.db.category_file_map()),
        )

    @app.put("/api/categories/<int:node_id>")
    def api_rename_category(node_id: int):
        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify(ok=False, error="分类名称不能为空"), 400
        if not library.db.rename_category_node(node_id, name):
            return jsonify(ok=False, error="分类不存在"), 404
        return jsonify(
            ok=True,
            tree=category_tree(library.db.category_nodes(), library.db.category_file_map()),
        )

    @app.put("/api/categories/<int:node_id>/move")
    def api_move_category(node_id: int):
        payload = request.get_json(silent=True) or {}
        parent_id = payload.get("parent_id")
        if parent_id is not None:
            try:
                parent_id = int(parent_id)
            except (TypeError, ValueError):
                return jsonify(ok=False, error="parent_id 必须是整数或 null"), 400
        if not library.db.move_category_node(node_id, parent_id):
            return jsonify(ok=False, error="无法移动：目标必须是分组，且不能移动到自身子级"), 400
        return jsonify(
            ok=True,
            tree=category_tree(library.db.category_nodes(), library.db.category_file_map()),
        )

    @app.delete("/api/categories/<int:node_id>")
    def api_delete_category(node_id: int):
        if not library.db.delete_category_node(node_id):
            return jsonify(ok=False, error="分类不存在"), 404
        return jsonify(
            ok=True,
            tree=category_tree(library.db.category_nodes(), library.db.category_file_map()),
        )

    def tag_payload() -> dict:
        return {"tags": library.db.tags(), "groups": library.db.tag_groups()}

    def parse_group_id(payload: dict):
        if "group_id" not in payload:
            return None, False
        value = payload.get("group_id")
        if value in (None, ""):
            return None, True
        try:
            return int(value), True
        except (TypeError, ValueError):
            raise ValueError("分组 ID 无效")

    @app.get("/api/tags")
    def api_tags():
        return jsonify(**tag_payload())

    @app.get("/api/tag-groups")
    def api_tag_groups():
        return jsonify(ok=True, groups=library.db.tag_groups())

    @app.post("/api/tag-groups")
    def api_add_tag_group():
        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify(ok=False, error="分组名称不能为空"), 400
        group_id = library.db.add_tag_group(name)
        return jsonify(ok=True, id=group_id, **tag_payload())

    @app.put("/api/tag-groups/<int:group_id>")
    def api_rename_tag_group(group_id: int):
        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify(ok=False, error="分组名称不能为空"), 400
        for group in library.db.tag_groups():
            if group["id"] != group_id and group["name"] == name:
                return jsonify(ok=False, error="已有同名标签分组"), 409
        if not library.db.rename_tag_group(group_id, name):
            return jsonify(ok=False, error="标签分组不存在"), 404
        return jsonify(ok=True, **tag_payload())

    @app.delete("/api/tag-groups/<int:group_id>")
    def api_delete_tag_group(group_id: int):
        if not library.db.delete_tag_group(group_id):
            return jsonify(ok=False, error="标签分组不存在"), 404
        return jsonify(ok=True, **tag_payload())

    @app.post("/api/tags")
    def api_add_tag():
        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify(ok=False, error="标签名称不能为空"), 400
        try:
            group_id, _ = parse_group_id(payload)
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        if group_id is not None and not any(
            group["id"] == group_id for group in library.db.tag_groups()
        ):
            return jsonify(ok=False, error="标签分组不存在"), 404
        tag_id = library.db.add_tag(name, group_id)
        return jsonify(ok=True, id=tag_id, **tag_payload())

    @app.put("/api/tags/<int:tag_id>")
    def api_update_tag(tag_id: int):
        payload = request.get_json(silent=True) or {}
        changed = False
        name = str(payload.get("name") or "").strip()
        if name:
            for tag in library.db.tags():
                if tag["id"] != tag_id and tag["name"] == name:
                    return jsonify(ok=False, error="已有同名标签"), 409
            if not library.db.rename_tag(tag_id, name):
                return jsonify(ok=False, error="标签不存在"), 404
            changed = True
        try:
            group_id, has_group = parse_group_id(payload)
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        if has_group:
            if not library.db.set_tag_group(tag_id, group_id):
                return jsonify(ok=False, error="标签或分组不存在"), 404
            changed = True
        if not changed:
            return jsonify(ok=False, error="没有需要更新的内容"), 400
        return jsonify(ok=True, **tag_payload())

    @app.delete("/api/tags/<int:tag_id>")
    def api_delete_tag(tag_id: int):
        if not library.db.delete_tag(tag_id):
            return jsonify(ok=False, error="标签不存在"), 404
        return jsonify(ok=True, **tag_payload())

    @app.post("/api/files/<file_id>/tags")
    def api_add_file_tag(file_id: str):
        payload = request.get_json(silent=True) or {}
        try:
            tag_id = int(payload.get("tag_id") or 0)
        except (TypeError, ValueError):
            return jsonify(ok=False, error="tag_id 必须是整数"), 400
        if not library.get(file_id):
            return jsonify(ok=False, error="文件不存在"), 404
        if not library.db.add_file_tag(file_id, tag_id):
            return jsonify(ok=False, error="标签不存在"), 404
        return jsonify(ok=True)

    @app.post("/api/files/tags")
    def api_batch_file_tags():
        payload = request.get_json(silent=True) or {}
        try:
            tag_id = int(payload.get("tag_id") or 0)
        except (TypeError, ValueError):
            return jsonify(ok=False, error="tag_id 必须是整数"), 400
        file_ids = payload.get("file_ids") or []
        assign = bool(payload.get("assign", True))
        if not isinstance(file_ids, list) or not file_ids:
            return jsonify(ok=False, error="没有选中文件"), 400
        if len(file_ids) > 500:
            return jsonify(ok=False, error="一次最多处理 500 个文件"), 400
        if assign and not any(tag["id"] == tag_id for tag in library.db.tags()):
            return jsonify(ok=False, error="标签不存在"), 404
        updated = 0
        for file_id in file_ids:
            if not isinstance(file_id, str) or not library.get(file_id):
                continue
            if assign:
                if library.db.add_file_tag(file_id, tag_id):
                    updated += 1
            else:
                library.db.remove_file_tag(file_id, tag_id)
                updated += 1
        return jsonify(ok=True, count=updated)

    @app.delete("/api/files/<file_id>/tags/<int:tag_id>")
    def api_remove_file_tag(file_id: str, tag_id: int):
        library.db.remove_file_tag(file_id, tag_id)
        return jsonify(ok=True)

    @app.get("/api/quick-views")
    def api_quick_views():
        return jsonify(views=clean_quick_views(library))

    @app.post("/api/quick-views")
    def api_add_quick_view():
        payload = request.get_json(silent=True) or {}
        mode = str(payload.get("mode") or "").strip()
        if not mode:
            return jsonify(ok=False, error="mode 不能为空"), 400
        library.db.add_quick_view(mode)
        return jsonify(ok=True, views=clean_quick_views(library))

    @app.post("/api/quick-views/remove")
    def api_remove_quick_view():
        payload = request.get_json(silent=True) or {}
        mode = str(payload.get("mode") or "").strip()
        library.db.remove_quick_view(mode)
        return jsonify(ok=True, views=clean_quick_views(library))

    @app.get("/api/roots")
    def api_roots():
        return jsonify(roots=library.roots_payload())

    @app.post("/api/roots")
    def api_add_root():
        payload = request.get_json(silent=True) or {}
        raw = str(payload.get("path") or "").strip().strip('"')
        if not raw:
            return jsonify(ok=False, error="请输入文件夹路径"), 400
        path = Path(raw).expanduser()
        if not path.is_dir():
            return jsonify(ok=False, error="目录不存在或不可访问"), 400
        try:
            library.add_root(path, payload.get("filter"), bool(payload.get("dedupe")))
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 409
        return jsonify(ok=True, roots=library.roots_payload())

    @app.put("/api/roots/<int:root_id>")
    def api_update_root(root_id: int):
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

    @app.delete("/api/roots/<int:root_id>")
    def api_remove_root(root_id: int):
        if not library.remove_root(root_id):
            return jsonify(ok=False, error="目录不存在"), 404
        return jsonify(ok=True, roots=library.roots_payload())

    @app.get("/api/file/<file_id>")
    def api_file(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        payload = dict(item)
        payload["category_ids"] = library.db.file_category_ids(file_id)
        payload["tag_ids"] = library.db.file_tag_ids(file_id)
        payload["favorite"] = file_id in library.db.favorite_ids()
        return jsonify(payload)

    @app.put("/api/file/<file_id>/favorite")
    def api_set_file_favorite(file_id: str):
        if not library.get(file_id):
            return jsonify(ok=False, error="文件不存在"), 404
        payload = request.get_json(silent=True) or {}
        favorite = bool(payload.get("favorite", True))
        if not library.db.set_favorite(file_id, favorite):
            return jsonify(ok=False, error="文件不存在"), 404
        return jsonify(ok=True, file_id=file_id, favorite=favorite)

    @app.post("/api/files/favorite")
    def api_set_files_favorite():
        payload = request.get_json(silent=True) or {}
        raw_ids = payload.get("file_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            return jsonify(ok=False, error="没有选中文件"), 400
        if len(raw_ids) > 500:
            return jsonify(ok=False, error="一次最多处理 500 个文件"), 400
        favorite = bool(payload.get("favorite", True))
        file_ids = [str(value) for value in raw_ids if isinstance(value, str) and value]
        updated = 0
        for file_id in file_ids:
            if library.get(file_id) and library.db.set_favorite(file_id, favorite):
                updated += 1
        return jsonify(ok=True, favorite=favorite, count=updated)

    @app.post("/api/categories/<int:node_id>/files")
    def api_add_file_category(node_id: int):
        payload = request.get_json(silent=True) or {}
        file_ids = payload.get("file_ids")
        if isinstance(file_ids, list):
            ids = [str(value) for value in file_ids if str(value)]
        else:
            ids = [str(payload.get("file_id") or "")]
        ids = [file_id for file_id in ids if file_id and library.get(file_id)]
        if not ids:
            return jsonify(ok=False, error="文件不存在"), 404
        assign = bool(payload.get("assign", True))
        for file_id in ids:
            if assign:
                if not library.db.add_file_to_category(node_id, file_id):
                    return jsonify(ok=False, error="只能添加到分类，不能添加到分组"), 400
            else:
                library.db.remove_file_from_category(node_id, file_id)
        return jsonify(
            ok=True,
            count=len(ids),
            tree=category_tree(library.db.category_nodes(), library.db.category_file_map()),
        )

    @app.delete("/api/categories/<int:node_id>/files/<file_id>")
    def api_remove_file_category(node_id: int, file_id: str):
        library.db.remove_file_from_category(node_id, file_id)
        return jsonify(
            ok=True,
            tree=category_tree(library.db.category_nodes(), library.db.category_file_map()),
        )

    @app.put("/api/file/<file_id>/alias")
    def api_set_file_alias(file_id: str):
        payload = request.get_json(silent=True) or {}
        alias = " ".join(str(payload.get("alias") or "").split()).strip()
        if len(alias) > 200:
            return jsonify(ok=False, error="别名最多 200 个字符"), 400
        if not library.get(file_id):
            return jsonify(ok=False, error="文件不存在"), 404
        if alias:
            library.db.set_alias(file_id, alias)
        else:
            library.db.remove_alias(file_id)
        library.invalidate()
        return jsonify(ok=True, alias=alias)

    @app.put("/api/file/<file_id>/note")
    def api_set_file_note(file_id: str):
        payload = request.get_json(silent=True) or {}
        note = str(payload.get("note") or "")
        if len(note) > 5000:
            return jsonify(ok=False, error="备注最多 5000 个字符"), 400
        if not library.get(file_id):
            return jsonify(ok=False, error="文件不存在"), 404
        saved = library.set_note(file_id, note)
        return jsonify(ok=True, note=saved)

    @app.delete("/api/file/<file_id>")
    def api_delete_file(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        path = Path(item["path"])
        if not path.is_file():
            return jsonify(ok=False, error="文件不存在"), 404
        if not library.delete_file(path):
            return jsonify(ok=False, error="删除失败（可能被占用）"), 500
        library.scan(force=True)
        return jsonify(ok=True)

    @app.get("/api/thumb/<file_id>")
    def api_thumb(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)

        thumb = library.ensure_thumbnail(item)
        if thumb is not None:
            response = send_file(thumb, mimetype="image/jpeg", conditional=True, max_age=31536000)
            response.cache_control.public = True
            response.cache_control.immutable = True
            return response

        svg = placeholder_svg(item.get("kind", "other"), item.get("ext", ""))
        return Response(
            svg,
            mimetype="image/svg+xml",
            headers={"Cache-Control": "public, max-age=300"},
        )

    @app.get("/api/preview/<file_id>")
    def api_preview(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        path = Path(item["path"])
        if not path.is_file():
            abort(404)
        preview = library.preview_path(item)
        if preview.is_file() and preview.stat().st_size > 0:
            return send_file(
                preview,
                mimetype="image/jpeg",
                conditional=True,
                max_age=31536000,
            )
        # 首次预览最多等 0.8 秒生成缩放图；超时则先显示原图，后台继续生成
        done = threading.Event()

        def generate_preview() -> None:
            try:
                library.ensure_preview(dict(item))
            finally:
                done.set()

        threading.Thread(target=generate_preview, daemon=True).start()
        done.wait(0.8)
        if preview.is_file() and preview.stat().st_size > 0:
            return send_file(
                preview,
                mimetype="image/jpeg",
                conditional=True,
                max_age=31536000,
            )
        return send_file(path, mimetype=item["mime"], conditional=True)

    @app.get("/api/raw/<file_id>")
    def api_raw(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        path = Path(item["path"])
        if not path.is_file():
            abort(404)
        return send_file(
            path,
            mimetype=item["mime"],
            download_name=item["name"],
            as_attachment=False,
            conditional=True,
        )

    @app.get("/api/stream/<file_id>")
    def api_stream(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        path = Path(item["path"])
        if not path.is_file():
            abort(404)
        response = send_file(path, mimetype=item["mime"], conditional=True, max_age=0)
        response.headers["Accept-Ranges"] = "bytes"
        return response

    TEXT_PREVIEW_EXTENSIONS = {
        "txt", "md", "markdown", "log", "json", "js", "mjs", "ts", "tsx",
        "css", "scss", "html", "htm", "xml", "yaml", "yml", "ini", "toml",
        "csv", "tsv", "py", "java", "c", "h", "cpp", "hpp", "cs", "rs",
        "go", "sh", "bat", "cmd", "ps1", "sql", "conf", "cfg", "properties",
        "srt", "ass", "vtt",
    }

    @app.get("/api/text/<file_id>")
    def api_text(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        path = Path(item["path"])
        if not path.is_file():
            abort(404)
        extension = str(item.get("ext") or path.suffix.lstrip(".")).lower()
        if extension not in TEXT_PREVIEW_EXTENSIONS:
            return jsonify(ok=False, error="不是可预览的文本文件"), 415
        limit = 1024 * 1024
        try:
            size = path.stat().st_size
            with path.open("rb") as handle:
                raw = handle.read(limit)
        except OSError:
            return jsonify(ok=False, error="无法读取文件"), 500
        if b"\x00" in raw[:4096]:
            return jsonify(ok=False, error="文件包含二进制内容"), 415
        decoded = None
        for encoding in ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1"):
            try:
                decoded = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            decoded = raw.decode("utf-8", errors="replace")
        return jsonify(ok=True, text=decoded, truncated=size > limit, size=size)

    @app.get("/api/document/<file_id>")
    def api_document(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        path = Path(item["path"])
        if not path.is_file():
            abort(404)
        extension = str(item.get("ext") or path.suffix.lstrip(".")).lower()
        if extension not in DOCUMENT_EXTENSIONS:
            return jsonify(ok=False, error="这种格式暂不支持在线预览，可以用默认程序打开"), 415
        if extension in TEXT_EXTENSIONS:
            try:
                offset = int(request.args.get("offset") or 0)
                limit = int(request.args.get("limit") or TEXT_CHUNK_DEFAULT)
            except (TypeError, ValueError):
                return jsonify(ok=False, error="offset/limit 参数无效"), 400
            limit = max(4096, min(limit, TEXT_CHUNK_MAX))
            try:
                result = read_text_chunk(
                    path,
                    offset=offset,
                    limit=limit,
                    encoding=request.args.get("encoding"),
                )
            except ValueError as exc:
                return jsonify(ok=False, error=str(exc)), 415
            except OSError:
                return jsonify(ok=False, error="无法读取文件"), 500
            return jsonify(ok=True, **result)
        try:
            result = extract_document(path, extension)
        except (OSError, ValueError, KeyError) as exc:
            return jsonify(ok=False, error=f"无法解析文档：{exc}"), 422
        except Exception as exc:  # noqa: BLE001
            return jsonify(ok=False, error=f"文档已损坏或格式不兼容：{exc}"), 422
        result.setdefault("eof", True)
        result.setdefault("has_more", False)
        result.setdefault("next_offset", None)
        result.setdefault("offset", 0)
        result.setdefault("encoding", None)
        try:
            result.setdefault("size", path.stat().st_size)
        except OSError:
            pass
        result.setdefault("format", text_format(extension))
        return jsonify(ok=True, **result)

    @app.post("/api/open/<file_id>")
    def api_open(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        path = Path(item["path"])
        if not path.exists():
            return jsonify(ok=False, error="文件不存在"), 404
        force_system = request.args.get("system") in {"1", "true", "yes"}
        app_path = (
            None
            if force_system
            else library.default_apps().get(str(item.get("category") or ""))
        )
        opened = library.open_file(path, app_path)
        return jsonify(
            ok=opened,
            name=item["name"],
            custom=bool(app_path and opened),
        )

    @app.post("/api/reveal/<file_id>")
    def api_reveal(file_id: str):
        item = library.get(file_id)
        if not item:
            abort(404)
        path = Path(item["path"])
        if not path.exists():
            return jsonify(ok=False, error="文件不存在"), 404
        return jsonify(ok=library.reveal(path), name=item["name"])

    @app.post("/api/open-folder")
    def api_open_folder():
        return jsonify(ok=library.open_folder(library.root), root=str(library.root))

    @app.after_request
    def add_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        # 本地应用：静态资源不做缓存，避免升级后 WebEngine 继续用旧 JS/CSS
        if request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
