with open('tests/unit/test_activation.py', 'rb') as f:
    content = f.read()

# Find the cold start test section
idx = content.find(b'c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])')
if idx == -1:
    print('Start not found')
    exit(1)

# Find the end of the block to replace (up to comp._activate_or_toggle())
end_idx = content.find(b'comp._activate_or_toggle()', idx)
if end_idx == -1:
    print('End not found')
    exit(1)

# Include the 'comp._activate_or_toggle()' line
end_idx += len(b'comp._activate_or_toggle()')

old_block = content[idx:end_idx]
print('Found block length:', len(old_block))

new_block = b'''    c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])

    # Mock SidebarOverlayManager.start to avoid subprocess timeout
    import jarvis_frontend.sidebar_overlay as sidebar_overlay
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))

    comp._activate_or_toggle()'''

new_content = content[:idx] + new_block + content[idx + len(old_block):]

with open('tests/unit/test_activation.py', 'wb') as f:
    f.write(content[idx:idx] + new_block + content[idx + len(old_block):])

print('Fixed cold start test')