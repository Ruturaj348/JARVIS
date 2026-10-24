with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()
old = b'\n\n    def _hide_sidebar'
new = b'\n\n    def _hide_sidebar'
print('Old in content:', old in content)
if old in content:
    content = content.replace(old, new)
    with open('src/jarvis_frontend/activation.py', 'wb') as f:
        f.write(content)
    print('Fixed')
else:
    print('Pattern not found')