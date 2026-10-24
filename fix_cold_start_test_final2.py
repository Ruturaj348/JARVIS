import re

with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Use a more flexible pattern
old = '''    c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])

        # Mock sidebar manager to avoid subprocess timeout
        comp._sidebar_manager = None
        mock_sidebar = type('MockSidebar', (), {})()
        mock_sidebar.start = lambda: True
        mock_sidebar.hide = lambda: True
        mock_sidebar.is_visible = lambda: False
        monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)
        comp._activate_or_toggle()'''

new = '''    c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])

    # Mock SidebarOverlayManager.start/hide/is_visible to avoid subprocess timeout
    import jarvis_frontend.sidebar_overlay as sidebar_overlay
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))

    comp._activate_or_toggle()'''

if old in content:
    content = content.replace(old, new)
    with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Fixed cold start test with SidebarOverlayManager class mock')
else:
    print('Pattern not found')
    # Debug: show what we have
    idx = content.find('c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])')
    if idx >= 0:
        print(repr(content[idx:idx+500]))

with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
    f.write(content)