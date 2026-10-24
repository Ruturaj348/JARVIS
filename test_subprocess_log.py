import sys
import os
from pathlib import Path

# Add project src to path
sys.path.insert(0, r'C:\Users\user\OneDrive\Desktop\JARVIS\src')

from jarvis_frontend.sidebar_overlay import _PROJECT_ROOT, LOG_DIR
print(f'_PROJECT_ROOT = {_PROJECT_ROOT}')
print(f'LOG_DIR = {LOG_DIR}')
print(f'LOG_DIR exists = {LOG_DIR.exists()}')

# Test write
try:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "overlay_host.log"
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write("test from subprocess\n")
    print(f"Log written to {log_path}")
    print(f"Log exists = {log_path.exists()}")
except Exception as e:
    print(f"ERROR: {e}")
    import traceback
    traceback.print_exc()