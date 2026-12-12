"""下载 PySide6 相关 wheel 到 .tmp/wheels（用 urllib，绕开 pip 的临时目录限制）。

用法： python tools/get_wheels.py [版本号]
"""

from __future__ import annotations

import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEST = BASE_DIR / ".tmp" / "wheels"
INDEX = "https://pypi.tuna.tsinghua.edu.cn/simple/{}/"
PACKAGES = ["pyside6", "pyside6-essentials", "pyside6-addons", "pyside6-webengine", "shiboken6"]
DEFAULT_VERSION = "6.12.1"


def fetch(url: str, timeout: int = 90) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "AnyFile/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def links_for(package: str, version: str) -> list[tuple[str, str]]:
    index_url = INDEX.format(package)
    page = fetch(index_url).decode("utf-8", "replace")
    found: list[tuple[str, str]] = []
    for href, name in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>', page):
        name = name.strip()
        if version not in name or not name.endswith("win_amd64.whl"):
            continue
        if "cp310-abi3" not in name:
            continue
        found.append((urllib.parse.urljoin(index_url, href), name))
    return found


def download(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "AnyFile/1.0"})
    with urllib.request.urlopen(request, timeout=300) as response, open(target, "wb") as handle:
        total = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)
            total += len(chunk)
    print(f"  {target.name}  {total / 1024 / 1024:.1f} MB", flush=True)


def main() -> int:
    version = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_VERSION
    DEST.mkdir(parents=True, exist_ok=True)

    targets: list[tuple[str, str]] = []
    for package in PACKAGES:
        candidates = links_for(package, version)
        if not candidates:
            print(f"[fail] 索引里找不到 {package} {version} 的 win_amd64 wheel", file=sys.stderr)
            return 1
        targets.extend(candidates)

    for url, name in targets:
        target = DEST / name
        if target.is_file() and target.stat().st_size > 1024 * 1024:
            print(f"[skip] {name}")
            continue
        print(f"[get] {name}", flush=True)
        download(url, target)

    print(f"\n完成：{DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
