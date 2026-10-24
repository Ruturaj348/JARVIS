# J.A.R.V.I.S. — Code & State Analysis, and the Final Look

**Purpose of this document.** It is a briefing for a prompting AI (or a new
developer) that has to work on this project without reading 5 000 lines of
Python first. It answers two questions:

1. **Where is JARVIS right now?** — what is really implemented, in which
   process, with which contracts, and what is honestly *not* there.
2. **What will the finished JARVIS look like?** — described against the
   supplied reference images, with the exact tokens, geometry and
   composition that the code implements today.

Everything here is derived from the code and the supplied assets in this
repository. Nothing is aspirational unless it is marked as a plan.

---

## 0. Reading guide

| Section | What you get |
|---|---|
| 1 | The stage map: what stage the project is at, what is real |
| 2 | The running architecture: processes, ports, files, data flow |
| 3 | The feature surface: what the UI can actually do today |
| 4 | The honest limits: what the supplied ZIP never contained |
| 5 | **The final look**, mapped image by image to the code |
| 6 | The backlog, in dependency order |
| 7 | File inventory and evidence index |

---

## 1. Where JARVIS is right now

### 1.1 The stage map (from `docs/02-architecture/STAGE_0_ARCHITECTURE.md`)

The project was deliberately staged. The layering rule is one-way:
`Frontend → Interaction → Thinking → Features → Automation`.

```
                       J.A.R.V.I.S.
                            │
                       CORE / FOUNDATION
                            │
        ┌───────────┬───────┴───────┐
    FRONTEND   INTERACTION      THINKING
                                   │
                               FEATURES
                                   │
                               AUTOMATION
```

| Stage | Scope | Status |
|---|---|---|
| **0 — Core / Foundation** | lifecycle, config, events, state, contracts, health, logging, security, registry | **COMPLETE** |
| **1 — Frontend** | the supplied full-screen "Neural Command Centre" UI integrated against the Core runtime | **INTEGRATED PROTOTYPE** |
| 2 — Interaction | speech-to-text / TTS | **NOT STARTED** |
| 3 — Thinking | autonomous reasoning engine | **NOT STARTED** |
| 4 — Automation | Windows / browser desktop control | **NOT STARTED** |
| 5 — Features & Skills | the real feature library | **NOT STARTED** |
| 6 — End-to-End | full pipeline | **NOT STARTED** |
| 7 — Expansion | | **NOT STARTED** |

**The single most important fact about this project:** the supplied
J.A.R.V.I.S. ZIP contained the Stage 0 core and the Stage 1 UI, but it did
**not** contain a thinking engine, a speech stack, or an automation
engine. Everything the UI shows that *looks* like intelligence is driven by
the Core runtime, the event bus, and local JSON persistence. This is
stated the same way in `JARVIS_STATUS.md`, `README_INTEGRATED.md` and
`docs/10-project-history/HISTORY.md`, and it is the rule to keep obeying:
**never fabricate a capability that has no engine behind it.**

What arrived *after* the original ZIP, and is now part of the product, is
the **Windows-native layer**: the global hotkey, the frameless always-on-top
sidebar overlay, the DPI-aware window arrangement, and the desktop shortcut.
That layer is fully implemented and is what the last three development
cycles have been about.

### 1.2 What "working" means here

The distinction that matters for a prompting AI:

* **Simulated / visual** — the microphone button really asks the browser for
  permission and really visualises the live input level. It does **not**
  transcribe. `docs/03-ui-references/SUPPLIED_UI_INTEGRATION.md` is explicit:
  "browser capabilities are not equivalent to speech recognition, autonomous
  reasoning, or desktop automation."
* **Real** — the sidebar's open/close, the window arrangement, the hotkey,
  the task/calendar persistence, the news feed, the system telemetry, the
  app launcher, the settings, the clock/weather, the screen-share state.

---

## 2. The running architecture

### 2.1 Process topology

```
Windows logon
   └─ Run key: "JARVIS_Activation"  →  pythonw activation.py --port 8765
                                            │
                                            │  (single instance, Global mutex)
                                            │
             ┌──────────────────────────────┴───────────────────────────┐
             │  ACTIVATION COMPONENT  (src/jarvis_frontend/activation.py)│
             │  • owns the Win32 message pump on the main thread          │
             │  • RegisterHotKey(Ctrl+Space) on that thread               │
             │  • daemon thread: loopback command API (token-authenticated)│
             │  • daemon thread: runtime health monitor                    │
             │  • warm-up thread: starts the runtime + the overlay host    │
             └───────┬───────────────────────────────────┬────────────────┘
                     │ spawns                          │ spawns
                     ▼                                 ▼
        ┌────────────────────────┐        ┌────────────────────────────┐
        │ RUNTIME / BACKEND      │        │ OVERLAY HOST                │
        │ pythonw run_jarvis.py  │        │ pythonw sidebar_overlay.py  │
        │        --serve-only    │        │        --host --port N      │
        │                        │        │                            │
        │ HTTP on 127.0.0.1:8765 │        │ HTTP command API on 8765?  │
        │  /api/state            │        │  no: a free loopback port  │
        │  /api/health           │        │  /ping /show /hide /place  │
        │  /api/runtime          │        │  /state /geometry /pagestate│
        │  /api/action           │        │  /quit /diag                │
        │  /api/activation/*     │        │                            │
        │  static UI files       │        │ WebView2 window (frameless,│
        │                        │        │ transparent, always-on-top, │
        │ JarvisRuntime          │        │ WS_EX_NOACTIVATE)           │
        │  ├ EventBus            │        │                            │
        │  ├ NewsService         │        │ loads:                     │
        │  ├ AppLauncher         │        │  /sidebar-host.html        │
        │  ├ SystemTelemetry      │        │  styles/sidebar.css        │
        │  └ Settings/Tasks      │        │  scripts/*.js              │
        │    (data/*.json)       │        │                            │
        └───────────┬────────────┘        └────────────┬───────────────┘
                    │  serves                             │  is the native
                    ▼                                     ▼
        ┌────────────────────────┐        ┌────────────────────────────┐
        │ DASHBOARD (Chromium)    │        │ SIDEBAR OVERLAY (WebView2)  │
        │ --app=http://127.0.0.1 │        │ docked to the right edge   │
        │   :8765/index.html      │        │ of the focused monitor     │
        │ full-screen, taskbar    │        │                            │
        │ still reachable         │        │                            │
        └────────────────────────┘        └────────────────────────────┘
```

### 2.2 The four processes, and why there are four

| Process | File | Port | Why it is separate |
|---|---|---|---|
| **Activation component** | `src/jarvis_frontend/activation.py` (2 376 lines) | own command API on a free port | It must own a **Win32 message pump on its main thread** to receive `WM_HOTKEY`. Everything else (command API, health monitor, warm-up) runs on daemon threads so the pump is never blocked. It is registered at logon and must be resident before the user does anything. |
| **Runtime / backend** | `src/jarvis_frontend/server.py` + `runtime.py` | **8765** | Serves the dashboard and the `/api/*` contract. It is a *service*, not a UI: it is launched with `--serve-only`, which never opens a browser. |
| **Overlay host** | `src/jarvis_frontend/sidebar_overlay.py` (1 960 lines) | free port, advertised in `data/overlay_port.json` | A **separate process** so that the native WebView2 window lives in its own process: it can be a transparent, frameless, always-on-top window without the runtime having to be a GUI app. It owns the authoritative sidebar lifecycle state. |
| **Dashboard** | Chromium `--app=` window onto `http://127.0.0.1:8765/index.html` | — | The supplied UI is a single-file browser app; it is opened in app mode (no browser chrome) and positioned by Win32 so the Windows taskbar stays visible. |

### 2.3 The sidebar lifecycle (the one authoritative state machine)

`src/jarvis_frontend/sidebar_overlay.py` owns it. Everything else asks the
overlay; nobody keeps a second opinion.

```
        HIDDEN ──show──▶ SHOWING ──▶ VISIBLE
           ▲                              │
           └──────── HIDING ◀──hide──────┘
```

* `GET /state` returns the state **and** the real native-window state
  (`native_visible`, read with `IsWindowVisible`), so a disagreement between
  the state machine and the screen is observable rather than silent.
* Repeated `show`/`hide` are idempotent; a request arriving while a
  transition is in flight is answered with the resulting state and never
  produces an inconsistent result.
* The native window is shown and hidden with Win32 `ShowWindow`, never
  through pywebview (whose `show()`/`hide()` marshal onto the GUI thread
  and measured 530 ms while the page was loading).
* The overlay window carries `WS_EX_NOACTIVATE`, so it can never steal the
  focus from the user's application, and `AutoScaleMode.None`, so WinForms
  cannot re-scale the physical-pixel placement.

### 2.4 The activation path (measured, not estimated)

`Ctrl+Space` → `WM_HOTKEY` on the activation component's main thread →
the activation worker → the overlay's `/show`.

The path is instrumented with monotonic timestamps, a request id, the
process/thread id and the host's native-window state. A typical warm
activation, from the component's own log:

```
hotkey_received=0  runtime_check=0  arrange=30  ipc_show=15
native_visible=0   total_ms=63..141
```

Measured over 30 warm cycles: **median 141 ms, p95 181 ms, max 203 ms**
(target was median ≤ 250 ms, p95 ≤ 350 ms).

### 2.5 The file map

**The real application** — `src/jarvis_frontend/`:

| File | Lines | Role |
|---|---|---|
| `activation.py` | 2 376 | Global hotkey, runtime/host warm-up, window arrangement orchestration, token-authenticated command API, stage timing |
| `sidebar_overlay.py` | 1 960 | The native WebView2 overlay: lifecycle state machine, DPI-aware placement, command API, supervisor |
| `window_manager.py` | 931 | DPI-aware capture / arrange / restore of the foreground application window |
| `runtime.py` | 584 | The frontend-facing runtime: event bus, actions, state, persistence |
| `apps.py` | 397 | App catalogue, launching, URL opening |
| `server.py` | 268 | The HTTP bridge: `/api/state`, `/api/health`, `/api/runtime`, `/api/action`, `/api/activation/*`, static files |
| `launcher.py` | 234 | Chromium app-mode window, positioned by Win32, taskbar preserved |
| `news.py` | 199 | RSS aggregation, degrades to "unavailable" |
| `dpi.py` | 103 | `enable_dpi_awareness()` / `dpi_awareness_mode()` |

**The UI** — `src/jarvis_frontend/ui/`:

| File | Role |
|---|---|
| `index.html` | The **supplied** full-screen Neural Command Centre UI, integrated (118 KB, 2 036 lines) with a thin runtime bridge around its `window.JARVIS / window.JARVIS_UI` contract |
| `sidebar-host.html` | The page the native overlay loads |
| `styles/sidebar.css` | The sidebar's design tokens and layout (15 KB) |
| `scripts/sidebar.js` | The sidebar component: DOM, arc-reactor logo, chat/tasks/memory/tools views |
| `scripts/sidebar-bridge.js` | Page ⇄ runtime bridge for the sidebar (15 KB) |
| `scripts/host-runtime-bridge.js` | The overlay page's own runtime client (the × button's bridge) |
| `scripts/integration-api.js` | The `window.JARVIS_SIDEBAR` public contract |
| `scripts/state.js` | Small observable state helper |

**Tests** — `tests/`: 26 files, 270 tests, all passing.

**Tools** — `tools/`: 15 `verify_*.py` acceptance scripts plus 13
measurement/diagnostic probes. These are the evidence base; they are
not tests of the product's internals but of the **real Windows behaviour**.

**⚠ Debris to be aware of.** The project root contains ~70 one-shot
`fix_*.py` / `test_*.py` / `restore_*.py` scripts left behind by earlier
byte-level repair sessions. **They are not part of the application and must
never be run** — several of them are what corrupted `sidebar_overlay.py` in
the first place (`ctypes.LPARAM` did not exist on Python 3.12, so every
overlay host process died on start). The correct source of truth is
`src/jarvis_frontend/` plus `tests/` and `tools/`.

### 2.6 Persistence and the data directory

| File | Written by | Contents |
|---|---|---|
| `data/settings.json` | runtime | user preferences, `sidebarDefault`, etc. |
| `data/tasks.json` | runtime | calendar/task CRUD (survives restarts) |
| `data/activation_token.json` | runtime | the shared secret that authenticates the activation command API. **It never reaches JavaScript.** |
| `data/activation_api.json` | activation component | the port of the activation command API |
| `data/overlay_port.json` | overlay manager | the port of the overlay host's command API |
| `data/webview2_profile/` | overlay host | a dedicated WebView2 profile, so a leftover browser process from a crashed host can never block the next one |

---

## 3. The feature surface (what the UI can actually drive today)

`runtime.action(...)` in `src/jarvis_frontend/runtime.py` is the whole
action vocabulary. The dashboard calls these through `window.JARVIS`, and
the sidebar calls them through its own bridge.

| Action | Effect |
|---|---|
| `mic` | toggles the microphone; the browser really asks for permission and really drives the level visualisers |
| `screen_share` | toggles display capture; real `getDisplayMedia` permission and end events |
| `split_screen` | toggles the split-screen layout flag |
| `nav` | switches the top navigation (Home / Apps / Files / Tools / Settings) |
| `show_sidebar` / `hide_sidebar` / `sidebar` | the native overlay's open / close / toggle |
| `settings` | opens the settings modal |
| `assistant_standby` | toggles standby |
| `send_message` | posts a message into the chat log |
| `cancel_turn` | cancels the in-flight turn |
| `launch_app` | launches a catalogue app |
| `open_url` | opens a URL or a service (YouTube, YouTube search, web search) |
| `notification` | raises a toast / a Windows notification |
| `bookmark_add` / `bookmark_remove` | manages the news-panel bookmarks |

The sidebar additionally offers four tab views — **Chat**, **Tasks**,
**Memory**, **Tools** — and a Quick Actions grid (Open App, Search,
YouTube, Create Note, System Info, Calculator, Settings, and a "more"
tile that mirrors the dashboard's quick-access grid).

---

## 4. The honest limits

These are documented in the project and must stay documented:

1. **No speech recognition / TTS.** The microphone is real input, but
   nothing transcribes it.
2. **No reasoning engine.** Chat replies come from the runtime's scripted
   responses, not from a model.
3. **No desktop automation.** The "control your PC" affordances in the
   reference images are not implemented.
4. **No virtual / personal AI cursor.**
5. **The browser dashboard and the native sidebar are two different
   surfaces** with two different themes (cyan vs amber) — see §5.6.

---

## 5. The final look, mapped to the supplied images

### 5.1 The three supplied references

| Image | Path | What it is |
|---|---|---|
| Full-screen dashboard | `assets/spec-embedded/Jarvis full screen UI.jpeg` (also `assets/ui-images/`, and `docs/03-ui-references/_preview_full.png`) | The "Neural Command Centre" — the full-screen command deck |
| Right-edge sidebar | `assets/ui-images/JARVIS Sidebar_ Instant AI Assistance.png` (also `assets/spec-embedded/sidebar_dup.png`, and `docs/03-ui-references/_preview_sidebar.png`) | The instant-assistance panel that `Ctrl+Space` summons, plus the three-step usage story |
| Desktop icon | `assets/spec-embedded/Desktop icon.jpg` (shipped as `assets/icons/Jarvis.ico`) | The circular HUD ring with the `J.A.R.V.I.S.` wordmark |

### 5.2 The full-screen Neural Command Centre → `ui/index.html`

This image is **not a mock-up to be built** — it is the *supplied* UI
source. `docs/03-ui-references/supplied_jarvis_fullscreen_ui_source.txt`
(95 KB) is the single-file build that was integrated verbatim into
`src/jarvis_frontend/ui/index.html`, with a thin runtime bridge added
around its public contract. The banner comments survive in the integrated
file (`components/Header`, `Left column`, `Centre: Neural Core + Quick
Access`, `Right column`, `components/FooterBar`,
`components/SidebarDrawer + Toasts`).

What you see in the image, and where it lives in the code:

| In the image | In the code |
|---|---|
| Circular HUD logo + `J.A.R.V.I.S.` + `NEURAL COMMAND CENTRE` | `<div class="logo"><span class="ring"></span><span class="ring r2"></span><span class="core"></span></div>` + `.brand-t` in the header |
| Top nav: Home / Apps / Files / Tools / Settings | `<nav id="nav">`, driven by the `nav` action |
| Microphone cluster with a live level waveform | `<canvas id="viz-in">`, `<b id="mic-level">`, `<em id="mic-state">` |
| Screen Share / Sidebar toggles, clock, date, weather | `#btn-screenshare`, `#btn-sidebar`, `#clock-time`, `#clock-date`, `#weather-temp`, `#weather-desc` |
| **CALENDAR & TASKS** panel (September 2025 grid, Today/Tomorrow/Yesterday, today's task list) | `#p-cal`, `#cal-grid`, `#task-tabs`, `#task-list`, `#task-add` — persisted in `data/tasks.json` |
| **QUICK ACTIONS** 2×4 grid | `#p-qa`, `#qa-grid` |
| **LATEST NEWS** list with thumbnails, category filter | `#p-news`, `#news-dd`, `#news-list` — from `news.py` |
| The big central **Neural Core** orb with rotating rings and a starfield | `#core-area`, `#core-wrap`, `#core-glow`, `#core-rings`, `#ringA`, `#ringT` — reacts to the Core lifecycle state and the audio levels |
| **QUICK ACCESS** — TECH / SCIENCE / PUBLIC / POLITICAL tiles | centre column, four category tiles with their own accent colours |
| **SYSTEM PERFORMANCE** — CPU / RAM / GPU / Disk rings + a sparkline | `psutil` telemetry from `runtime.py` |
| **News & Insights** + a category side-menu (News, Share Markets, YouTube, Your YouTube, Weather, Sports, Technology, More…) | the news panel's filter rail |
| **Upcoming Events** timeline | the same task store as the calendar, rendered as a timeline |
| **Footer bar**: SYSTEM STATUS, CURRENT CONTEXT, the big centre microphone with a waveform, Voice Ready, SCREEN SHARING, SPLIT SCREEN, battery % | the `components/FooterBar` section, driven by the same public API |

**Design tokens** (from the supplied `<style>` block, `:root`):

```css
--bg0:#020617;  --bg1:#04101f;
--panel-hi:rgba(10,30,58,.78);  --panel-lo:rgba(4,14,30,.84);
--line:rgba(56,189,248,.18);     --line-strong:rgba(56,189,248,.45);
--cyan:#22d3ee;  --blue:#38bdf8;  --ice:#7dd3fc;
--text:#d9ecff;  --dim:#7ea3c2;   --dim2:#4d6e8f;
--green:#34d399; --purple:#a78bfa; --orange:#fb923c; --red:#f87171;
font-family:'Rajdhani',sans-serif;   /* headings: 'Orbitron' */
```

The theme is **cyan/blue on near-black**, with a single accent per
functional group (green, purple, orange) — exactly what the reference
image shows.

### 5.3 The right-edge sidebar → `ui/sidebar-host.html` + `styles/sidebar.css` + `scripts/sidebar.js`

This is the surface the reference image is really about, and it is the
one the user actually touches. It is **not** a web page in a browser: it
is a **native, frameless, always-on-top, transparent WebView2 window**
docked to the right edge of the monitor the user is working on, which
pushes the foreground application window left by exactly its own width.

In the reference image, step ② shows the sidebar appearing on the right
edge of a desktop while the application keeps working; step ③ shows the
conversation. The implementation is that, plus the window management.

**Two corrections to the reference mock-up**, both deliberate:

* the mock-up's tab strip reads `Chat | Chat | Tasks | Memory | Tools` — a
  duplicated *Chat*, clearly a typo. The implementation has **four** tabs:
  `Chat`, `Tasks`, `Memory`, `Tools`;
* the mock-up shows the panel as a rounded card floating over the desktop.
  In the native overlay the panel is **docked flush** to the window's right
  edge, because the overlay window is only 380 px wide and sits exactly in
  the strip the application was shrunk by — a floating card inside it would
  leave an unpainted band. The floating, rounded card is what the same
  component looks like inside the dashboard's own drawer.

The implementation also adds three small elements the mock-up does not
show: a **status dot + label** (`● Online` / `● Offline`) next to the
title, a **DEMO chip** (hidden in production), and the **pin** control,
which is a real feature — the sidebar can be pinned open.

The panel the code builds, top to bottom:

```
┌──────────────────────────────────────────────┐
│ ◉  J.A.R.V.I.S.   [DEMO]      ● Offline   ⌖ − ✕│  header
├──────────────────────────────────────────────┤
│   Chat │ Tasks │ Memory │ Tools                │  tab bar
├──────────────────────────────────────────────┤
│                                              │
│   ●  Hello RuPaul! 👋                        │  conversation log
│      I'm JARVIS. How can I help you today?     │  (assistant bubbles
│                                              │   + user bubbles)
│   ┌────────────────────────────────────┐     │
│   │ Type a message…                    │  ➤ │  composer
│   └────────────────────────────────────┘     │  (mic · textarea · send)
└──────────────────────────────────────────────┘
```

Mapping to the reference image:

| Reference image | Code |
|---|---|
| The amber circular HUD logo at the top-left of the panel | `logoSVG()` in `sidebar.js` — an inline SVG "arc-reactor" logo, generated per instance so its gradient ids stay unique |
| `J.A.R.V.I.S.` wordmark | `<h2 class="jvs__title">` (title is a parameter: `'J.A.R.V.I.S.'`) |
| The four icon buttons on the right (pin, minimise, close) | `data-action="pin"`, `data-action="minimize"`, `data-action="close"` — the last one is the **×** |
| The amber `Chat` tab and the `Chat / Tasks / Memory / Tools` tab strip | `<nav class="jvs__tabs" role="tablist">` with `aria-selected` |
| The blue user bubble / dark assistant bubble exchange | `jvs__log` rows, user bubbles `--jvs-user-bubble-1/2` (blue), assistant `--jvs-assistant-bg` (dark) |
| The "Type a message…" composer with a send arrow | `jvs__composer` → `jvs__mic` + `jvs__input` + `jvs__send` |
| The amber accent throughout | `--jvs-accent:#f6a821`, `--jvs-accent-strong:#ffc95c`, `--jvs-accent-glow:rgba(246,168,33,.45)` |
| The rounded, slightly-inset card look | `--jvs-radius:14px`, `--jvs-inset:12px`, `--jvs-shadow:0 24px 60px rgba(0,0,0,.55)` |
| *(addition)* online/offline indication | `jvs__statusdot` + `jvs__statuslabel`, driven by the bridge's `isOnline()` |

**Sidebar tokens** (`styles/sidebar.css` `:root`):

```css
--jvs-width: 370px;          /* the panel is 370 px inside a 380 px window */
--jvs-inset: 12px;          /* the panel's own margin inside the window  */
--jvs-bg: #0a1120;          --jvs-bg-soft: #0e1628;
--jvs-border: rgba(120,160,220,.22);
--jvs-radius: 14px;
--jvs-text: #e8eefc;        --jvs-text-dim: #a9b8d4;  --jvs-text-faint: #7c8aa5;
--jvs-accent: #f6a821;      --jvs-accent-strong: #ffc95c;
--jvs-user-bubble-1: #2f6bef;  --jvs-user-bubble-2: #2250c8;
--jvs-assistant-bg: #172136;   --jvs-system-bg: #1b2334;
--jvs-danger: #ef4444;         --jvs-success: #22c55e;
--jvs-font: 'Segoe UI', system-ui, -apple-system, 'Roboto', Arial, sans-serif;
```

In the native overlay the panel is in **`dock: 'edge'`** mode (flush against
the window's right edge, full height), because the window itself is only
380 px wide and sits exactly in the strip the application was shrunk by.
The float/rounded mode is used when the same component is embedded in the
dashboard's own drawer.

### 5.4 The Desktop icon → `assets/icons/Jarvis.ico`

A circular HUD ring — a segmented outer bezel with tick marks, a cyan inner
arc, a dark core — with the `J.A.R.V.I.S.` wordmark set across the middle.
`scripts/generate_icon.py` produces the multi-resolution `.ico`
(16/32/48/64/128/256) and `scripts/create_jarvis_shortcut.py` installs the
Desktop shortcut.

### 5.5 How the three compose at runtime

```
        ┌───────────────────────────────────────────────────────────────┐
        │                                                               │
        │   user's application        ║  JARVIS SIDEBAR (native)        │
        │   (shrunk by exactly        ║  ┌───────────────────────────┐  │
        │    the sidebar's width,     ║  │ ◉ J.A.R.V.I.S.        − ✕ │  │
        │    on the same monitor)     ║  │ Chat│Tasks│Memory│Tools  │  │
        │                             ║  │                           │  │
        │                             ║  │  conversation / composer │  │
        │                             ║  └───────────────────────────┘  │
        │                             ║  380 px, flush, no taskbar    │
        │                             ║  overlay, never takes focus   │
        │                             ║                               │
        │   ── taskbar stays visible, exactly as the reference shows ──  │
        └───────────────────────────────────────────────────────────────┘

        Press Ctrl+Space  →  the sidebar appears (141 ms median)
        Click ×            →  the sidebar disappears AND the application
                              returns to its exact original rectangle and
                              its original maximized state
        Press Ctrl+Space  →  the same sidebar returns (no new process)
```

The full-screen dashboard is a *separate* window that the user can also
open (it is not required for the sidebar to work). The reference image's
sidebar story is precisely the flow above.

### 5.6 Deliberate deviations from the reference images

These are conscious, documented decisions, not gaps:

| Reference | Implementation | Why |
|---|---|---|
| Sidebar uses a condensed techy webfont (Orbitron/Rajdhani) | `--jvs-font: 'Segoe UI', system-ui, …` | The sidebar page no longer loads `fonts.googleapis.com`. Those requests were **render-blocking**: on a machine with a slow or broken connection the panel's first paint was delayed indefinitely. The dashboard still uses the supplied fonts. |
| Reference sidebar is an amber card floating over the desktop | Amber card **docked flush** to the window edge | The native overlay is a 380 px transparent window; a floating card inside it would leave an unpainted band. The dock mode makes the panel fill the window exactly. |
| The reference shows the sidebar over a *photo* of a desktop | A real transparent WebView2 window over the real desktop | The overlay is genuinely transparent (`transparent=True`), so the user's wallpaper and windows show through around the panel. |
| Sidebar and dashboard are both cyan in some mock-ups | Sidebar amber, dashboard cyan | The supplied sidebar reference is amber; the supplied dashboard reference is cyan. Each surface follows its own reference. |

---

## 6. The backlog, in dependency order

Everything below is **Stage 2+** and depends on the Stage 1 surface being
stable. Each item states what would have to be true for it to be honest.

1. **Interaction (Stage 2)** — a real STT/TTS engine behind the existing
   `mic` action and the sidebar's microphone button. The UI is already
   wired for live input levels; only the recognition is missing.
2. **Thinking (Stage 3)** — a reasoning engine behind
   `runtime.action('send_message')` and the sidebar's `send` button, so
   replies stop being scripted.
3. **Automation (Stage 4)** — the desktop-control engine behind
   `launch_app` / `open_url`, and the "control your PC" affordances the
   reference images advertise.
4. **Features (Stage 5)** — the real feature library, the `Memory` tab
   contents, the `Tools` tab contents, and the sidebar's Chat/Tasks/Memory/
   Tools panels becoming backed by real data rather than by the local
   JSON stores.
5. **End-to-end (Stage 6)** — the whole pipeline: hotkey → sidebar → voice
   → thinking → action → UI feedback, with the token never leaving the
   server side.
6. **Expansion (Stage 7)** — multi-machine / multi-profile.

Two smaller items are already visible in the code and worth folding in
early:

* the sidebar's **Memory** and **Tools** views are currently shells;
* the `DEMO` chip in the sidebar header exists for the demo mode and
  should disappear when the real engine lands.

---

## 7. Appendix

### 7.1 Evidence index

| Claim | Where to verify it |
|---|---|
| Warm activation 141 ms median / 181 ms p95 over 30 cycles | `python tools/measure_activation_latency.py --cycles 30` |
| Cold activation and the recovery cycles | `python tools/measure_recovery_latency.py 5` |
| The whole × chain, repeated cycles, double close | `python tools/verify_close_button.py` |
| Window arrangement, restore, maximised state | `python tools/verify_window_arrangement.py`, `tools/verify_close_and_restore.py` |
| Real OS hotkey, both directions | `python tools/verify_global_hotkey.py` |
| Cold start, no browser window, no duplicate instances | `python tools/verify_cold_start.py`, `tools/verify_passive_startup.py` |
| No white band, taskbar visible, stop command | `python tools/verify_no_white_line.py`, `tools/verify_taskbar_visibility.py`, `tools/verify_stop_command.py` |
| The news module's network state | `python tools/diagnose_news_network.py` |
| The full regression suite | `python -m pytest tests -q` → **270 passed** |
| What is and is not implemented | `JARVIS_STATUS.md`, `docs/03-ui-references/SUPPLIED_UI_INTEGRATION.md` |

### 7.2 The contract the prompting AI must not break

* `window.JARVIS` / `window.JARVIS_UI` — the dashboard's public API. 48
  call sites use it. Extend it; do not fork it.
* `window.JARVIS_SIDEBAR` — the sidebar's public contract
  (`integration-api.js`). The overlay page and the dashboard's drawer
  share it.
* `/api/state`, `/api/health`, `/api/runtime`, `/api/action`,
  `/api/activation/*` — the runtime's HTTP contract.
* The **activation token never reaches JavaScript.** The overlay page
  talks to the *runtime*; the runtime forwards to the activation component
  server-side. There is a regression test that asserts no page source
  contains the token or its header.
* The overlay host owns the sidebar state. No other component keeps a
  second opinion about whether the sidebar is open.

### 7.3 Documents in this repository

| File | What it is |
|---|---|
| `JARVIS_BUILD_STATE.md` | The evidence-based build state: every root cause, its measurement, the fix, and the current limits. Updated 2026-10-20. |
| `JARVIS_STATUS.md` | The stage map and the honest limitations (2026-10-08). |
| `docs/02-architecture/STAGE_0_ARCHITECTURE.md` | The core/foundation architecture and the module boundary rules. |
| `docs/03-ui-references/SUPPLIED_UI_INTEGRATION.md` | How the supplied UI was integrated and what its browser capabilities do and do not mean. |
| `docs/03-ui-references/supplied_jarvis_fullscreen_ui_source.txt` | The supplied single-file UI source (95 KB) as delivered. |
| `docs/10-project-history/HISTORY.md` | The project history. |
| `docs/MANUAL_TEST_PROCEDURE.md` | The manual acceptance procedure. |

---

*Generated from the code and the supplied assets in this repository, 2026-10-21.*
