from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.launcher import launch
from jarvis_frontend.dpi import enable_dpi_awareness


def main() -> int:
    # Become DPI aware before ANY window exists, so the dashboard browser
    # window and the sidebar share one physical-pixel coordinate system
    # with the activation component's window arrangement.
    enable_dpi_awareness()

    parser = argparse.ArgumentParser(description="Launch JARVIS")
    parser.add_argument("--sidebar-only", action="store_true",
                        help="Launch only the compact sidebar window")
    parser.add_argument("--serve-only", action="store_true",
                        help="Start the backend server only; open no browser "
                             "window. Used for global-hotkey cold start, where "
                             "the native overlay window renders the sidebar "
                             "and the full dashboard must stay hidden.")
    parser.add_argument("--port", type=int, default=None,
                        help="HTTP server port (default: 8765)")
    args = parser.parse_args()

    from jarvis_frontend.server import DEFAULT_PORT
    launch(sidebar_only=args.sidebar_only, open_browser=not args.serve_only,
           port=args.port if args.port is not None else DEFAULT_PORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
