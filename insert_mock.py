with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find the lines we need to modify
# We want to replace the sidebar manager mock with a class-level mock
# Find the line with "c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])"
stub_idx = -1
for i, line in enumerate(lines):
    if 'c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])' in line:
        print(f'Found stub_http at line {i+1}')
        stub_idx = i
        break

if stub_idx >= 0:
    # Find the comp._activate_or_toggle() call after this
    activate_idx = -1
    for i in range(stub_idx, len(lines)):
        if 'comp._activate_or_toggle()' in lines[i]:
            activate_idx = i
            print(f'Found comp._activate_or_toggle() at line {i+1}')
            break
    
    if activate_idx >= 0:
        # Insert the mock code before comp._activate_or_toggle()
        # Find the line with "comp._activate_or_toggle()"
        # Insert our mock code before it
        indent = '    '  # 4 spaces
        new_lines = [
            '\n',
            '    # Mock SidebarOverlayManager.start/hide/is_visible to avoid subprocess timeout\n',
            '    import jarvis_frontend.sidebar_overlay as sidebar_overlay\n',
            '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)\n',
            '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)\n',
            '    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))\n',
            '\n'
        ]
        # Insert before comp._activate_or_toggle()
        lines[activate_idx:activate_idx] = new_lines
        print(f'Inserted mock code before line {activate_idx+1}')
        
        with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
            f.writelines(lines)
        print('Fixed!')
    else:
        print('comp._activate_or_toggle() not found after stub_http')
else:
    print('stub_http not found')