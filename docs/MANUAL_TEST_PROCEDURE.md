# Manual Windows test procedure

Everything below that is marked **UNVERIFIED** requires a human at the
machine with a real keyboard. Automated tests (including OS-level
`SendInput` keypresses) prove the Win32 registration and message path, but
they cannot prove that *your* physical keypress reaches Windows while your
applications have focus.

## 0. Preconditions (already verified by the automated checks)

```powershell
cd C:\Users\user\OneDrive\Desktop\JARVIS
python -B tools/kill_jarvis_processes.py          # clean slate
python -B tools/check_logon_entry.py              # logon entry is correct
```

## 1. Passive startup — no window may appear

```powershell
.\start_jarvis_activation.bat
```

Expect: the command prints *"activation component is running (PID …)"* and
exits. **No sidebar, no dashboard, no browser window.**

Check it is resident (no VS Code, no terminal needed after this point):

```powershell
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
  Where-Object CommandLine -match 'activation\.py'
```

Status: **PASS (automated)** — `tools/verify_passive_startup.py`

## 2. Ctrl+Space with Google Chrome focused

1. Open Chrome, load any page, click inside the page.
2. Press **Ctrl + Space**.
3. Expect: the compact J.A.R.V.I.S. sidebar appears on the right edge and
   Chrome's window shrinks so nothing is hidden behind it.
4. Press **Ctrl + Space** again — the sidebar hides and Chrome returns to its
   original size and position.
5. Repeat **at least 5 times**. Confirm the window does not get narrower each
   time.

Status: **UNVERIFIED** — physical keypress not yet performed.

## 3. Ctrl+Space with Notepad focused

1. Open Notepad. (Maximize it for step 2; restore it and drag it wide for
   step 3.)
2. Press **Ctrl + Space** — the sidebar opens and Notepad fills the area to
   the left of it.
3. Press **Ctrl + Space** — Notepad returns maximized.
4. Un-maximize Notepad, make it wide, then repeat. Confirm it keeps its
   position and only its width is reduced.

Status: **UNVERIFIED** — physical keypress not yet performed.

## 4. Cold start (runtime stopped, activation resident)

1. From the check above, confirm `pythonw activation.py` is still running.
2. Stop the main runtime if it is up:
   ```powershell
   Get-NetTCPConnection -LocalPort 8765 -State Listen |
     ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
   ```
3. Close every JARVIS browser window.
4. Press **Ctrl + Space**. Expect: no dashboard, no browser — only the
   sidebar, after the backend starts.

Status: **UNVERIFIED** — physical keypress not yet performed.
   (The automated equivalent is `tools/verify_cold_start.py`, which passes.)

## 5. Taskbar

With the sidebar open and with the dashboard open, confirm the Windows
taskbar is still visible and clickable.

Status: **PASS (automated geometry)** — taskbar rect `(0,824,1536,864)`
and work area `(0,0,1536,824)` confirmed by
`SystemParametersInfoW(SPI_GETWORKAREA)`.

## 6. Dashboard (unchanged entry point)

```powershell
python -B scripts/open_dashboard.py
```

Expect: the full Neural Command Centre opens, maximized, taskbar visible,
and the sidebar is **not** toggled.

Status: **PASS** — verified this session; the window was observed at
`J.A.R.V.I.S. — Neural Command Centre` and only the dashboard opened.

## Quick failure triage

| Symptom | Where to look |
|---|---|
| Nothing happens on Ctrl+Space | `logs/activation.log` — look for `hotkey_registered`/`hotkey_event_received` |
| Sidebar opens but app is not resized | `logs/activation.log` — `arrange_capture_none` / `arrange_make_room` notes |
| White strip between app and sidebar | `logs/sidebar_render_no_white_band.png` is the reference; re-run `tools/verify_no_white_line.py` |
| Dashboard opens on Ctrl+Space | The activation component must run `activation.py`, not `run_jarvis.py` |
