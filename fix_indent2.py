with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

old = b'        log("arrange_monitor_stopped")\r\n\r\n\r\n    def _hide_sidebar'
new = b'        log("arrange_monitor_stopped")\r\n\r\n    def _hide_sidebar'

if old in content:
    content = content.replace(old, new)
    with open('src/jarvis_frontend/activation.py', 'wb') as f:
        f.write(content)
    print('Fixed')
else:
    print('Pattern not found')
    idx = content.find(b'def _hide_sidebar')
    print(repr(content[idx-80:idx+50]))

with open('src/jarvis_frontend/activation.py', 'wb') as f:
    f.write(content)