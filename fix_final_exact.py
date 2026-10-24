import re

with open('tests/unit/test_activation.py', 'rb') as f:
    content = f.read()

# The exact pattern to match
old = (b'c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])\r\n\r\n\r\n\r\n'
       b'        # Mock sidebar manager to avoid subprocess timeout\r\n\r\n'
       b'    comp._sidebar_manager = None\r\n'
       b'    mock_sidebar = type(\'MockSidebar\', (), {})()\r\n'
       b'    mock_sidebar.start = lambda: True\r\n'
       b'    mock_sidebar.start = lambda: True\r\n'
       b'    mock_sidebar.hide = lambda: True\r\n'
       b'    mock_sidebar.is_visible = lambda: False\r\n'
       b'    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)\r\n\r\n\r\n'
       b'    comp._activate_or_toggle()')

new = b'''    c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])

    # Mock SidebarOverlayManager.start to avoid subprocess timeout
    import jarvis_frontend.sidebar_overlay as sidebar_overlay
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))

    comp._activate_or_toggle()'''

with open('tests/unit/test_activation.py', 'rb') as f:
    content = f.read()

if old in content:
    content = content.replace(old, new)
    with open('tests/unit/test_activation.py', 'wb') as f:
        f.write(content)
    print('Fixed cold start test with SidebarOverlayManager mock')
else:
    print('Pattern not found')
    # Debug
    idx = content.find(b'c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])')
    if idx >= 0:
        print(repr(content[idx:idx+500]))

with open('tests/unit/test_activation.py', 'wb') as f:
    f.write(content)