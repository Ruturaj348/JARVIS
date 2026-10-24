with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# Fix bare CR characters - replace standalone \r with \n
content = content.replace(b'\r\n', b'\n')  # Normalize CRLF to LF
content = content.replace(b'\r', b'\n')     # Replace bare CR with LF

with open('src/jarvis_frontend/activation.py', 'wb') as f:
    f.write(content)
print('Normalized line endings')