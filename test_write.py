from pathlib import Path
import os

p = Path(os.environ.get("TEMP", ".")) / "test_host_write.log"
p.write_text("hello\n", encoding="utf-8")
print(f"Written to {p}")