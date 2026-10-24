with open('tests/unit/test_activation.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find the cold start test's assertions
for i, line in enumerate(lines):
    if 'assert len(launches) == 1' in line:
        print(f'Found assertion at line {i+1}')
        # Insert the missing call before the assertions
        # Find the line with "c = _stub_http"
        for j in range(i, -1, -1):
            if 'c = _stub_http' in lines[j]:
                print(f'Found stub_http at line {j+1}')
                # Insert the mock setup and activate call before the assertions
                # Find the line with "assert len(launches) == 1"
                assert_idx = lines.index('    assert len(launches) == 1, f"exactly one launch expected, got {launches}"\n')
                print(f'Found assertion at line {assert_idx+1}')
                # Insert before the assertions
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
                # Insert before the first assertion
                lines[assert_idx:assert_idx] = new_lines
                with open('tests/unit/test_activation.py', 'w', encoding='utf-8') as f:
                    f.writelines(lines)
                print('Fixed!')
                break
        break