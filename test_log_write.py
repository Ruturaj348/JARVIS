import os
from datetime import datetime, timezone
from pathlib import Path

# Test datetime
stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
print(f"Stamp: {stamp}")

# Test LOG_DIR
import sys
sys.path.insert(0, r'C:\Users\user\OneDrive\Desktop\JARVIS\src')
from jarvis_frontend.sidebar_overlay import LOG_DIR

print(f"LOG_DIR: {LOG_DIR}")
LOG_DIR.mkdir(parents=True, exist_ok=True)
log_path = LOG_DIR / "overlay_host.log"
print(f"Log path: {log_path}")

stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
with log_path.open("a", encoding="utf-8") as fh:
    fh.write(f"{stamp} [{os.getpid()}] test\n")
print("Log written successfully")