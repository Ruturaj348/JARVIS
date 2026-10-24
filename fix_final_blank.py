with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# Fix the blank line with 5 spaces - should be empty line
old = b'     \r'
new = b''

if old in content:
    content = content.replace(old, new)
    with open('src/jarvis_frontend/activation.py', 'wb') as f:
        f.write(content)
    print('Fixed')
else:
    print('Pattern not found')
    idx = content.find(b'def _hide_sidebar')
    if idx >= 0:
        print(repr(content[idx-40:idx+50]))