with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# Fix any remaining bare CR characters
content = content.replace(b'\r\n', b'\n')
content = content.replace(b'\r', b'\n')

# Fix blank lines with spaces
content = content.replace(b'    \n', b'\n')
content = content.replace(b'     \n', b'\n')
content = content.replace(b'      \n', b'\n')

with open('src/jarvis_frontend/activation.py', 'wb') as f:
    f.write(content)

print('Cleaned up')