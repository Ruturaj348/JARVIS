with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# Replace common problematic characters
replacements = {
    b'\xe2\x80\x94': b'--',      # em dash
    b'\xe2\x80\x93': b'-',       # en dash
    b'\xe2\x80\x99': b"'",       # right single quote
    b'\xe2\x80\x98': b"'",       # left single quote
    b'\xe2\x80\x9c': b'"',       # left double quote
    b'\xe2\x80\x9d': b'"',       # right double quote
    b'\xc2\xa0': b' ',           # non-breaking space
    b'\xc2\xae': b'(R)',         # registered sign
    b'\xc2\xa9': b'(c)',         # copyright
    b'\xe2\x84\xa2': b'(TM)',    # trademark
    b'\xc2\xa0': b' ',           # non-breaking space
    b'\xc3\x97': b'x',           # multiplication sign (UTF-8)
    b'\xd7': b'x',               # multiplication sign (Latin-1)
    b'\xc3\x97': b'x',           # multiplication sign (UTF-8)
    b'\xc3\x97': b'x',           # multiplication sign (duplicate)
}

for old, new in replacements.items():
    content = content.replace(old, new)

# Check for remaining non-ASCII
for i, b in enumerate(content):
    if b > 127:
        print(f'Non-ASCII at {i}: 0x{b:02x}')
        start = max(0, i-20)
        print(repr(content[max(0,i-20):i+20]))
        break
else:
    print('All ASCII clean!')

with open('src/jarvis_frontend/activation.py', 'wb') as f:
    f.write(content)

print('Cleanup complete')