with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    content = f.read()

old = '''mock_sidebar = type('MockSidebar', (), {})()
    mock_sidebar.start = lambda: True
    mock_sidebar.start = lambda: True
    mock_sidebar.hide = lambda: True
    mock_sidebar.is_visible = lambda: False
    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)'''

new_code = '''comp._sidebar_manager = None
    mock_sidebar = type('MockSidebar', (), {})()
    mock_sidebar.start = lambda: True
    mock_sidebar.hide = lambda: True
    mock_sidebar.is_visible = lambda: False
    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)'''

if old in content:
    content = content.replace(old, new)
    with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Fixed cold start test sidebar mock')
else:
    print('Pattern not found')
    # Debug: find the pattern
    import re
    matches = list(re.finditer(r'mock_sidebar = type', content))
    for m in matches:
        idx = m.start()
        print(f'Found at {idx}: {repr(content[idx:idx+200])}')

with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
    f.write(content)