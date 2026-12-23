#!/usr/bin/env python3
"""Entry point for Google Drive Manager."""

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from backend import APP_NAME, APP_VERSION  # noqa: E402


def main() -> int:
    if any(arg in ("-v", "--version") for arg in sys.argv[1:]):
        print(f"{APP_NAME} {APP_VERSION}")
        return 0

    from ui import GDriveManagerApp

    app = GDriveManagerApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
