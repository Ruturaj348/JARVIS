# MANUAL QA CHECKLIST — J.A.R.V.I.S. Combat Mode UI

Repeatable verification procedure for human QA (or an automated browser driver).
Automated companions: `tests/index.html` (logic) and `node tests/verify-static.js` (packaging).

## How to launch

1. Extract the ZIP anywhere.
2. Double-click `index.html` (opens in Edge/Chrome), **or** serve the folder:
   `python -m http.server 8080` then open `http://localhost:8080`.
3. Press `?` inside the app to see the shortcut overlay.

## Checklist

| # | Check | Expected result | Pass |
|---|-------|-----------------|------|
| 1 | Open `index.html` at 1366x768 and 1920x1080 | Core renders centred, no scrollbars, no clipped HUD | ☐ |
| 2 | Initial state | `READY` label in core, "SYSTEMS ONLINE / COMBAT MODE ACTIVATED" at bottom | ☐ |
| 3 | Type a command and press EXECUTE | LISTENING → ANALYZING → EXECUTING; task panel fills with steps | ☐ |
| 4 | Press `M` (demo voice) | Clearly-labelled simulated listening, then standard task runs | ☐ |
| 5 | Demo bar: STANDARD | Completes: COMPLETED state, summary block, RETURN TO READY works | ☐ |
| 6 | Demo bar: APPROVAL | Mid-task: AWAITING INPUT, amber decision dialog; APPROVE resumes, REJECT cancels | ☐ |
| 7 | Demo bar: FAILURE | ERROR state with SERVO_TIMEOUT; RETRY restarts task; RESET returns to READY | ☐ |
| 8 | ABORT during EXECUTING | Task stops immediately, state returns to READY, event logged | ☐ |
| 9 | ABORT while idle | Toast "No active task to stop." (no fake action) | ☐ |
| 10 | EXECUTE while a task is active | Toast "Unavailable while a task is active" (clear feedback) | ☐ |
| 11 | `T` / chevron | Task panel collapses/expands; collapsed state shows header only | ☐ |
| 12 | FULL ACTIVITY toggle | Activity log expands/collapses inside panel | ☐ |
| 13 | `Esc` during dialog | Rejects decision (never approves) | ☐ |
| 14 | `Ctrl+Enter` during dialog | Approves decision (explicit two-key action) | ☐ |
| 15 | `?` help overlay | Opens/closes with `?` / `Esc` / close button / backdrop click | ☐ |
| 16 | Resize to ~800x600 | Core scales (vmin), panels overlay, no overflow/distortion | ☐ |
| 17 | Console (F12) | No errors, no missing-asset warnings during a full run | ☐ |
| 18 | `node tests/verify-static.js` | All checks pass, exit code 0 | ☐ |
| 19 | `tests/index.html` | All unit tests pass | ☐ |
| 20 | Reduced motion | Set "Show animations in Windows" off (or DevTools rendering emulation): rings stop spinning, particles disappear, state changes still visible | ☐ |
| 21 | Background tab during task | Return: elapsed timer still correct, no animation backlog | ☐ |
| 22 | Offline | Disconnect network and reload: app fully functional | ☐ |

## Known demonstration-only behaviour (not defects)

- All task progress is simulated locally by the demo scenarios.
- The microphone button is a labelled demo: it opens no mic and runs no speech recognition.
- In standalone mode, outbound adapter events are recorded in memory only
  (`JARVIS_COMBAT.getOutLog()`); no backend is contacted.
- Retrying a failed demo task restarts the whole scenario (demo simplification).
