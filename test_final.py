import traceback

code = """
def _arrangement_monitor_loop(self):
    assert self._arrangement_monitor_stop is not None
    assert self._window_session is not None
    import ctypes
    import ctypes.wintypes as wt
    GWL_STYLE = -16
    WS_MAXIMIZE = 0x01000000
    SW_SHOWNORMAL = 1
    _IsWindow = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND)(("IsWindow", ctypes.windll.user32))
    _GetWindowLongW = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.wintypes.HWND, ctypes.c_int)(("GetWindowLongW", ctypes.windll.user32))
    _SetWindowLongW = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.wintypes.HWND, ctypes.c_int, ctypes.c_long)(("SetWindowLongW", ctypes.windll.user32))
    _ShowWindow = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.c_int)(("ShowWindow", ctypes.windll.user32))
    hwnd = self._window_session.hwnd
    log("arrange_monitor_started_polling", interval_ms=5)
    consecutive_failures = 0
    while not self._arrangement_monitor_stop.is_set():
        try:
            if self._window_session is not None and self._sidebar_visible:
                if not _IsWindow(ctypes.wintypes.HWND(hwnd)):
                    log("arrange_monitor_window_gone", hwnd=hwnd)
                    break
                try:
                    style = ctypes.windll.user32.GetWindowLongW(ctypes.wintypes.HWND(hwnd), GWL_STYLE)
                    if style & 0x01000000:
                        ctypes.windll.user32.SetWindowLongW(ctypes.wintypes.HWND(hwnd), GWL_STYLE, style & ~0x01000000)
                except Exception:
                    pass
                try:
                    ctypes.windll.user32.ShowWindow(ctypes.wintypes.HWND(hwnd), SW_SHOWNORMAL)
                except Exception:
                    pass
                self._arranger.make_room(self._window_session)
                consecutive_failures = 0
            except Exception as exc:
                pass
            self._arrangement_monitor_stop.wait(0.005)
        log("arrange_monitor_stopped")
"""

try:
    compile(code, '<string>', 'exec')
    print('Compiles OK')
except SyntaxError as e:
    print('Syntax error:', e)
    import traceback
    traceback.print_exc()