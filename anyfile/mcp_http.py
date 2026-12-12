"""MCP Streamable HTTP 入口。

AnyFile 的 Flask 服务启动后，MCP 客户端可以直接连接 ``http://127.0.0.1:<port>/mcp``，
不需要额外启动 bat 或独立进程。协议实现保持无状态：每个 POST 都是一次 JSON-RPC
请求，响应普通 JSON；GET 提供可选的 SSE 心跳。
"""

from __future__ import annotations

import json
import time
from typing import Any, Iterable

from flask import Flask, Response, jsonify, request, stream_with_context

from .mcp_server import (
    PROTOCOL_VERSION,
    SERVER_NAME,
    SERVER_VERSION,
    TOOLS,
    Organizer,
)

SUPPORTED_PROTOCOLS = {"2024-11-05", "2025-03-26", "2025-06-18"}


def _error(message_id: Any, code: int, message: str) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "error": {"code": code, "message": message},
    }


def _result(message_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def register_mcp_routes(app: Flask, library) -> None:
    organizer = Organizer(library)

    def dispatch(message: Any) -> dict | None:
        if not isinstance(message, dict):
            return _error(None, -32600, "Invalid Request")
        method = message.get("method")
        message_id = message.get("id")
        params = message.get("params") or {}
        is_notification = message_id is None

        if method == "initialize":
            requested = params.get("protocolVersion") or PROTOCOL_VERSION
            protocol = requested if requested in SUPPORTED_PROTOCOLS else PROTOCOL_VERSION
            return _result(
                message_id,
                {
                    "protocolVersion": protocol,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            )
        if method == "notifications/initialized":
            return None
        if method == "ping":
            return _result(message_id, {})
        if method == "tools/list":
            return _result(message_id, {"tools": TOOLS})
        if method == "tools/call":
            name = str(params.get("name") or "")
            arguments = params.get("arguments") or {}
            try:
                payload = organizer.call(name, arguments)
            except Exception as exc:  # noqa: BLE001
                return _result(
                    message_id,
                    {
                        "content": [{"type": "text", "text": f"调用失败：{exc}"}],
                        "isError": True,
                    },
                )
            is_error = bool(isinstance(payload, dict) and payload.get("ok") is False)
            return _result(
                message_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ],
                    "structuredContent": payload,
                    "isError": is_error,
                },
            )
        if method == "resources/list":
            return _result(message_id, {"resources": []})
        if method == "prompts/list":
            return _result(message_id, {"prompts": []})
        if method == "logging/setLevel":
            return _result(message_id, {})
        if is_notification:
            return None
        return _error(message_id, -32601, f"Method not found: {method}")

    def handle_messages(payload: Any) -> list[dict]:
        messages: Iterable[Any] = payload if isinstance(payload, list) else [payload]
        return [response for message in messages if (response := dispatch(message)) is not None]

    @app.post("/mcp")
    def mcp_post():
        payload = request.get_json(silent=True)
        if payload is None:
            return jsonify(_error(None, -32700, "Parse error")), 400
        responses = handle_messages(payload)
        if not responses:
            return Response(status=202)
        if isinstance(payload, list):
            return jsonify(responses)
        return jsonify(responses[0])

    @app.get("/mcp")
    def mcp_get():
        # 可选的服务端 SSE 通道；没有服务端主动消息，只发心跳保持连接。
        def events():
            yield ": connected\n\n"
            try:
                while True:
                    time.sleep(15)
                    yield ": keepalive\n\n"
            except GeneratorExit:
                return

        return Response(
            stream_with_context(events()),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.delete("/mcp")
    def mcp_delete():
        return Response(status=204)

    @app.route("/mcp", methods=["OPTIONS"])
    def mcp_options():
        return Response(
            status=204,
            headers={
                "Allow": "GET, POST, DELETE, OPTIONS",
                "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version",
            },
        )
