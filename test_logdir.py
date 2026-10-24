from pathlib import Path
import os

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = _PROJECT_ROOT / "logs"
print(f"__file__ = {__file__}")
print(f"_PROJECT_ROOT = {_PROJECT_ROOT}")
print(f"LOG_DIR = {LOG_DIR}")
print(f"LOG_DIR exists = {LOG_DIR.exists()}")

LOG_DIR.mkdir(parents=True, exist_ok=True)
log_path = LOG_DIR / "overlay_host.log"
with log_path.open("a", encoding="utf-8") as fh:
    fh.write("test\n")
print(f"Log written to {log_path}")
print(f"Log exists = {log_path.exists()}")