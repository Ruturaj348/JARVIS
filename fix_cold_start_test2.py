with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Fix the cold start test - set _sidebar_manager to None so _show_sidebar creates mock
old_code = '''        # Mock sidebar manager to avoid subprocess timeout
    mock_sidebar = type('MockSidebar', (), {})()
    mock_sidebar.start = lambda: True
    mock_sidebar.start = lambda: True
    mock_sidebar.hide = lambda: True
    mock_sidebar.is_visible = lambda: False
    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)
    comp._activate_or_toggle()'''

new_code = '''    # Set _sidebar_manager to None so _show_sidebar creates our mock
    comp._sidebar_manager = None
    mock_sidebar = type('MockSidebar', (), {})()
    mock_sidebar.start = lambda: True
    mock_sidebar.hide = lambda: True
    mock_sidebar.is_visible = lambda: False
    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)
    comp._activate_or_toggle()'''

if old_code in content:
    content = content.replace(old_code, new_code)
    with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Fixed cold start test sidebar mock')
else:
    print('Pattern not found')
    # Debug: find the relevant section
    idx = content.find('comp._activate_or_toggle()')
    if idx >= 0:
        print(repr(content[idx-500:idx+500]))

with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
    f.write(content)