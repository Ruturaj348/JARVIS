import re

with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Use regex to find and replace the cold start test mock section
pattern = re.compile(
    r'c = _stub_http\(monkeypatch, health_sequence=\[False, False, True, True\)\)\s*\n'
    r'.*?# Mock sidebar manager to avoid subprocess timeout\n'
    r'.*?comp\._sidebar_manager = None\n'
    r'.*?mock_sidebar = type\(\'MockSidebar\', \(\), \{\}\)\(\)\n'
    r'.*?mock_sidebar\.start = lambda: True\n'
    r'.*?mock_sidebar\.hide = lambda: True\n'
    r'.*?mock_sidebar\.is_visible = lambda: False\n'
    r'.*?monkeypatch\.setattr\(comp, "_sidebar_manager", mock_sidebar\)\s*'
    r'comp\._activate_or_toggle\(\)',
    re.DOTALL
)

match = re.search(pattern, content)
if match:
    old = match.group(0)
    new = '''    c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])

    # Mock SidebarOverlayManager.start/hide/is_visible to avoid subprocess timeout
    import jarvis_frontend.sidebar_overlay as sidebar_overlay
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))

    comp._activate_or_toggle()'''

    content = content.replace(match.group(0), new)
    with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Fixed cold start test with SidebarOverlayManager class mock')
else:
    print('Pattern not found')
    # Debug
    idx = content.find('c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])')
    if idx >= 0:
        print(repr(content[idx:idx+500]))

with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
    f.write(content)