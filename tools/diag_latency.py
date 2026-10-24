"""Measure the real latency of each activation command against the live
stack, and report the recorded visibility vs the actual native window.

Usage:
    python -B tools/diag_latency.py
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


def find_overlay_window():
    import ctypes
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    out = []

    def cb(h, _l):
        if u.IsWindowVisible(h):
            n = u.GetWindowTextLengthW(h)
            if n:
                b = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, b, n + 1)
                if b.value.strip() == "J.A.R.V.I.S.":
                    r = wt.RECT()
                    u.GetWindowRect(wt.HWND(h), ctypes.byref(r))
                    # DWM visible frame bounds: what the user actually sees.
                    class RECT2(ctypes.Structure):
                        _fields_ = [("left", wt.LONG), ("top", wt.LONG),
                                    ("right", wt.LONG), ("bottom", wt.LONG)]
                    dwm = ctypes.windll.dwmapi
                    visible = RECT2()
                    hr = dwm.DwmGetWindowAttribute(
                        wt.HWND(h), 9,           # DWMWA_EXTENDED_FRAME_BOUNDS
                        ctypes.byref(visible), ctypes.sizeof(visible))
                    vis = ((visible.left, visible.top, visible.right, visible.bottom)
                           if hr == 0 else None)
                    out.append({"hwnd": int(h), "outer": (r.left, r.top, r.right, r.bottom),
                                "visible": vis})
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return out[0] if out else None


def overlay_port():
    f = ROOT / "data" / "overlay_port.json"
    if not f.exists():
        return None
    try:
        return int(json.loads(f.read_text(encoding="utf-8"))["port"])
    except Exception:
        return None


def timed_post(url, timeout=8.0):
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, method="POST", data=b"{}",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.load(r)
        return (time.perf_counter() - t0) * 1000, True, body
    except Exception as e:
        return (time.perf_counter() - t0) * 1000, False, repr(e)


def timed_get(url, timeout=8.0):
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = json.load(r)
        return (time.perf_counter() - t0) * 1000, True, body
    except Exception as e:
        return (time.perf_counter() - t0) * 1000, False, repr(e)


def api_post(port, path, token="x"):
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST",
                                     data=b"{}",
                                     headers={"X-JARVIS-Activation-Token": token})
        with urllib.request.urlopen(req, timeout=20) as r:
            body = json.load(r)
        return (time.perf_counter() - t0) * 1000, True, body
    except Exception as e:
        return (time.perf_counter() - t0) * 1000, False, repr(e)


def main():
    subprocess.run([str(PY), "-B", str(ROOT / "tools/kill_jarvis_processes.py")],
                   capture_output=True, timeout=120)
    print("cleaned")

    # 1. runtime
    rt = subprocess.Popen([INTERP, str(ROOT / "run_jarvis.py"), "--serve-only"],
                          cwd=str(ROOT), creationflags=0x08000000,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    up = False
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8765/api/health", timeout=2) as r:
                if r.status == 200:
                    up = True
                    break
        except Exception:
            pass
        time.sleep(0.3)
    print(f"runtime up: {up}")
    time.sleep(2)

    # 2. activation
    act = subprocess.Popen([INTERP, str(ROOT / "src/jarvis_frontend/activation.py")],
                           cwd=str(ROOT), creationflags=0x08000000,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(7)

    apif = ROOT / "data" / "activation_api.json"
    aport = int(json.loads(apif.read_text())["port"]) if apif.exists() else None
    oport = overlay_port()
    print(f"activation api port: {aport}   overlay port: {oport}")

    if oport:
        print("\n=== WHICH commands are slow? (logged latencies: "
              "'runtime_already_running -> is_visible() ~2s', "
              "'hide() ~2s') ===")
        for label, fn in (("GET /state", lambda: timed_get(f"http://127.0.0.1:{oport}/state", 3)),
                          ("GET /geometry", lambda: timed_get(f"http://127.0.0.1:{oport}/geometry", 3)),
                          ("POST /hide", lambda: timed_post(f"http://127.0.0.1:{oport}/hide", 8)),
                          ("POST /show", lambda: timed_post(f"http://127.0.0.1:{oport}/show", 12))):
            ms, ok, body = fn()
            print(f"  {label:14s} {ms:7.1f} ms  ok={ok}  {body if ok else ''}")

        print("\n=== the lock is held across window.show()/hide() — so /state")
        print("    BLOCKS behind them. Proof: sequential /state while slow ===")
        import threading
        results = []

        def bg_show():
            ms, ok, body = timed_post(f"http://127.0.0.1:{oport}/show", 25)
            results.append(("bg /show", ms, ok))

        t = threading.Thread(target=bg_show)
        t.start()
        time.sleep(0.05)
        ms, ok, body = timed_get(f"http://127.0.0.1:{oport}/state", 15)
        print(f"  concurrent /state blocked for {ms:.1f} ms behind /show")
        t.join()

    # 3. the × path end-to-end
    if aport:
        print("\n=== end-to-end × (authoritative hide) ===")
        ms, ok, body = api_post(aport, "/hide")
        print(f"  /hide -> {ms:.1f} ms  ok={ok}  {body}")
        ms, ok, body = api_post(aport, "/state")
        print(f"  /state -> {ms:.1f} ms  ok={ok}  open={body.get('open') if ok else None}")

        win = find_overlay_window()
        print(f"  native overlay window: {win}")

    print("\n=== target-window geometry (outer vs DWM visible frame) ===")
    # measure the runtime's own server window is not applicable; show notepad
    np_ = subprocess.Popen(["notepad.exe"])
    time.sleep(2.5)
    import ctypes
    import ctypes.wintypes as wt
    u = ctypes.windll.user32

    class RECT(ctypes.Structure):
        _fields_ = [("left", wt.LONG), ("top", wt.LONG),
                    ("right", wt.LONG), ("bottom", wt.LONG)]

    dwm = ctypes.windll.dwmapi

    def winfo(label):
        fg = u.GetForegroundWindow()
        if not fg:
            print(f"  {label}: no foreground window")
            return
        o = RECT()
        u.GetWindowRect(wt.HWND(fg), ctypes.byref(o))
        v = RECT()
        hr = dwm.DwmGetWindowAttribute(wt.HWND(fg), 9, ctypes.byref(v), ctypes.sizeof(v))
        outer = (o.left, o.top, o.right, o.bottom)
        vis = ((v.left, v.top, v.right, v.bottom) if hr == 0 else None)
        print(f"  {label}: outer={outer} visible={vis}")
        if vis:
            print(f"      outer-left  - visible-left  = {o.left - v.left}")
            print(f"      outer-right - visible-right = {o.right - v.right}")

    winfo("notepad")

    np_.terminate()
    try:
        np_.wait(timeout=5)
    except Exception:
        np_.kill()

    subprocess.run([str(PY), "-B", str(ROOT / "src/jarvis_frontend/activation.py"), "--stop"],
                   capture_output=True, timeout=30)
    rt.terminate()
    try:
        rt.wait(timeout=6)
    except Exception:
        rt.kill()
    subprocess.run([str(PY), "-B", str(ROOT / "tools/kill_jarvis_processes.py")],
                   capture_output=True, timeout=120)
    return 0


if __name__ == "__main__":
    sys.exit(main())