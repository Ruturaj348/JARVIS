"""Probe: how many WM_HOTKEY messages does one synthetic Ctrl+Space produce?

Uses exactly the same SendInput sequence as the verification tools, and
registers the hotkey the same way the activation component does
(MOD_CONTROL | MOD_NOREPEAT). A NULL window handle puts WM_HOTKEY on the
calling thread's message queue, which is all this probe needs.
"""
import ctypes
import ctypes.wintypes as wt
import time

u = ctypes.windll.user32

MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
WM_HOTKEY = 0x0312
ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _MI(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _UN(ctypes.Union):
    _fields_ = [("ki", _KI), ("mi", _MI)]


class _IN(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _UN)]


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


def drain(out, t0):
    msg = wt.MSG()
    while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
        if msg.message == WM_HOTKEY:
            out.append((round(time.time() - t0, 3), msg.wParam))
        u.TranslateMessage(ctypes.byref(msg))
        u.DispatchMessageW(ctypes.byref(msg))


hwnd = u.CreateWindowExW(0, "STATIC", "probe", 0, 0, 0, 0, 0,
                          0, 0, ctypes.windll.kernel32.GetModuleHandleW(None), None)
if not hwnd:
    print("CreateWindowExW failed")
    raise SystemExit(1)

if not u.RegisterHotKey(hwnd, 0xBEEF, MOD_CONTROL | MOD_NOREPEAT, VK_SPACE):
    print("RegisterHotKey FAILED")
    raise SystemExit(1)
print("hotkey registered (MOD_CONTROL | MOD_NOREPEAT)")

# settle
time.sleep(0.3)
drain([], time.time())

print("sending ONE synthetic Ctrl+Space ...")
t = time.time()
ctrl_space()
time.sleep(1.5)
events = []
drain(events, t)

print(f"WM_HOTKEY messages received: {len(events)}")
for ts, wp in events:
    print(f"   at +{ts}s wParam={wp}")

u.UnregisterHotKey(hwnd, 0xBEEF)