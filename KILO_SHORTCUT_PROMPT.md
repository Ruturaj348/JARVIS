# Kilo Code — Create the JARVIS Desktop Shortcut and Verify Ctrl+Space

Work in the **extracted existing JARVIS folder**. Do not create a new project, download/restore an old ZIP, or overwrite source files with another version. Do not commit, push, run `git reset`, or run `git clean`.

## 1. Verify this exact build first

- Confirm the project root has `run_jarvis.py`, `scripts/open_dashboard.py`, `scripts/activation_bootstrap.py`, and `src/jarvis_frontend/ui/index.html`.
- Confirm `src/jarvis_frontend/ui/index.html` contains `meta name="jarvis-ui-build" content="2026.11.07-version-0.2.0"`.
- Confirm `/css/` and `/js/` asset files exist under `src/jarvis_frontend/ui/` and that `server.py` allows those directories.
- Confirm the canonical entry point is `scripts/open_dashboard.py`. Do not point a shortcut directly at `src/jarvis_frontend/launcher.py` or `run_jarvis.py`.
- Preserve `assets/icon/Jarvis.ico`; the canonical shortcut creator prefers that icon, then `assets/icons/Jarvis.ico`.
- Inspect `git status` if this is a Git checkout and preserve any existing user changes.

## 2. Create or update one Desktop shortcut

Use the shipped script instead of making an unrelated shortcut by hand:

1. Select the project virtual environment's Python if `.venv\\Scripts\\python.exe` exists; otherwise use the working Python chosen for this project.
2. Run `python scripts/create_desktop_shortcut.py` from this project root. Install only the missing shortcut/dependency requirement if necessary; do not rebuild the application.
3. Run `python scripts/create_desktop_shortcut.py --check`.
4. On Windows, read back the actual `JARVIS.lnk` and verify:
   - target is the corresponding `pythonw.exe` (or explicitly reported `python.exe` fallback),
   - arguments point to this folder's `scripts/open_dashboard.py`,
   - working directory is this project root,
   - icon points to this folder's `assets\\icon\\Jarvis.ico` (or the existing `assets\\icons\\Jarvis.ico` fallback).
5. If another old JARVIS shortcut name exists, do not create duplicates; identify and update the canonical `JARVIS.lnk` only.

## 3. Start and verify the global hotkey

- The required global combination is **Ctrl+Space**. Do not silently change it to another key combination.
- Verify `src/jarvis_frontend/activation.py` uses Win32 `RegisterHotKey` with `MOD_CONTROL | MOD_NOREPEAT` and `VK_SPACE`, and that the message loop dispatches `WM_HOTKEY` to the activation handler.
- The hotkey process must use the same project/runtime port and activation token contract as the frontend runtime. Never expose the activation token to JavaScript or print it in logs.
- Run `start_jarvis_activation.bat` from the project root, then run `python scripts/activation_bootstrap.py --check`. Use the project venv interpreter if present.
- If the user wants Ctrl+Space ready after signing in to Windows, verify `python scripts/register_activation.py status`; if not registered, use `python scripts/register_activation.py` to register the **current-user** logon startup entry, then run `python scripts/register_activation.py verify`. Do not require administrator elevation. Do not add a machine-wide registry entry or task scheduler workaround.
- If Ctrl+Space is already registered by another process, do not kill the other process or change JARVIS's shortcut. Report the conflict so it can be resolved safely.
- Verify that the activation overlay still loads `src/jarvis_frontend/ui/sidebar-host.html` and that its show/hide lifecycle remains separate from the full Normal Mode dashboard.

## 4. Real Windows acceptance test — minimum five cycles

Actually perform and log at least five repetitions on the target Windows machine:

1. Double-click `JARVIS.lnk`; confirm the UI build marker is `2026.11.07-version-0.2.0` and the supplied latest Normal Mode is displayed.
2. Press **Ctrl+Space** once; confirm the compact JARVIS sidebar becomes visible.
3. Press **Ctrl+Space** again; confirm the sidebar hides or restores the previous window according to the existing activation state machine.
4. Double-click `JARVIS.lnk` again; confirm there is no silent failure, duplicate server, or return to an older UI.
5. Check that Combat Mode and Deep Research Mode can be requested and return to Normal Mode.
6. Inspect `logs/activation_bootstrap.log`, the activation log, ports, and processes for duplicate resident instances or startup errors.

Repeat the sequence at least five times. Keep a cycle-by-cycle table of outcomes. Use `python src/jarvis_frontend/activation.py --self-test` only when no resident activation instance is holding its mutex; it verifies synthetic `WM_HOTKEY` delivery, not a physical keyboard press.

**Do not mark Ctrl+Space as verified merely because the source contains `RegisterHotKey`, a mock passes, or the application opens.** If this machine/session cannot perform the real Windows keypress test, state `NOT RUN` and list the remaining acceptance steps.

## Final report

Return the shortcut path/target/arguments/working directory/icon, runtime port and build ID, activation bootstrap/check output with tokens redacted, five cycle results, test pass/fail/skip counts, and any remaining issue. Do not claim complete success if a step was not actually run.
