with open('tests/unit/test_activation.py', 'rb') as f:
    content = f.read()

# Normalize line endings to LF
content = content.replace(b'\r\n', b'\n')

old = (b'c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])\n\n\n\n'
       b'        # Mock sidebar manager to avoid subprocess timeout\n\n'
       b'    comp._sidebar_manager = None\n'
       b'    mock_sidebar = type(\'MockSidebar\', (), {})()\n'
       b'    mock_sidebar.start = lambda: True\n'
       b'    mock_sidebar.hide = lambda: True\n'
       b'    mock_sidebar.is_visible = lambda: False\n'
       b'    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)\n\n\n'
       b'    comp._activate_or_toggle()')

new = (b'    c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])\n\n'
       b'    # Mock SidebarOverlayManager.start/hide/is_visible to avoid subprocess timeout\n'
       b'    import jarvis_frontend.sidebar_overlay as sidebar_overlay\n'
       b'    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)\n'
       b'    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)\r\n'
       b'    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))\r\n\r\n'
       b'    comp._activate_or_toggle()')

if old in content:
    content = content.replace(old, new)
    with open('tests/unit/test_activation.py', 'wb') as f:
        f.write(content)
    print('Fixed cold start test with SidebarOverlayManager class mock')
else:
    print('Pattern not found')
    idx = content.find(b'c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])')
    if idx >= 0:
        print(repr(content[idx:idx+500]))

with open('tests/unit/test_activation.py', 'wb') as f:
    f.write(content)