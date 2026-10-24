"""Probe the overlay host: start-up time, page readiness, warm show/hide timing.

Run:  python tools/probe_overlay_latency.py [--cycles N]
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def post(url, timeout=5):
    req = urllib.request.Request(url, method="POST", data=b"{}",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=30)
    ap.add_argument("--port", type=int, default=59445)
    ap.add_argument("--runtime", default="http://127.0.0.1:8765")
    args = ap.parse_args()

    from jarvis_frontend.sidebar_overlay import SidebarOverlayManager

    port = SidebarOverlayManager._free_port()
    url = f"{args.runtime}/sidebar-host.html"
    log_path = ROOT / "logs" / "overlay_host.log"

    t0 = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, str(SRC / "jarvis_frontend" / "sidebar_overlay.py"),
         "--host", "--url", url, "--port", str(port), "--width", "380"],
        cwd=str(ROOT), creationflags=0x08000000, close_fds=False,
    )
    print(f"host spawned pid={proc.pid} port={port}")

    api_up = None
    page_ready = None
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            get(f"http://127.0.0.1:{port}/ping", timeout=1)
            api_up = time.monotonic()
            break
        except Exception:
            if proc.poll() is not None:
                print(f"HOST DIED rc={proc.poll()}")
                return 2
            time.sleep(0.02)
    if api_up is None:
        print("command API never came up")
        proc.terminate()
        return 3

    state = get(f"http://127.0.0.1:{port}/state")
    while not state.get("page_ready") and time.monotonic() < deadline:
        time.sleep(0.05)
        state = get(f"http://127.0.0.1:{port}/state")
    page_ready = time.monotonic()

    print(f"command_api_ms   = {int((api_up - t0) * 1000)}")
    print(f"page_ready_ms    = {int((page_ready - t0) * 1000)}")
    print(f"state            = {state}")

    shows, hides = [], []
    for i in range(args.cycles):
        s = time.monotonic()
        r = post(f"http://127.0.0.1:{port}/show")
        shows.append((time.monotonic() - s) * 1000)
        if not r.get("open"):
            print(f"cycle {i}: show failed: {r}")
        h = time.monotonic()
        post(f"http://127.0.0.1:{port}/hide")
        hides.append((time.monotonic() - h) * 1000)

    def pct(values, p):
        values = sorted(values)
        if not values:
            return 0.0
        k = (len(values) - 1) * p / 100.0
        lo, hi = int(k), min(int(k) + 1, len(values) - 1)
        return values[lo] + (values[hi] - values[lo]) * (k - lo)

    print()
    print(f"warm show  median={statistics.median(shows):.1f} ms  "
          f"p95={pct(shows, 95):.1f} ms  min={min(shows):.1f}  max={max(shows):.1f}  "
          f"n={len(shows)}")
    print(f"warm hide  median={statistics.median(hides):.1f} ms  "
          f"p95={pct(hides, 95):.1f} ms  min={min(hides):.1f}  max={max(hides):.1f}  "
          f"n={len(hides)}")

    post(f"http://127.0.0.1:{port}/quit", timeout=3)
    try:
        proc.wait(timeout=8)
    except Exception:
        proc.kill()
    print("\n--- overlay host log (tail) ---")
    if log_path.exists():
        lines = log_path.read_text(encoding="utf-8").splitlines()
        for line in lines[-25:]:
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
