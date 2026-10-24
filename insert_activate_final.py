with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find the cold start test's assertion line
assert_idx = -1
stub_idx = -1
for i, line in enumerate(lines):
    if 'assert len(launches) == 1' in line:
        print(f'Found assertion at line {i+1}')
        assert_idx = i
    if 'c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])' in line:
        print(f'Found stub_http at line {i+1}')

if 'assert_idx' in locals() and 'stub_idx' in locals() and assert_idx > stub_idx:
    # Insert the mock setup and activate call before the assertions
    new_lines = [
        '\n',
        '    # Mock SidebarOverlayManager.start/hide/is_visible to avoid subprocess timeout\n',
        '    import jarvis_frontend.sidebar_overlay as sidebar_overlay\n',
        '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)\n',
        '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)\n',
        '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))\n',
        '\n',
        '    comp._activate_or_toggle()\n',
        '\n'
    ]
    lines[assert_idx:assert_idx] = [line + '\n' for line in [
        '\n',
        '    # Mock SidebarOverlayManager.start/hide/is_visible to avoid subprocess timeout',
        '    import jarvis_frontend.sidebar_overlay as sidebar_overlay',
        '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)',
        '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)',
        '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))',
        '',
        '    comp._activate_or_toggle()',
        ''
    ]]
    
    with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
        f.writelines(lines)
    print('Fixed!')
else:
    print('Could not find insertion point')