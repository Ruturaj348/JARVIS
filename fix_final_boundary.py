with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()
# The issue: blank line at indent 0 between methods
# Current: log line (indent 8) + blank line (indent 0) + method def (indent 4)
# Should be: log line (indent 8) + blank line with indent 4 + method def (indent 4)
old = b'\n\n    def _hide_sidebar'
new = b'\n    \n    def _hide_sidebar'
if old in content:
    content = content.replace(old, new)
    with open('src/jarvis_frontend/activation.py', 'wb') as f:
        f.write(content)
    print('Fixed')
else:
    print('Pattern not found')
    idx = content.find(b'def _hide_sidebar')
    if idx >= 0:
        print(repr(content[idx-60:idx+50]))