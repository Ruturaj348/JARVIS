#!/usr/bin/env python3
"""Stable JARVIS Version 0.2.3 entry point.

The dashboard and Windows activation bootstrap use ``--serve-only`` to start
one local backend without opening a browser. Direct invocation launches the
existing application launcher.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch JARVIS Version 0.2.3")
    parser.add_argument("--serve-only", action="store_true", help="Start the local backend without opening a UI")
    parser.add_argument("--sidebar-only", action="store_true", help="Open the compact sidebar instead of the dashboard")
    parser.add_argument("--port", type=int, default=8765, help="Local backend port (default: 8765)")
    args = parser.parse_args()

    if args.serve_only:
        from jarvis_frontend.server import start_server
        server, runtime, _url = start_server(port=args.port)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
        finally:
            runtime.stop()
            server.shutdown()
            server.server_close()

    from jarvis_frontend.launcher import launch
    launch(sidebar_only=args.sidebar_only, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
