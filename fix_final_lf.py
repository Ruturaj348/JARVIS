with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

old = b'     \n'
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