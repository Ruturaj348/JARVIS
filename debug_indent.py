with open('src/jarvis_frontend/activation.py', 'rb') as f:
    content = f.read()

# The issue is in the _arrangement_monitor_loop method
# The while loop body (lines 1293-1320) has incorrect indentation
# Let me rewrite just the problematic block correctly

# Find the _arrangement_monitor_loop method
idx = content.find(b'def _arrangement_monitor_loop')
if idx == -1:
    print("Method not found")
    exit(1)

# Find the end of the method
method_start = idx
# Find the next method or end of class
method_end = content.find(b'\n    def ', idx + 1)
if method_end == -1:
    method_end = content.find(b'\n    def ', idx + 1)
if method_end == -1:
    method_end = content.find(b'\nclass ', idx + 1)
if method_end == -1:
    method_end = len(content)

method_content = content[method_start:method_end]

# The issue is in the _arrangement_monitor_loop method
# The while loop body (lines after 'while not self._arrangement_monitor_stop.is_set():')
# has incorrect indentation

# Let's extract the method and fix it
method_lines = method_content.split(b'\n')

# Find the while loop
while_idx = -1
for i, line in enumerate(method_lines):
    if b'while not self._arrangement_monitor_stop.is_set():' in line:
        while_idx = i
        break

if while_idx == -1:
    print("While loop not found")
    exit(1)

# The while loop body starts at while_idx + 1
# The body should be indented by 4 more spaces than the while line
# Current structure (wrong):
#     while ...: (indent 8)
#         try: (indent 12) -> should be 12
#             if ... (indent 16)
#             try: (indent 16)  <- should be 16
#                 ...
#             except Exception: (should be 16)
#                 pass
#             try: (should be 16)
#                 ...
#             except Exception: (should be 16)
#             except Exception as exc: (should be 12)

# Let's just rewrite the entire while loop body correctly
# This is too complex to fix with string replacement
# Let me restore from a known good state

import subprocess
result = subprocess.run(['git', 'diff', 'HEAD', 'src/jarvis_frontend/activation.py'], capture_output=True, text=True)
if result.returncode == 0 and result.stdout:
    print("Git diff available")
    # Show diff
    print(result.stdout[:5000])
else:
    print("No git diff or not a git repo")

# Alternative: just fix the specific indentation errors we know about
# The main issues are:
# 1. Line 1308: except Exception: should be at indent 16 (not 12)
# 2. Line 1319: except Exception as exc: should be at indent 12 (already fixed)
# 3. Line 1301: try: should be at indent 16 (not 20)
# 2. Line 1308: except Exception: should be at 16 (was 12, fixed)
# 3. Line 1314: except Exception: at line 1314 should be at 16
# 3. Line 1319: except Exception as exc: at 12 (fixed)
# 4. The try at line 1301 should be at indent 16 (not 20)
# 5. The inner try at line 1311 should be at 16

print("Manual fix needed - too complex for automated repair")
print("Please manually fix the indentation in _arrangement_monitor_loop method")