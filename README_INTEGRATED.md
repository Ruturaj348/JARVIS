# J.A.R.V.I.S. — Integrated Frontend + Windows-Global Activation

This build integrates the supplied sidebar UI and Neural Command Centre UI into the JARVIS Stage 0 Core runtime, with a **Windows-global Ctrl+Space activation system** that works across the OS.

## What is real in this build

### Global Activation System (New)
- **Windows-global Ctrl+Space** hotkey registered by a lightweight resident component at user logon
- **Cold start**: Press Ctrl+Space anywhere in Windows (Notepad, Chrome, desktop) → launches JARVIS runtime → opens sidebar
- **Toggle sidebar** on subsequent presses; component stays resident between uses
- **Clean shutdown**: hotkey unregistered, mutex released, stop event signaled
- **Single-instance enforcement** — duplicate registrations prevented
- **Windows logon registration** via HKCU Run key; prefers `pythonw.exe` (no console window)
- **Live status probe** via `python -B src/jarvis_frontend/activation.py --check`
- **Graceful shutdown** via `python -B src/jarvis_frontend/activation.py --stop`

### Neural Command Centre UI (Integrated)
- Browser-based Neural Command Centre UI launched in a maximized app window that **respects the Windows taskbar** (no exclusive fullscreen/kiosk; Chrome is the default browser, Edge as fallback)
- **JARVIS Sidebar** (right-edge overlay) with Chat / Tasks / Memory / Tools tabs
- **Honest chat** — no fabricated AI responses; displays "no AI backend" when disconnected
- **JARVIS Core lifecycle** wired into the visual operation state
- **Application launching with verification**: Notepad, Calculator, File Explorer, Chrome launch through the JARVIS runtime (`EXECUTE_APP` permission, Core security context), and success is reported only after process/window verification on the machine
- **YouTube / web navigation with verification**: open YouTube, YouTube search and web search run through the real default browser; `javascript:`/non-http(s) URLs are rejected with an honest error
- **Persistent local settings** (mic/screen-share/sidebar/reduced-motion now also change real runtime behavior)
- **Persistent local calendar/task state** (UI and backend reconcile after every command)
- **Real CPU/RAM/disk/battery telemetry** when `psutil` is available (GPU shows `–` because no telemetry source exists — not faked)
- **Browser microphone permission + live input-level visualizer**, with pending/denied states (mic reported unavailable — no STT/TTS subsystem)
- **Browser screen-sharing permission and state**, with requesting/denied/unavailable states
- **Sidebar, navigation, panel switching, calendar/task CRUD, notifications, Apps modal, System Info modal and settings UI**
- **Desktop launcher** with work-area maximized window (`scripts/runtime_verify.py` verifies the window geometry against the real Windows work area)
- **Hermetic Python integration tests**

### Important current limitation

The integrated project contains the Stage 0 Core foundation, the frontend, and the Windows-global activation system, but **no** Thinking/AI engine, speech-to-text subsystem, browser/Windows *automation* subsystem (launching/observing is not automation), or screen-control execution engine. Those capabilities are reported as explicit `false` capability flags and the UI labels them as not implemented rather than faking them.

The news panel shows clearly labeled **system notices** (no live news feed is configured), and the weather display shows `– / No weather feed` instead of mock values.

## Run

```bash
python -m pip install -r requirements.txt
python run_jarvis.py
```

On Windows, the launcher prefers **Google Chrome** (then Edge) and opens the UI in an app-mode window maximized inside the desktop work area.

### Global Activation (Windows)

```bash
# Enable at user logon (HKCU Run key, no elevation)
python scripts/register_activation.py

# Verify the registered command points at real files
python scripts/register_activation.py verify

# Start the resident component now
start_jarvis_activation.bat

# Check if the component is already running
python -B src/jarvis_frontend/activation.py --check

# Stop the resident component cleanly
python -B src/jarvis_frontend/activation.py --stop
```

**Cold-start test**: With no JARVIS runtime running, start the resident component (`start_jarvis_activation.bat`), press Ctrl+Space in Notepad/Chrome → JARVIS launches, sidebar opens. Press again → sidebar closes.

## UI source

The production UI is `src/jarvis_frontend/ui/index.html` and is derived from the supplied JARVIS full-screen UI source.

## Data

Runtime state is kept in `data/settings.json` and `data/tasks.json` and is local to the project.

## Verification

```bash
# Full test suite (165 tests, run twice)
python -m pytest tests/unit tests/integration -q

# Architecture boundary audit (0 issues)
python scripts/audit_boundaries.py

# Cold-start end-to-end (real SendInput Ctrl+Space)
python tools/verify_cold_start.py

# Real global hotkey test (SendInput injection)
python tools/verify_global_hotkey.py

# Boundary audit
python scripts/audit_boundaries.py
```

All 165 tests pass, boundary audit clean, cold-start end-to-end PASS.