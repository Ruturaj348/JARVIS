import re

with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Fix the cold start test - set _sidebar_manager to None before calling _activate_or_toggle
# The pattern: monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)
# followed by comp._activate_or_toggle()
# Should be: comp._sidebar_manager = None; monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)

old_pattern = r'''    mock_sidebar = type\('MockSidebar', \(\), \{\}\)\(\)
    mock_sidebar\.start = lambda: True
    mock_sidebar\.start = lambda: True
    mock_sidebar\.hide = lambda: True
    mock_sidebar\.is_visible = lambda: False
    monkeypatch\.setattr\(comp, "_sidebar_manager", mock_sidebar\)
    comp\._activate_or_toggle\(\)'''

new_code = '''    comp._sidebar_manager = None
    mock_sidebar = type('MockSidebar', (), {})()
    mock_sidebar.start = lambda: True
    mock_sidebar.hide = lambda: True
    mock_sidebar.is_visible = lambda: False
    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)'''

if old_code in content:
    content = content.replace(old_code, new_code)
    with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Fixed cold start test sidebar mock')
else:
    print('Pattern not found')
    # Debug
    import re
    matches = list(re.finditer(r'mock_sidebar\s*=', content))
    for m in matches:
        idx = m.start()
        print(f'Found at {idx}: {repr(content[idx:idx+200])}')

with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
    f.write(content)