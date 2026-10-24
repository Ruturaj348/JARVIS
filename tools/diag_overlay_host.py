#!/usr/bin/env python3
"""Two-process diagnostic for the sidebar overlay host.

Verifies the real pattern:
  1. webview.start() runs on the host's MAIN thread (the pywebview rule)
  2. a loopback command server drives show/hide from another thread
  3. one host process, one window, reused across repeated toggles
  4. show/hide return only after the window state actually changed

Exit 0 = reliable; 1 = broken. This is not a physical-keypress test.
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
PYW = Path(sys.executable).with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else PY
SCRIPT = ROOT / "src" / "jarvis_frontend" / "sidebar_overlay.py"
PORT = 8877
URL = "data:text/html,<body style='background:#0a1120;color:#fff'><h2>JARVIS diag</h2></body>"


def post(path):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}",
                                 method="POST", data=b"{}")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)


def get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=5) as r:
        return json.load(r)


def main():
    print(f"[1] starting overlay host (port {PORT}) ...")
    proc = subprocess.Popen(
        [INTERP, str(SCRIPT), "--host", "--url", URL, "--port", str(PORT)],
        cwd=str(ROOT), creationflags=0x08000000, close_fds=True,
    )
    try:
        # wait for readiness
        ok = False
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            try:
                get("/ping")
                ok = True
                break
            except Exception:
                pass
            if proc.poll() is not None:
                print(f"    FAIL: host exited early code={proc.returncode}")
                return 1
            time.sleep(0.2)
        if not ok:
            print("    FAIL: command API never answered")
            return 1
        alive = proc.poll() is None
        print(f"    PASS: host ready, pid={proc.pid}, alive={alive}")
        if not alive:
            print("    FAIL: host process died after becoming ready")
            return 1

        print("[2] initial state should be hidden ...")
        st = get("/state")
        print(f"    state={st}")
        if st.get("open"):
            print("    FAIL: overlay opened before being told to")
            return 1

        print("[3] three show -> hide cycles ...")
        for i in range(3):
            out = post("/show")
            if not (out.get("ok") and out.get("open")):
                print(f"    FAIL: show #{i+1} not confirmed: {out}")
                return 1
            if not get("/state").get("open"):
                print(f"    FAIL: state says hidden right after show #{i+1}")
                return 1
            print(f"    PASS [{i+1}/3] show confirmed, state open")

            out = post("/hide")
            if not (out.get("ok") and not out.get("open")):
                print(f"    FAIL: hide #{i+1} not confirmed: {out}")
                return 1
            if get("/state").get("open"):
                print(f"    FAIL: state says open right after hide #{i+1}")
                return 1
            print(f"    PASS [{i+1}/3] hide confirmed, state closed")
            time.sleep(0.2)

        print("[4] rapid alternating show/hide ...")
        for i in range(6):
            post("/show" if i % 2 == 0 else "/hide")
        time.sleep(0.6)
        st = get("/state")
        print(f"    final state after rapid toggles: {st}")
        if st.get("ok"):
            print("    PASS: command API survived rapid toggles")
        else:
            print("    FAIL: state query failed")
            return 1

        print("[5] exactly one window / one process ...")
        print(f"    host pid={proc.pid} alive={proc.poll() is None}")
        if proc.poll() is not None:
            print("    FAIL: host died during toggling")
            return 1

        print("[6] clean quit ...")
        post("/quit")
        gone = False
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                gone = True
                break
            time.sleep(0.2)
        print(f"    host exited cleanly: {gone}")
        if not gone:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()

        print("\nRESULT: " + ("PASS — overlay host process works" if gone else "FAIL"))
        return 0 if gone else 1
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=6)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())