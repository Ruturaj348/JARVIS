with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Fix the cold start test - properly mock the sidebar manager
# The issue is that comp._sidebar_manager is set to a mock, but _show_sidebar
# only calls start() if _sidebar_manager is None.
# Fix: set _sidebar_manager to None so it creates the mock, or mock the start method.

idx = content.find('test_cold_start_actually_launches_the_runtime')
if idx >= 0:
    # Find the mock sidebar setup
    idx2 = content.find('mock_sidebar = type', content.find('comp._token = "tok"', idx))
    if idx2 >= 0:
        # Replace the mock sidebar setup
        old_code = '''    mock_sidebar = type('MockSidebar', (), {})()
    mock_sidebar.start = lambda: True
    mock_sidebar.hide = lambda: True
    mock_sidebar.is_visible = lambda: False
    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)'''

        new_code = '''    # Set _sidebar_manager to None so _show_sidebar creates our mock
    comp._sidebar_manager = None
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
else:
    print('Test not found')