"""Manual --stop verification against a live resident component.

  1. start the activation component
  2. start a JARVIS runtime (so the component has a backend to talk to)
  3. run `activation.py --stop` and confirm a clean exit
  4. confirm hotkey_unregistered + mutex_released + the process is gone
Exit 0 = stop works cleanly; 1 = broken.
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = Path(sys.executable)
PYW = PY.with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else str(PY)
ACT = ROOT / "src" / "jarvis_frontend" / "activation.py"
PORT = "8771"
LOG = ROOT / "logs" / "activation.log"


def run_activation():
    return subprocess.Popen([INTERP, "-B", str(ACT), "--port", PORT],
                            cwd=str(ROOT), creationflags=0x08000000,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def start_runtime():
    """Start a real runtime on a spare port so the component can talk to it."""
    code = (
        "import sys, time;"
        "sys.path.insert(0, r'C:/Users/user/OneDrive/Desktop/JARVIS/src');"
        "from jarvis_frontend.server import start_server;"
        "s,r,u = start_server(runtime=None, host='127.0.0.1', port=%s);"
        "time.sleep(240)" % PORT
    )
    return subprocess.Popen([INTERP, "-B", "-c", code], cwd=str(ROOT),
                            creationflags=0x08000000,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    if LOG.exists():
        LOG.unlink()

    act = run_activation()
    print(f"[1] activation started pid={act.pid}")
    time.sleep(4)

    rt = start_runtime()
    print(f"[2] runtime started pid={rt.pid}")
    # wait for health
    import urllib.request
    ok = False
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=2) as r:
                if r.status == 200:
                    ok = True
                    break
        except Exception:
            pass
        time.sleep(0.4)
    print(f"    runtime healthy: {ok}")

    print("[3] running --stop ...")
    r = subprocess.run([PY, "-B", str(ACT), "--stop", "--port", PORT],
                       cwd=str(ROOT), capture_output=True, text=True, timeout=60)
    print(f"    exit={r.returncode}  stdout={r.stdout.strip()!r}  stderr={r.stderr.strip()[:200]!r}")

    # wait for exit
    gone = False
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if act.poll() is not None:
            gone = True
            break
        time.sleep(0.3)
    print(f"    activation exited: {gone}")

    text = LOG.read_text(encoding="utf-8", errors="replace") if LOG.exists() else ""
    unreg = "hotkey_unregistered" in text
    mutex_released = "mutex_released" in text
    print(f"    hotkey_unregistered: {unreg}")
    print(f"    mutex_released:      {mutex_released}")
    if r.returncode != 0:
        print("\n--- relevant log lines ---")
        for l in text.splitlines():
            if "stop" in l or "unregister" in l or "mutex" in l:
                print("   ", l)

    # cleanup runtime
    if rt.poll() is None:
        rt.terminate()
        try:
            rt.wait(timeout=5)
        except Exception:
            rt.kill()

    ok_all = r.returncode == 0 and gone and unreg and mutex_released
    print("\nRESULT:", "PASS — --stop shuts down cleanly" if ok_all else "FAIL")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())