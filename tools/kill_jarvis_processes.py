"""Kill every JARVIS-related process so a cold-start test is not contaminated
by a stale resident activation component, overlay host, or runtime."""
import subprocess
import sys
import time
from pathlib import Path

def ps():
    out = subprocess.run(
        ["wmic", "process", "where", "(Name='python.exe' or Name='pythonw.exe')",
         "get", "ProcessId,CommandLine", "/format:csv"],
        capture_output=True, text=True)
    return [l for l in out.stdout.splitlines() if l.strip() and "ProcessId" not in l]

PATTERNS = ("activation.py", "sidebar_overlay.py", "run_jarvis.py", "http.server")


def kill_by_title() -> list[tuple[str, str]]:
    """Kill JARVIS browser windows by TITLE.

    cmdline matching alone misses them: Chrome relaunches a tab/window
    without the original --app URL, so the dashboard/sidebar windows from an
    earlier session look like ordinary Chrome windows.
    """
    killed = []
    for title in ("J.A.R.V.I.S.*",):
        out = subprocess.run(
            ["taskkill", "/F", "/FI", f"WINDOWTITLE eq {title}"],
            capture_output=True, text=True)
        if out.returncode == 0:
            pulled = [l for l in out.stdout.splitlines() if "PID" in l or "pid" in l]
            killed.append((f"title={title}", "; ".join(pulled[:3])))
    return killed


def kill_port_holder(port: int = 8765) -> list[str]:
    """Kill whatever is listening on the JARVIS runtime port.

    Matching by command line alone can miss a runtime launched earlier (for
    example one relaunched with an amended command line), which would keep
    the old process — running old code — bound to the port and silently
    answering every request.
    """
    killed = []
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"],
                             capture_output=True, text=True, timeout=30)
    except Exception:
        return killed
    pids = set()
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 5 and "LISTENING" in parts[3] and parts[1].endswith(f":{port}"):
            if parts[-1].isdigit():
                pids.add(parts[-1])
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
        killed.append(f"port{port}:pid={pid}")
    return killed


def main():
    """Kill every JARVIS-related process, including browser windows pointed
    at our own runtime port (the sidebar overlay and the dashboard).

    Also removes the stale coordination files a killed component can leave
    behind, so a later test or run never talks to a dead port.
    """
    killed = []
    for _ in range(3):                      # repeat: new children may appear
        for line in ps():
            for pat in PATTERNS + ("127.0.0.1:8765", "localhost:8765"):
                if pat in line:
                    pid = line.rsplit(",", 1)[-1].strip()
                    if pid.isdigit():
                        subprocess.run(["taskkill", "/F", "/PID", pid],
                                       capture_output=True)
                        killed.append((pat, pid))
                    break
        killed.extend(kill_by_title())
        killed.extend(kill_port_holder(8765))
        time.sleep(1)

    if not killed:
        print("no JARVIS processes found")
    else:
        for entry in killed:
            if isinstance(entry, tuple):
                pat, pid = entry
                print(f"killed {pat} {pid}" if pat.startswith("title=") else f"killed {pat} pid={pid}")
            else:
                print(f"killed {entry}")

    _clear_stale_state()
    print("cleanup done")
    return 0


def _clear_stale_state() -> None:
    """Remove leftover coordination files so nothing points at a dead port."""
    root = Path(__file__).resolve().parents[1] / "data"
    for name in ("overlay_port.json", "activation_api.json"):
        try:
            f = root / name
            if f.exists():
                f.unlink()
                print(f"removed stale {name}")
        except Exception:
            pass

if __name__ == "__main__":
    sys.exit(main())