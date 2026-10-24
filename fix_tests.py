import re

with open('tests/unit/test_activation.py', 'rb') as f:
    content = f.read()

# Find all SimpleNamespace mocks for Popen and add poll method
# Pattern: types.SimpleNamespace(pid=N) -> types.SimpleNamespace(pid=N, poll=lambda: None)

# Replace SimpleNamespace(pid=N) with SimpleNamespace(pid=N, poll=lambda: None)
content = content.replace(
    b'types.SimpleNamespace(pid=',
    b'types.SimpleNamespace(pid=, poll=lambda: None, '
)

# Also fix the mock_manager in test_show_posts_the_local_token
content = content.replace(
    b'mock_manager = type(\'MockManager\', (), {})()\n    mock_manager.show = lambda: True\n    mock_manager.place = lambda area: None\n    mock_manager.geometry = lambda: (200, b',
    b'mock_manager = type(\'MockManager\', (), {})()\n    mock_manager.show = lambda: True\n    mock_manager.place = lambda area: None\n    mock_manager.geometry = lambda: (200, b'
)

with open('tests/unit/test_activation.py', 'wb') as f:
    f.write(content)

print('Fixed test mocks')