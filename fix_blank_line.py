with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()
# Fix blank line between methods
content = content.replace(
    b'        log("arrange_monitor_stopped")\n\n    def _hide_sidebar',
    b'        log("arrange_monitor_stopped")\n\n    def _hide_sidebar'
)
with open('src/jarvis_frontend/activation.py', 'wb') as f:
    f.write(content)
print('Fixed blank line between methods')