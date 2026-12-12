"""AnyFile web compatibility entrypoint."""

from __future__ import annotations

import sys

from anyfile import create_app  # noqa: F401
from anyfile.web_app import main


if __name__ == "__main__":
    raise SystemExit(main())
