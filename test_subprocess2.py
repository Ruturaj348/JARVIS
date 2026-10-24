import sys
import subprocess

result = subprocess.run([sys.executable, r'C:\Users\user\OneDrive\Desktop\JARVIS\test_write.py'], capture_output=True, text=True, timeout=10)
print(f'Return code: {result.returncode}')
print(f'Stdout: {result.stdout}')
print(f'Stderr: {result.stderr}')