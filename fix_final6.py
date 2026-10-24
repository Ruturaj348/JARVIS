with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

old = b'\r\n\r\n    def _hide_sidebar'
new = b'\r\n\r\n    def _hide_sidebar'

if old in content:
    content = content.replace(old, new)
    with open('src/jarvis_frontend/activation.py', 'wb') as f:
        f.write(content)
    print('Fixed')
else:
    print('Pattern not found')
    idx = content.find(b'def _hide_sidebar')
    print('Context:', repr(content[idx-60:idx+50]))