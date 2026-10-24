import re

with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Find the exact pattern with regex
pattern = re.compile(r"mock_sidebar = type\('MockSidebar', \(\), \{\}\)\(\).*?monkeypatch\.setattr\(comp, \"_sidebar_manager\", mock_sidebar\)", re.DOTALL)

match = re.search(pattern, content)
if match:
    old = match.group(0)
    print(f'Found match at {match.start()}: {repr(match.group()[:200])}')
    
    new = '''comp._sidebar_manager = None
    mock_sidebar = type('MockSidebar', (), {})()
    mock_sidebar.start = lambda: True
    mock_sidebar.hide = lambda: True
    mock_sidebar.is_visible = lambda: False
    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)'''

    content = content.replace(match.group(0), new_code)
    with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Fixed cold start test sidebar mock')
else:
    print('Pattern not found with regex')
    # Debug
    matches = list(re.finditer(r'mock_sidebar = type', content))
    for m in matches:
        idx = m.start()
        print(f'Found at {idx}: {repr(content[idx:idx+300])}')

with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
    f.write(content)