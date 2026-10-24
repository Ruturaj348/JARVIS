with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# The issue: lines 1294-1320 were over-corrected
# Restore proper indentation for the while loop body

lines = content.split(b'\n')

# Fix lines 1294-1320 (0-indexed 1293-1319)
# Line 1293 (0-indexed 1293): while loop at indent 8
# Line 1294: try: at indent 12
# Line 1295: if at indent 16
# Line 1301: try at indent 16
# Line 1308: except at indent 16
# Line 1311: try at indent 16
# Line 1314: except at indent 16
# Line 1317: make_room at 16
# Line 1318: consecutive_failures = 0 at 16
# Line 1319: except at 12
# Line 1318: wait at 12
# Line 1318: log at 8

# Fix the specific lines that were over-corrected
for i in range(1293, 1320):
    if i < len(content.split(b'\n')):
        line = content.split(b'\n')[i]
        if b'try:' in line and b'style = ctypes.windll' in content.split(b'\n')[i+1]:
            # This is the inner try at line 1301 - should be indent 16
            pass

# Let's just fix the specific lines that are wrong
# The try: at line 1301 should be at indent 16 (4 spaces more than outer try at 12)
# The except at line 1308 should be at 16
# The try at line 1311 should be at 16
# The except at 1314 at 16
# make_room at 16
# except at 12

# Let's just rewrite the whole block correctly
# Lines 1293-1320 (0-indexed 1293-1319)

# Restore from a known good backup or rewrite the block
# Since we've messed up, let me restore from the original structure

# Read original file from git or backup
import subprocess
result = subprocess.run(['git', 'show', 'HEAD:src/jarvis_frontend/activation.py'], capture_output=True, text=True)
if result.returncode == 0:
    with open('src/jarvis_frontend/activation.py', 'w') as f:
        f.write(result.stdout)
    print('Restored from git')
else:
    print('No git repo, manual fix needed')