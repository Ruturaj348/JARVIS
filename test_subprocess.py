import sys
import os
from pathlib import Path
import subprocess

code = 'from pathlib import Path; import os; p = Path(os.environ.get("TEMP", ".")) / "test_host_write.log"; p.write_text("hello\n", encoding="utf-8")'
result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=10)
print(f'Return code: {result.returncode}')
print(f'Stdout: {result.stdout}')
print(f'Stderr: {result.stderr}')
test_file = Path(os.environ.get('TEMP', '.')) / 'test_host_write.log'
print(f'Test file exists: {test_file.exists()}')
if test_file.exists():
    print(f'Content: {test_file.read_text()}')