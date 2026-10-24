with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find the cold start test's assertion line
for i, line in enumerate(lines):
    if 'assert len(launches) == 1' in line:
        print(f'Found assertion at line {i+1}')
        assert_idx = i
        break
else:
    print('Assertion not found')
    exit(1)

# Find the stub_http line before the assertions
stub_idx = -1
for j in range(i, -1, -1):
    if 'c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])' in lines[j]:
        stub_idx = j
        print(f'Found stub_http at line {j+1}')
        break

if stub_idx >= 0:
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
    
    # Insert before the first assertion (len(launches) == 1)
    lines[i:i] = [line + '\n' for line in lines[i].split('\n')]  # This is wrong
    # Let's do it properly
    insert_lines = [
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
    lines[assert_idx:assert_idx] = new_lines
    
    with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
        f.writelines(lines)
    print('Fixed!')
else:
    print('Assertion not found')