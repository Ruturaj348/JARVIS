"""Report the visible JARVIS windows (dashboard vs sidebar) and confirm they
are distinct, plus check the taskbar is not covered."""
import ctypes
import ctypes.wintypes as wt

u = ctypes.windll.user32
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, ctypes.POINTER(wt.RECT), wt.UINT]

SPI_GETWORKAREA = 0x0030


def rect(h):
    r = wt.RECT()
    u.GetWindowRect(wt.HWND(h), ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def title(h):
    n = u.GetWindowTextLengthW(h)
    if not n:
        return ""
    b = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(wt.HWND(h), b, n + 1)
    return b.value


work = wt.RECT()
u.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0)
work_area = (work.left, work.top, work.right, work.bottom)
print("Windows work area :", work_area)

rows = []


def cb(h, _l):
    if u.IsWindowVisible(h):
        t = title(h)
        if "jarvis" in t.lower():
            r = rect(h)
            rows.append({"title": t, "rect": r, "visible": True,
                         "size": (r[2] - r[0], r[3] - r[1])})
    return True


u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)

print(f"\nvisible JARVIS windows: {len(rows)}")
for r in rows:
    print(f"   {r['title']!r}  rect={r['rect']} size={r['size']}")

dashboard = [r for r in rows if "Neural" in r["title"]]
sidebar = [r for r in rows if r["title"].strip() == "J.A.R.V.I.S." and "Neural" not in r["title"]]

print()
print(f"dashboard open : {len(dashboard) > 0}")
print(f"sidebar open   : {len(sidebar) > 0}  (expected False for dashboard-only launch)")

for r in rows:
    overlaps_taskbar = r["rect"][3] > work_area[3]
    print(f"  {r['title']!r}: extends past work-area bottom (taskbar) = {overlaps_taskbar}")
