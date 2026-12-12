#!/usr/bin/env python
"""AnyFile 首次运行安装器：创建 .venv 并安装运行依赖。

普通用户双击 setup.bat 即可。这个脚本不打包、不修改用户资源文件，
只会在项目目录下创建被 .gitignore 忽略的 .venv/。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"
MIN_VERSION = (3, 10)
MAX_VERSION = (3, 14)  # PySide6 6.12 当前 wheel 覆盖到 3.13


def configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def run(command: list[str]) -> int:
    print("\n> " + " ".join(command), flush=True)
    return subprocess.run(command, cwd=ROOT).returncode


def pip_install(python: Path, args: list[str]) -> int:
    base = [
        str(python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        *args,
    ]
    code = run(base)
    if code != 0:
        print("\n默认源安装失败，重试清华镜像…", flush=True)
        code = run([*base, "-i", MIRROR])
    return code


def check_python() -> None:
    version = sys.version_info[:2]
    if not (MIN_VERSION <= version < MAX_VERSION):
        raise SystemExit(
            "AnyFile 需要 Python 3.10–3.13，当前为 "
            f"{sys.version_info.major}.{sys.version_info.minor}。\n"
            "请安装 Python 3.12，然后重新运行 setup.bat。\n"
            "下载地址：https://www.python.org/downloads/windows/"
        )


def create_venv() -> Path:
    python = venv_python()
    if python.exists():
        print(f"复用已有虚拟环境：{VENV}", flush=True)
        return python
    if VENV.exists():
        raise SystemExit(
            f"{VENV} 已存在但缺少 Python。请删除该目录后重新运行 setup.bat。"
        )
    print(f"正在创建虚拟环境：{VENV}", flush=True)
    try:
        import venv
    except ImportError as exc:
        raise SystemExit(
            "当前 Python 缺少 venv 模块（常见于精简版或 Anaconda 环境）。\n"
            "请安装标准 Python 3.12，或换一个带 venv 的 Python 重新运行。"
        ) from exc
    try:
        venv.EnvBuilder(with_pip=True, clear=False).create(VENV)
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"创建虚拟环境失败：{exc}") from exc
    if not python.exists():
        raise SystemExit(f"虚拟环境创建完成但没有找到 {python}")
    return python


def main() -> int:
    configure_console()
    parser = argparse.ArgumentParser(description="安装 AnyFile 运行依赖")
    parser.add_argument(
        "--check",
        action="store_true",
        help="只检查 Python 版本和 requirements.txt，不安装",
    )
    args = parser.parse_args()

    check_python()
    if not REQUIREMENTS.is_file():
        raise SystemExit(f"找不到依赖清单：{REQUIREMENTS}")

    print("AnyFile 安装器")
    print(f"Python: {sys.version.split()[0]}")
    print(f"项目:   {ROOT}")
    print(f"依赖:   {REQUIREMENTS}")

    if args.check:
        print("\n检查通过。运行 setup.bat 开始安装依赖。")
        return 0

    python = create_venv()
    print("\n[1/3] 更新 pip", flush=True)
    if pip_install(python, ["--upgrade", "pip"]) != 0:
        raise SystemExit("更新 pip 失败，请检查网络后重试。")

    print("\n[2/3] 安装 Flask、PySide6、imageio-ffmpeg 等依赖", flush=True)
    if pip_install(python, ["-r", str(REQUIREMENTS)]) != 0:
        raise SystemExit("依赖安装失败，请检查网络后重试。")

    print("\n[3/3] 验证导入", flush=True)
    code = run(
        [
            str(python),
            "-c",
            "import flask, imageio_ffmpeg, PySide6; "
            "print('Flask', flask.__version__); "
            "print('PySide6', PySide6.__version__)",
        ]
    )
    if code != 0:
        raise SystemExit("依赖导入失败，请把上面的错误信息发给我。")

    print("\n安装完成。")
    print("现在双击 AnyFile.bat 即可启动。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
