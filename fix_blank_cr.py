with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# Fix any blank lines with spaces between methods
old = b'    \r'
new = b'\r'

if old in content:
    content = content.replace(old, new)
    with open('src/jarvis_frontend/activation.py', 'wb') as f:
        f.write(content)
    print('Fixed')
else:
    print('Pattern not found')