"""Verify the per-user Windows logon startup entry without parsing quoting
by hand."""
import os
import shlex
import winreg

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_READ)
val, _t = winreg.QueryValueEx(key, "JARVIS_Activation")
winreg.CloseKey(key)

parts = shlex.split(val)
exe, script = parts[0], parts[1]

print("Run value   :", val)
print()
print("interpreter    :", exe)
print("  exists      :", os.path.isfile(exe))
print("  is pythonw  :", os.path.basename(exe).lower() == "pythonw.exe", "(no console window)")
print("script        :", script)
print("  exists      :", os.path.isfile(script))
print("  is activation:", os.path.basename(script) == "activation.py")
print("  serve-only  :", "--serve-only" in parts[2:])
print("  dashboard   :", "index.html" in " ".join(parts))
print("scope         : HKCU (current user, no elevation required)")
