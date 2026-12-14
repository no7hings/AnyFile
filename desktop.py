"""AnyFile desktop compatibility entrypoint.

实现位于 :mod:`anyfile.desktop_app`；保留此文件是为了兼容
AnyFile.bat / AnyFile.vbs / PyInstaller 以及测试中的导入。
"""

from __future__ import annotations

import sys

if __name__ == "__main__":
    from anyfile.desktop_launcher import launch

    raise SystemExit(launch())
else:
    # 测试和外部模块 `from desktop import ...` 继续兼容。
    from anyfile.desktop_app import *  # noqa: F401,F403
    from anyfile.desktop_app import main
