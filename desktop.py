"""AnyFile desktop compatibility entrypoint.

实现位于 :mod:`anyfile.desktop_app`；保留此文件是为了兼容
AnyFile.bat / AnyFile.vbs / PyInstaller 以及测试中的导入。
"""

from __future__ import annotations

import sys

from anyfile.desktop_app import *  # noqa: F401,F403
from anyfile.desktop_app import main


if __name__ == "__main__":
    raise SystemExit(main())
