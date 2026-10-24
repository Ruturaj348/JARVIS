# Complete rewrite of _arrangement_monitor_loop method with correct indentation
# This will replace the entire method in activation.py

new_method = '''
    def _arrangement_monitor_loop(self) -> None:
        """High-frequency polling loop (5ms interval) that aggressively
        prevents re-maximization by clearing WS_MAXIMIZE style and forcing
        normal state. Runs at ~200Hz with proper handle validation and
        consecutive failure detection."""
        assert self._arrangement_monitor_stop is not None
        assert self._window_session is not None
        import ctypes
        import ctypes.wintypes as wt
        GWL_STYLE = -16
        WS_MAXIMIZE = 0x01000000
        SW_SHOWNORMAL = 1
        _IsWindow = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND)(
            ("IsWindow", ctypes.windll.user32))
        _GetWindowLongW = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.wintypes.HWND, ctypes.c_int)(
            ("GetWindowLongW", ctypes.windll.user32))
        _SetWindowLongW = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.wintypes.HWND, ctypes.c_int, ctypes.c_long)(
            ("SetWindowLongW", ctypes.windll.user32))
        _ShowWindow = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.c_int)(
            ("ShowWindow", ctypes.windll.user32))
        hwnd = self._window_session.hwnd
        log("arrange_monitor_started_polling", interval_ms=5)
        consecutive_failures = 0
        while not self._arrangement_monitor_stop.is_set():
            try:
                if self._window_session is not None and self._sidebar_visible:
                    # Check if window handle is still valid
                    if not _IsWindow(ctypes.wintypes.HWND(hwnd)):
                        log("arrange_monitor_window_gone", hwnd=hwnd)
                        break
                    # Aggressively clear WS_MAXIMIZE style bit
                    try:
                        style = ctypes.windll.user32.GetWindowLongW(
                            ctypes.wintypes.HWND(hwnd), GWL_STYLE)
                        if style & 0x01000000:
                            ctypes.windll.user32.SetWindowLongW(
                                ctypes.wintypes.HWND(hwnd), GWL_STYLE,
                                style & ~0x01000000)
                    except Exception:
                        pass
                    # Force normal state
                    try:
                        ctypes.windll.user32.ShowWindow(
                            ctypes.wintypes.HWND(hwnd), SW_SHOWNORMAL)
                    except Exception:
                        pass
                    # Re-apply arrangement
                    self._arranger.make_room(self._window_session)
                    consecutive_failures = 0
            except Exception as exc:
                consecutive_failures += 1
                if consecutive_failures > 10:
                    log("arrange_monitor_too_many_failures", error=repr(exc))
                    break
                log("arrange_monitor_error", error=repr(exc))
            self._arrangement_monitor_stop.wait(0.005)  # 5ms = 200Hz
        log("arrange_monitor_stopped")
'''

# Read the file
with open('src/jarvis_frontend/activation.py', 'r') as f:
    content = f.read()

# Find the _arrangement_monitor_loop method
start = content.find('def _arrangement_monitor_loop(self) -> None:')
if start == -1:
    print("Method not found")
    exit(1)

# Find the end of the method (next method or class)
end = content.find('\n    def ', content.find('\n', content.find('def _arrangement_monitor_loop')) + 1)
if end == -1:
    end = content.find('\nclass ', content.find('def _arrangement_monitor_loop'))
if end == -1:
    end = len(content)

# Replace the method
new_content = content[:content.find('def _arrangement_monitor_loop')] + new_method + content[content.find('\n    def ', content.find('def _arrangement_monitor_loop') + 1):]

with open('src/jarvis_frontend/activation.py', 'w') as f:
    f.write(new_content)

print('Replaced _arrangement_monitor_loop method')