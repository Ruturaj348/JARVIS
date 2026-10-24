with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# Fix the entire over-indented block (lines 1294-1320)
# Reduce indentation by 8 spaces (2 levels) for lines 1294-1320

# Fix the while loop body (line 1293-1320)
# The while loop is at indent 8, its body should be at 12, not 20

# Replace the over-indented block
old_block = b'''            try:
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
                        pass
                    # Re-apply arrangement
                    self._arranger.make_room(self._window_session)
                    consecutive_failures = 0
            except Exception as exc:'''

new_block = b'''                try:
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
                        pass
                    # Re-apply arrangement
                    self._arranger.make_room(self._window_session)
                    consecutive_failures = 0
            except Exception as exc:'''

if old_block in content:
    content = content.replace(old_block, new_block)
    with open('src/jarvis_frontend/activation.py', 'wb') as f:
        f.write(content)
    print('Fixed main block')
else:
    print('Pattern not found')
    # Debug
    idx = content.find(b'self._arranger.make_room(self._window_session)')
    if idx >= 0:
        print(repr(content[idx-200:idx+200]))