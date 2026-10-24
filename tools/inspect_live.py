import subprocess
import sys

out = subprocess.run(
    ["wmic", "process", "where",
     "(Name='pythonw.exe' or Name='python.exe')",
     "get", "ProcessId,CommandLine", "/format:csv"],
    capture_output=True, text=True)

rows = [l.strip() for l in out.stdout.splitlines() if l.strip()]
targets = ("activation.py", "sidebar_overlay.py", "run_jarvis.py")
hits = [l for l in rows if any(t in l for t in targets)]

print(f"rows={len(rows)} hits={len(hits)}")
for l in hits:
    print(" ", l)

# Which overlay command ports are listening?
net = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True)
listening = [l.split() for l in net.stdout.splitlines() if "LISTENING" in l]
print("\nlistening loopback ports of interest:")
for parts in listening:
    local = parts[1]
    if local.startswith("127.0.0.1:") and not local.endswith(":8765"):
        print("  ", local, "pid=", parts[-1])
    if local.endswith(":8765"):
        print("   RUNTIME", local, "pid=", parts[-1])