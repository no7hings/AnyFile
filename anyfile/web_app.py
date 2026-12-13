#!/usr/bin/env python
"""AnyFile 启动入口。

用法：
    python app.py                       # 使用项目下的 资源文件夹
    python app.py --root D:\\Files       # 指定资源目录
    python app.py --port 9000 --open    # 指定端口并自动打开浏览器
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser
from pathlib import Path

from anyfile import create_app
from anyfile.config import DEFAULT_HOST, DEFAULT_PORT, data_dir
from anyfile.logging_setup import configure_logging


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AnyFile · 本地文件工作台")
    parser.add_argument("--root", type=Path, help="资源文件夹，默认使用项目下的“资源文件夹”，也可用 ANYFILE_ROOT 环境变量指定")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"监听地址（默认 {DEFAULT_HOST}）")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"监听端口（默认 {DEFAULT_PORT}）")
    parser.add_argument("--debug", action="store_true", help="开启 Flask 调试模式")
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging()
    logging.getLogger("anyfile").info(
        "Web 启动：root=%s host=%s port=%s", args.root, args.host, args.port
    )
    try:
        app = create_app(root=args.root)
    except OSError as exc:
        print(f"[AnyFile] 启动失败：{exc}", file=sys.stderr)
        return 1
    library = app.extensions["library"]

    browser_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
    url = f"http://{browser_host}:{args.port}/"

    print("=" * 64)
    print("  AnyFile · 本地文件工作台")
    roots = library.roots_payload()
    print(f"  资源目录 : {len(roots)} 个")
    for root in roots:
        print(f"              - {root['path']}")
    print(f"  数据目录 : {data_dir()}")
    print(f"  访问地址 : {url}")
    print(f"  MCP 地址 : {url}mcp")
    print("  按 Ctrl+C 停止服务")
    print("=" * 64, flush=True)

    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    try:
        app.run(host=args.host, port=args.port, debug=args.debug, threaded=True, use_reloader=False)
    except OSError as exc:
        print(f"\n[启动失败] 端口 {args.port} 可能已被占用：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
