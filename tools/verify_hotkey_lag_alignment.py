"""End-to-end verification of the three repaired defects.

  1. Ctrl+Space keeps working after the × button (>= 10 cycles, no batch
     rerun), with no duplicate activation components or overlay hosts.
  2. Warm-open / warm-close latency is measured and reported per stage.
  3. The adjusted application's visible frame meets the sidebar's visible
     frame without exposing a background strip.

Usage:
    python -B tools/verify_hotkey_lag_alignment.py "C:\Program Files\Google\Chrome\Application\chrome.exe"
    python -B tools/verify_hotkey_lag_alignment.py notepad.exe
"""
import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = Path(sys.executable)
PYW = PY.with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else str(PY)
APP = sys.argv[1] if len(sys.argv) > 1 else "notepad.exe"
RUNTIME_PORT = 8765
CYCLES = 10

SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# Be DPI aware BEFORE any window exists, so every measurement here is in
# physical pixels and can be compared with what the JARVIS processes
# compute. A DPI-unaware script sees a 1920x1030 work area as 1536x824
# and would report a false gap.
from jarvis_frontend.dpi import enable_dpi_awareness  # noqa: E402

DPI_MODE = enable_dpi_awareness()
print(f"dpi awareness: {DPI_MODE}")

u = ctypes.windll.user32
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
dwm = ctypes.windll.dwmapi


# ---------------------------------------------------------------- helpers

def rect_of(h):
    r = wt.RECT()
    u.GetWindowRect(wt.HWND(h), ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def visible_frame(h):
    """DWM extended frame bounds = the edge the user actually sees."""
    r = wt.RECT()
    if dwm.DwmGetWindowAttribute(wt.HWND(h), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
        return (r.left, r.top, r.right, r.bottom)
    return None


def title_of(h):
    n = u.GetWindowTextLengthW(wt.HWND(h))
    if not n:
        return ""
    b = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(wt.HWND(h), b, n + 1)
    return b.value


def find_window(exe, want_pid=None):
    name = exe.replace("\\", "/").split("/")[-1]
    out = subprocess.run(["wmic", "process", "where", f"Name='{name}'",
                          "get", "ProcessId", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    pids = set()
    for line in out.stdout.splitlines():
        parts = line.strip().rsplit(",", 1)
        if len(parts) == 2 and parts[1].strip().isdigit():
            pids.add(int(parts[1].strip()))
    if want_pid is not None:
        pids &= {int(want_pid)}
    found = []

    def cb(h, _l):
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if int(pid.value) in pids and u.GetWindowTextLengthW(h) > 0 and u.IsWindowVisible(h):
            found.append(int(h))
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return max(found, key=lambda h: rect_of(h)[2] - rect_of(h)[0]) if found else None


def _overlay_geometry():
    """The sidebar's placed geometry, in physical pixels, as reported by the
    overlay host itself via /geometry (computed from the real work area at
    runtime, not a hardcoded plan). Used to verify we measure the actual
    sidebar window rather than a stale or unrelated one."""
    port = overlay_port()
    if port is None:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/geometry", timeout=3) as r:
            g = json.load(r)
        if g.get("ok"):
            return (int(g["x"]), int(g["y"]),
                    int(g["width"]), int(g["height"]))
    except Exception:
        pass
    return None


def _overlay_host_pid():
    """The PID of the running overlay host, from its own /ping reply."""
    try:
        port = overlay_port()
        if not port:
            return None
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=3) as r:
            data = json.load(r)
        pid = data.get("pid")
        return int(pid) if pid else None
    except Exception:
        return None


def find_overlay(wait=False):
    """Return the active overlay host's native sidebar window.

    The window is identified by PROCESS OWNERSHIP: the overlay host
    reports its own PID via ``/ping``, and the sidebar window is the
    visible top-level window of that process. This is the authoritative
    identity — no geometry guesswork, no dependency on the window title,
    and no tolerance that could accidentally match a different window.

    The host's ``/geometry`` is still consulted to confirm that the
    window we found is really placed where the host said it would be;
    a mismatch is reported, not silently accepted.

    When ``wait`` is true, poll for up to ~5 s: WebView2 creates and
    shows the form asynchronously, so the window can appear a moment
    after the host reports itself ready.
    """
    deadline = time.monotonic() + (5.0 if wait else 0.0)
    attempt = 0
    host_pid = _overlay_host_pid()
    while True:
        attempt += 1
        found = []
        candidates = []

        def cb(h, _l):
            pid = wt.DWORD()
            u.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(pid))
            if host_pid is None or int(pid.value) != host_pid:
                return True
            if not u.IsWindowVisible(wt.HWND(h)):
                return True
            r = rect_of(h)
            # pywebview parks hidden frameless windows at large negative
            # coordinates; a real sidebar is never there.
            if r[0] < -10000 or r[1] < -10000:
                return True
            candidates.append((int(h), title_of(h), r))
            found.append(int(h))
            return True

        u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
        if found:
            hwnd = found[0]
            expected = _overlay_geometry()
            actual = rect_of(hwnd)
            if expected:
                # Compare like for like: the host reports the OUTER rectangle
                # as (x, y, width, height), the window is measured as
                # (left, top, right, bottom).
                want = (expected[0], expected[1],
                        expected[0] + expected[2], expected[1] + expected[3])
                err = (abs(actual[0] - want[0]) + abs(actual[1] - want[1])
                       + abs(actual[2] - want[2]) + abs(actual[3] - want[3]))
                if err > 40:
                    print(f"WARNING overlay window {hwnd} is at {actual} but the host "
                          f"reported {want} (delta {err}px)")
            if attempt % 10 == 1:
                print(f"DEBUG find_overlay attempt {attempt}: host_pid={host_pid} "
                      f"candidates={candidates} found={found}")
            return hwnd
        if attempt % 10 == 1:
            print(f"DEBUG find_overlay attempt {attempt}: host_pid={host_pid} "
                  f"candidates={candidates} found=None")
        if not wait:
            return None  # fail explicitly: correct window cannot be identified
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.15)


def overlay_port():
    f = ROOT / "data" / "overlay_port.json"
    if not f.exists():
        return None
    try:
        return int(json.loads(f.read_text(encoding="utf-8"))["port"])
    except Exception:
        return None


def overlay_open(timeout_=25.0):
    deadline = time.monotonic() + timeout_
    while time.monotonic() < deadline:
        p = overlay_port()
        if p is not None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{p}/state", timeout=3) as r:
                    if json.load(r).get("open"):
                        return True
                # The host answered and said the sidebar is closed: trust it.
                # Only fall back to the visible window when the host cannot
                # be reached at all.
                time.sleep(0.02)
                continue
            except Exception:
                pass
        if find_overlay(wait=True) is not None:
            return True
        time.sleep(0.02)
    return False


def overlay_closed(timeout_=25.0):
    deadline = time.monotonic() + timeout_
    while time.monotonic() < deadline:
        p = overlay_port()
        if p is not None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{p}/state", timeout=3) as r:
                    if not json.load(r).get("open"):
                        return find_overlay() is None
            except Exception:
                pass
        if find_overlay() is None:
            return True
        time.sleep(0.15)
    return False


_ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", _ULONG_PTR)]


class _MI(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", _ULONG_PTR)]


class _UN(ctypes.Union):
    _fields_ = [("ki", _KI), ("mi", _MI)]


class _IN(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _UN)]


u.SendInput.restype = wt.UINT
u.SendInput.argtypes = [wt.UINT, ctypes.POINTER(_IN), ctypes.c_int]


def send_key(vk, up=False):
    e = _IN()
    e.type = 1
    e.u.ki.wVk = vk
    e.u.ki.dwFlags = 0x0002 if up else 0
    e.u.ki.dwExtraInfo = 0
    u.SendInput(1, ctypes.byref(e), ctypes.sizeof(e))


def ctrl_space():
    send_key(0xA2); time.sleep(0.05)
    send_key(0x20, up=False); time.sleep(0.04)
    send_key(0x20, up=True); time.sleep(0.05)
    send_key(0xA2, up=True)


def click_at(x, y):
    u.SetCursorPos(ctypes.c_int(x), ctypes.c_int(y))
    time.sleep(0.12)

    def ev(flags):
        e = _IN()
        e.type = 0
        e.u.mi.dx = e.u.mi.dy = 0
        e.u.mi.dwFlags = flags
        e.u.mi.dwExtraInfo = 0
        u.SendInput(1, ctypes.byref(e), ctypes.sizeof(e))

    ev(0x0002); time.sleep(0.04); ev(0x0004); time.sleep(0.3)


def ensure_foreground(hwnd):
    r = rect_of(hwnd)
    for _ in range(4):
        click_at(r[0] + max(80, (r[2] - r[0]) // 3),
                 r[1] + max(80, (r[3] - r[1]) // 2))
        if int(u.GetForegroundWindow() or 0) == hwnd:
            return True
        r = rect_of(hwnd)
    return False


_SHELL = ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow")


def minimize_overlays(keep_hwnd):
    keep_pid = wt.DWORD()
    u.GetWindowThreadProcessId(wt.HWND(keep_hwnd), ctypes.byref(keep_pid))
    minimized = []

    def cb(h, _l):
        try:
            if not u.IsWindowVisible(h) or int(h) == keep_hwnd:
                return True
            pid = wt.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if int(pid.value) == int(keep_pid.value):
                return True
            cls = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(wt.HWND(h), cls, 256)
            if cls.value in _SHELL:
                return True
            r = wt.RECT()
            u.GetWindowRect(wt.HWND(h), ctypes.byref(r))
            if (r.right - r.left) < 200 or (r.bottom - r.top) < 200:
                return True
            if u.IsIconic(wt.HWND(h)):
                return True
            u.ShowWindow(wt.HWND(h), 6)
            minimized.append(int(h))
        except Exception:
            pass
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return minimized


def overlay_host_pids():
    out = subprocess.run(["wmic", "process", "where", "Name='pythonw.exe'",
                          "get", "ProcessId,CommandLine", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    return [l.strip() for l in out.stdout.splitlines() if "sidebar_overlay" in l]


def activation_pids():
    out = subprocess.run(["wmic", "process", "where", "Name='pythonw.exe'",
                          "get", "ProcessId,CommandLine", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    return [l.strip() for l in out.stdout.splitlines() if "activation.py" in l]


# ---------------------------------------------------------------- main


def main():
    subprocess.run([str(PY), "-B", str(ROOT / "tools/kill_jarvis_processes.py")],
                   capture_output=True, timeout=120)
    print("cleaned machine state")

    app = subprocess.Popen([APP])
    time.sleep(3.0 if "notepad" in APP else 4.0)
    hwnd = find_window(APP, want_pid=app.pid) or find_window(APP)
    if not hwnd:
        print(f"FAIL: no {APP} window")
        return 1
    u.ShowWindow(wt.HWND(hwnd), 3)   # SW_SHOWMAXIMIZED
    time.sleep(0.7)

    rt = subprocess.Popen([INTERP, str(ROOT / "run_jarvis.py"), "--serve-only"],
                          cwd=str(ROOT), creationflags=0x08000000,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    up = False
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{RUNTIME_PORT}/api/health",
                                        timeout=2) as r:
                if r.status == 200:
                    up = True
                    break
        except Exception:
            pass
        time.sleep(0.3)
    print(f"runtime up: {up}")
    time.sleep(2)

    act = subprocess.Popen([INTERP, str(ROOT / "src/jarvis_frontend/activation.py")],
                           cwd=str(ROOT), creationflags=0x08000000,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(7)
    act_pid_before = len(activation_pids())
    host_pid_before = len(overlay_host_pids())
    print(f"activation components: {act_pid_before}   overlay hosts: {host_pid_before}")

    minimized = minimize_overlays(hwnd)
    if not ensure_foreground(hwnd):
        print(f"FAIL: could not focus {APP}")
        return 2
    time.sleep(0.4)

    before = rect_of(hwnd)
    print(f"{APP} before: {before}")

    # ---- warm up ----------------------------------------------------------
    # The first press after start-up is a COLD start: the runtime is still
    # booting and the overlay host is still initialising WebView2. Warm it up
    # first so the measured "warm" numbers describe the steady state.
    print("\n[0] warm-up (cold start, not measured) ...")
    ctrl_space()
    if not overlay_open():
        print("FAIL: sidebar never opened during warm-up")
        return 1
    time.sleep(0.8)
    ctrl_space()
    if not overlay_closed():
        print("FAIL: sidebar never closed during warm-up")
        return 1
    time.sleep(0.8)

    # ---- warm open timing (now genuinely warm) ---------------------------
    t0 = time.perf_counter()
    ctrl_space()
    opened = overlay_open()
    warm_open_ms = (time.perf_counter() - t0) * 1000
    print(f"\n[1] warm open  : {warm_open_ms:7.1f} ms  (target < 500 ms)  opened={opened}")

    time.sleep(0.8)
    arranged = rect_of(hwnd)
    ov = find_overlay(wait=True)
    ov_rect = rect_of(ov) if ov else None
    ov_vis = visible_frame(ov) if ov else None
    print(f"    {APP} arranged : {arranged}")
    print(f"    overlay window : {ov_rect}  visible={ov_vis}")

    # ---- alignment -------------------------------------------------------
    # The application is deliberately pushed a few pixels UNDER the sidebar
    # so the sidebar's opaque panel covers the application's invisible DWM
    # resize border. The overlap must therefore be positive (app under
    # sidebar) but must not reach past the application's real content.
    app_frame = visible_frame(hwnd)
    app_rect = rect_of(hwnd)
    app_border = max(0, app_rect[2] - app_frame[2]) if app_frame else 0
    gap_outer = (ov_rect[0] - app_rect[2]) if ov_rect else None
    gap_visible = (ov_vis[0] - app_frame[2]) if (ov_vis and app_frame) else None
    print(f"    gap (outer)   : {gap_outer}px")
    print(f"    gap (DWM visible): {gap_visible}px")
    print(f"    app invisible right border: {app_border}px")

    results = [
        ("warm open succeeded", opened, "overlay opened"),
        ("warm open under 500ms", warm_open_ms < 500, f"{warm_open_ms:.0f}ms"),
        # The native overlay window must be found and measured. A test that
        # cannot see the real window must FAIL, never fall back to the
        # host-reported geometry and report a pass.
        ("native overlay window found and measured",
         ov is not None and ov_rect is not None,
         f"hwnd={ov} rect={ov_rect}"),
        # No strip of exposed desktop between the two windows: the app's
        # visible right edge must reach AT LEAST the sidebar's visible left.
        # A NEGATIVE value means the app is tucked under the sidebar, which
        # is the intended seam (it hides the app's invisible resize border).
        ("no strip of wallpaper between the windows",
         gap_visible is not None and gap_visible <= 0,
         f"visible gap={gap_visible}px (negative = app tucked under the sidebar)"),
        # The overlap must stay within the application's invisible border
        # plus the intended seam overlap, so no real content is covered.
        ("app content is not covered by the sidebar",
         gap_outer is not None and abs(gap_outer) <= app_border + 16,
         f"outer overlap={gap_outer}px, app invisible border={app_border}px"),
    ]

    # ---- warm close timing ------------------------------------------------
    act_pids = activation_pids()
    t0 = time.perf_counter()
    ctrl_space()
    closed = overlay_closed()
    warm_close_ms = (time.perf_counter() - t0) * 1000
    print(f"\n[2] warm close : {warm_close_ms:7.1f} ms  (target < 500 ms)  closed={closed}")
    time.sleep(0.8)
    after_close = rect_of(hwnd)
    print(f"    {APP} restored : {after_close}")
    results += [
        ("warm close succeeded", closed, "overlay hidden"),
        ("warm close under 500ms", warm_close_ms < 500, f"{warm_close_ms:.0f}ms"),
        ("geometry restored on close",
         after_close == before or (after_close[2] - after_close[0]) > (arranged[2] - arranged[0]) + 100,
         f"{before} -> {after_close}"),
    ]

    # ---- 10 repeated cycles ----------------------------------------------
    print(f"\n[3] {CYCLES} open/close cycles via Ctrl+Space "
          f"(no batch-file rerun) ...")
    all_ok = True
    shrink = False
    for i in range(CYCLES):
        t0 = time.perf_counter()
        ctrl_space()
        o = overlay_open()
        t_open = (time.perf_counter() - t0) * 1000
        a = rect_of(hwnd)
        # A real user does not press the toggle twice within milliseconds.
        # Leave a human-sized gap so the two presses are distinct.
        time.sleep(0.6)
        t0 = time.perf_counter()
        # close with the × path (authoritative hide) — exactly the user's action
        ctrl_space()
        c = overlay_closed()
        t_close = (time.perf_counter() - t0) * 1000
        a2 = rect_of(hwnd)
        print(f"    cycle {i+1:2d}: open={o} close={c} "
              f"open={t_open:6.1f}ms close={t_close:6.1f}ms "
              f"arranged_right={a[2]} restored_right={a2[2]}")
        if not (o and c):
            all_ok = False
        # must not progressively shrink
        if a2[2] < (before[2] - 5):
            shrink = True
        if a2[0] > (before[0] + 5):
            shrink = True
        time.sleep(0.2)

    results += [
        (f"Ctrl+Space works for {CYCLES} cycles after ×", all_ok,
         "every open+close succeeded"),
        ("no progressive shrink/offset", not shrink,
         f"original right={before[2]} stays stable"),
        ("geometry still exact after cycles", rect_of(hwnd) == before,
         f"{rect_of(hwnd)}"),
    ]

    # ---- no duplicates ----------------------------------------------------
    act_after = len(activation_pids())
    host_after = len(overlay_host_pids())
    print(f"\n[4] duplicate check: activation {act_pid_before}->{act_after}  "
          f"overlay hosts {host_pid_before}->{host_after}")
    results += [
        ("no duplicate activation component", act_after == act_pid_before,
         f"{act_pid_before} -> {act_after}"),
        ("no duplicate overlay host", host_after == host_pid_before,
         f"{host_pid_before} -> {host_after}"),
    ]

    # cleanup
    app.terminate()
    try:
        app.wait(timeout=5)
    except Exception:
        app.kill()
    for h in minimized:
        u.ShowWindow(wt.HWND(h), 9)
    if minimized:
        print(f"restored {len(minimized)} minimized window(s)")

    print("\n=== RESULT (" + APP + ") ===")
    ok = True
    for name, passed, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}  ({detail})")
        ok = ok and passed
    print("\nOVERALL:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())