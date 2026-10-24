with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Fix lines 286-294 (0-indexed 285-293)
# The injected mock code has wrong indentation
lines[285] = '    mock_sidebar.start = lambda: True\n'
lines[286] = '    mock_sidebar.hide = lambda: True\n'
lines[287] = '    mock_sidebar.is_visible = lambda: False\n'
lines[288] = '    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)\n'
lines[289] = ''
lines[289] = '    comp._activate_or_toggle()\n'
lines[290] = ''
lines[291] = '    assert len(launches) == 1, f"exactly one launch expected, got {launches}"\n'
lines[292] = '    assert comp._launching is False, "the launch flag must not stay set"\n'
lines[293] = '    assert sidebar_shows == [1], "the sidebar show must follow a successful launch"\n'

with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
    f.writelines(line + '\n' for line in lines)

print('Fixed test indentation')