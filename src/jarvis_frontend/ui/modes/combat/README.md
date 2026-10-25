# J.A.R.V.I.S. Combat Mode UI

A cinematic, high-focus **Combat Mode** interface for an existing Iron
Man-inspired J.A.R.V.I.S. desktop assistant. Built as a self-contained
HTML/CSS/vanilla-JavaScript presentation layer with a large animated
J.A.R.V.I.S. core, seven real operating states, a task execution panel,
consequential-decision confirmations, and a documented adapter for the real
JARVIS runtime.

> Combat Mode is a **presentation and interaction layer only**. It performs no
> operating-system actions, executes no commands, and holds no privileges.
> Real task execution always remains the responsibility of the existing
> authorised JARVIS engine.

---

## 1. Quick start (Windows)

**Option A — direct open (fastest):**

1. Extract this folder anywhere.
2. Double-click `index.html`. It opens in Edge or Chrome and runs entirely
   offline.

**Option B — local server (recommended for clean asset paths):**

```bat
cd JARVIS-Combat-Mode-UI
python -m http.server 8080
```

Then open `http://localhost:8080`.

**Option C — embed in your WebView2 shell:** see `INTEGRATION.md`. The UI
auto-detects the WebView2 bridge (`window.chrome.webview`) and switches from
standalone demo mode to runtime mode by itself.

No build step. No internet access required. No dependencies.

## 2. What you see

| Zone | Content |
|------|---------|
| Top-left | Reticle emblem, **J.A.R.V.I.S.**, *Combat Mode* |
| Top-right | **Full Access \| Max Intelligence**, live status dot, help (`?`) button |
| Centre | Layered arc-reactor core: tick ring, counter-rotating segmented rings, radar sweep, progress arc, glowing centre disc with the J.A.R.V.I.S. wordmark and the current state label |
| Under core | Elapsed timer (`T+mm:ss`) and live status message |
| Right | Task execution panel: title, progress bar, ordered stages with pending/running/completed/failed markers, current-stage detail, expandable full activity log, completion summary, error block with retry |
| Left | Recent-event feed (last 4 events) and the clearly-labelled **DEMO · SIMULATED** scenario bar |
| Bottom | Command bar (input, demo mic, EXECUTE, ABORT) and the **SYSTEMS ONLINE / COMBAT MODE ACTIVATED** lines from the reference design |
| Modal | Amber **DECISION REQUIRED** confirmation dialog whenever a consequential action needs the user |

## 3. Operating states

Real UI states driven by a finite state machine (`js/state.js`) — not timed
animations faking activity:

| State | Visual treatment |
|-------|------------------|
| `READY` | Calm slow ring rotation, soft red glow, "awaiting command" |
| `LISTENING` | Brighter core, expanding pulse rings, command bar highlighted |
| `ANALYZING` | Radar sweep ring spins, steady red |
| `EXECUTING` | Stronger red pulse, rings speed up, progress arc + task panel live |
| `AWAITING_INPUT` | Core settles, amber attention ring, amber accent everywhere, decision dialog opens |
| `COMPLETED` | Green-tinted settled glow, summary block, RETURN TO READY |
| `ERROR` | Harder red flash (restrained), error block with code, message, RETRY/RESET |

## 4. Controls

### Mouse
- **EXECUTE** — submit the typed command.
- **Mic (DEMO tag)** — *simulated* voice input. No microphone is opened and no
  speech recognition exists in this build; it types a demo command and runs it.
- **ABORT** — stop the active task (also `Esc`).
- **DEMO bar** — STANDARD / APPROVAL / FAILURE scenarios + RESET. These run
  local demonstration tasks only.
- **Task panel** — chevron collapses it; FULL ACTIVITY expands the log.
- **Decision dialog** — APPROVE / REJECT.

### Keyboard
| Key | Action |
|-----|--------|
| `Enter` | Submit command (input focused) |
| `M` | Demo voice input |
| `L` | Focus command input |
| `T` | Toggle task panel |
| `D` | Toggle demo bar |
| `R` | Reset to READY (idle only) |
| `Esc` | Reject decision → close overlay → abort task |
| `Ctrl+Enter` | Approve decision (deliberately a two-key action) |
| `?` / `H` | Help overlay |

Unavailable actions always explain themselves via a toast (e.g. pressing
EXECUTE while a task is running).

## 5. Demonstration scenarios

| Scenario | Demonstrates |
|----------|--------------|
| **STANDARD** | Full lifecycle: LISTENING → ANALYZING → EXECUTING (4 stages) → COMPLETED |
| **APPROVAL** | Consequential action: the task pauses after stage 2 and requires explicit file-overwrite approval; REJECTing cancels cleanly with no changes made |
| **FAILURE** | Stage 2 fails (SERVO_TIMEOUT): ERROR state, recoverable, RETRY restarts the task |
| **Free text** | Any custom command runs a generic 4-stage demo plan (clearly simulated) |

All task activity is local simulation. The decision dialog, the demo bar label,
the help overlay and every status message state this explicitly.

## 6. Performance design (i3 / 4 GB RAM / no dGPU target)

- HTML + CSS + SVG + vanilla JS only. No WebGL, no frameworks, no animation
  libraries, no web fonts (system font stacks: Segoe UI / Cascadia Mono).
- Only `transform` and `opacity` are animated; no `backdrop-filter`, no
  animated filters, no box-shadow animation.
- One `requestAnimationFrame` loop total (a ≤42-particle canvas, density-scaled
  to viewport, devicePixelRatio capped at 1.5). It **stops entirely** when the
  document is hidden.
- `prefers-reduced-motion` (and a forced test override) disables the particle
  canvas and all rotation/pulse keyframes; state changes remain legible through
  colour, labels and panel content.
- The core scales with `vmin`, so resizing or narrow embedded windows never
  distort it; side panels adapt at 940/760/560 px breakpoints.

## 7. Project layout

```
JARVIS-Combat-Mode-UI/
  index.html          — markup: HUD, core SVG, panels, dialog, overlays
  styles.css          — all styling + state theming + reduced-motion + breakpoints
  app.js              — controller: DOM wiring, demo runner, keyboard, dialog flow
  js/
    state.js          — finite state machine + task model + pub/sub (DOM-free)
    scenarios.js      — demo task data + validation (DOM-free)
    adapter.js        — JARVIS_COMBAT integration adapter (transport agnostic)
    animation.js      — particles, elapsed clock, visibility & motion policies
  assets/favicon.svg  — original reticle favicon
  tests/
    index.html        — browser unit-test harness (logic modules)
    tests.js          — ~50 assertions: FSM, task model, scenarios, adapter
    verify-static.js  — Node packaging/static checks (node tests/verify-static.js)
    MANUAL-QA.md      — 22-point repeatable manual verification checklist
  README.md           — this file
  INTEGRATION.md      — runtime event catalogue + payload schemas + WebView2 recipe
  LICENSES.md         — licensing of this code and bundled assets
```

## 8. Verification

Automated (already run during production build — see §9 of the release notes
in your delivery message):

1. `node tests/verify-static.js` — 60+ static checks (files, asset refs,
   offline integrity, secrets scan, CSS/JS sanity, docs).
2. `tests/index.html` — unit harness for the FSM, task model, scenario data
   and adapter contract.

Manual: follow `tests/MANUAL-QA.md` (22 checks covering every state, button,
keyboard path, resize, reduced motion and console cleanliness).

A debug/test hook `window.__COMBAT_TEST__` is exposed for automated drivers
(state forcing for visual QA, scenario runner access). It is documented and
safe to remove.

## 9. Troubleshooting

| Symptom | Fix |
|---------|-----|
| Blank page when double-clicked | Ensure all files extracted (not opened inside the ZIP viewer) |
| No animations | `prefers-reduced-motion` is on in Windows settings — this is by design |
| Core looks small | Window is height-constrained; the core sizes to `min(56vmin, 540px)` by design |
| "Unavailable while a task is active" | ABORT (or `Esc`) first — the UI refuses overlapping tasks |
| Fonts differ | The UI uses system fonts by design for offline/perf reasons |
