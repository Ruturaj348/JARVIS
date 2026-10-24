with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# Fix the entire try/except block in _arrangement_monitor_loop
# The block from line 1294 to 1320 needs proper indentation

# Fix the outer try/except structure
# The structure should be:
# while (indent 8):
#     try: (indent 12)
#         if ... (indent 16)
#         try: (indent 16)
#             ... (indent 20-32)
#         except Exception: (indent 16)
#             pass
#         try: (indent 16)
#             ... (indent 20-28)
#         except Exception: (indent 16)
#             pass
#         self._arranger.make_room(...)
#         consecutive_failures = 0
#     except Exception as exc: (indent 12)
#         ...
#     self._arrangement_monitor_stop.wait(...)
# log("arrange_monitor_stopped")

# Fix the over-indented block (lines 1294-1320)
# The try at line 1294 should be at indent 12, inner content at 16, etc.

# Fix the inner try block (lines 1301-1318)
old_block = b'''                    try:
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
                    except Exception:
                        pass
                    # Re-apply arrangement
                    self._arranger.make_room(self._window_session)
                    consecutive_failures = 0
            except Exception as exc:'''

# Also fix the except Exception: at line 1308 (was over-indented)
old2 = b'            except Exception:'
new2 = b'                except Exception:'

if old2 in content:
    content = content.replace(old2, new2)
    print('Fixed outer except')

if old_block in content:
    content = content.replace(old_block, new_block)
    with open('src/jarvis_frontend/activation.py', 'wb') as f:
        f.write(content)
    print('Fixed inner try block')
else:
    print('Pattern not found')
    # Debug
    idx = content.find(b'self._arranger.make_room(self._window_session)')
    if idx >= 0:
        print(repr(content[idx-200:idx+200]))