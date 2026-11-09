# J.A.R.V.I.S. Normal Mode UI — Integration Contract

This document is the **complete adapter contract** between the Normal Mode UI
and your existing JARVIS runtime (Python + WebView2). The UI was built so the
integration layer can be adapted **without touching UI modules**: all event
names live in one object — `EVENTS` in `js/bridge.js`. Rename there if your
runtime already uses different names.

Design guarantees:

- The UI **never executes operating-system commands**. Launching apps,
  opening files, screen sharing, backups: the UI only dispatches requests;
  your host decides what is permitted.
- The UI **works standalone**. If no host is present, every panel still
  functions in clearly-labelled demo mode.
- All inbound payloads are validated defensively; malformed host messages
  are logged and ignored, never crash the UI.

---

## 1. Transports

| Transport | Detection | UI → Host | Host → UI |
|---|---|---|---|
| **WebView2 postMessage** | `window.chrome.webview.postMessage` exists | `chrome.webview.postMessage(envelope)` | `CoreWebView2.PostWebMessageAsJson(envelope)` → arrives on `chrome.webview` `message` event |
| **Custom injection** | `window.JarvisHost.send` exists | `JarvisHost.send(envelope)` | host calls `window.JARVIS.NormalModeUI.*` (section 6) or dispatches CustomEvents |
| **CustomEvents (always on)** | — | UI dispatches `window` CustomEvents (type = event name, `detail` = payload) | host dispatches the same named CustomEvents with `detail` = payload |
| **window.postMessage** | — | — | envelope `{ source: "jarvis-host", type, payload }` via `window.postMessage` |

Envelope shape used on postMessage transports:

```json
{ "source": "jarvis-host", "type": "jarvis:mode:change", "payload": { }, "ts": 1730000000000 }
```

The UI sends envelopes with `"source": "jarvis-ui"`. Envelopes with any other
source are ignored. For CustomEvents there is no envelope: `detail` **is**
the payload. The UI tags its own outbound dispatches and ignores them on the
inbound listeners (loop protection), so host and UI may share event names
safely.

---

## 2. Event catalogue

| # | Event | Direction | Purpose |
|---|---|---|---|
| 1 | `jarvis:ui:ready` | UI → host | Handshake on load |
| 2 | `jarvis:message:submit` | UI → host | User sent a message (typed/voice/chip) |
| 3 | `jarvis:message:response` | host → UI | Assistant reply for a submitted message |
| 4 | `jarvis:mode:change` | UI → host / host → UI | Request or confirm an operating mode |
| 5 | `jarvis:runtime:state` | host → UI | Drive the sphere/status state machine |
| 6 | `jarvis:task:update` | UI → host / host → UI | Task mutations and host-side task sync |
| 7 | `jarvis:system:metrics` | host → UI | Real CPU/RAM/Disk telemetry |
| 8 | `jarvis:weather:update` | host → UI | Weather for the nav pill |
| 9 | `jarvis:news:update` | host → UI | Real headlines |
| 10 | `jarvis:app:open` | UI → host | Request app launch |
| 11 | `jarvis:file:open` | UI → host | Request file open |
| 12 | `jarvis:backup:request` | UI → host | Request a backup |
| 13 | `jarvis:screenshare:toggle` | UI → host | Request screen share |
| 14 | `jarvis:voice:transcript` | UI → host / host → UI | Final speech transcript |
| 15 | `jarvis:voice:state` | UI → host | Mic state changes |
| 16 | `jarvis:shortcut:update` | UI → host / host → UI | Website shortcut sync |

---

## 3. Payload schemas (exact)

### 1) `jarvis:ui:ready` (UI → host)
```json
{
  "version": "1.0.0",
  "modes": ["normal", "combat", "deep-research"],
  "capabilities": ["tasks", "shortcuts", "modes", "composer",
                   "calendar", "news", "system", "voice-sr"]
}
```

### 2) `jarvis:message:submit` (UI → host)
```json
{ "id": "id-lz3k2f-ab12cd3", "text": "What is the weather like?",
  "ts": 1730000000000, "source": "text" }
```
`source` ∈ `"text" | "voice" | "voice-host" | "chip"`. The UI shows **Waiting
for host** and disables sending until response #3 with the same `id` arrives
(any `id` response also unlocks — correlation is advisory but recommended).
A 12-second timeout produces an honest "no response from host" notice.

### 3) `jarvis:message:response` (host → UI)
```json
{ "id": "id-lz3k2f-ab12cd3", "text": "It is 24°C and sunny in Mumbai.",
  "ts": 1730000000123, "final": true, "demo": false }
```
- `text` (string, required, ≤2000 chars rendered).
- `final: false` is permitted for partial replies; the UI renders every
  received payload as its own row (simple streaming = send multiple events).
- `demo: true` adds a gold `DEMO` tag (used by the built-in responder).
- Invalid payloads (missing/non-string text) are rejected and, if the UI is
  mid-wait, the send button is unlocked anyway — the UI cannot be dead-locked.

### 4) `jarvis:mode:change` (both directions)
```json
{ "mode": "combat", "previous": "normal", "source": "ui", "via": "card" }
```
- UI → host: `mode` ∈ `normal | combat | deep-research`, `source` `"ui"`,
  `via` ∈ `card | demo | api`.
- host → UI: same schema with `source: "host"`; UI applies it verbatim
  (cards, sphere tint, status bar all sync). Unknown modes are ignored.

### 5) `jarvis:runtime:state` (host → UI)
```json
{ "state": "executing", "detail": "Running diagnostics" }
```
`state` ∈ `ready | listening | processing | executing | waiting | completed |
error`. Drives the sphere, status bar and context text.

### 6) `jarvis:task:update` (both directions)
```json
{ "action": "add", "task": { "id": "id-x", "text": "Charge the suit",
  "done": false, "date": "2026-10-25", "createdAt": 1730000000000 } }
```
- `action` ∈ `add | update | complete | delete`.
- `date` is local `YYYY-MM-DD`. `id` is the canonical key (UI generates
  `id-...` strings; host-provided ids are respected).
- host → UI merges by `id`: add-if-missing, field update, or delete.
- The calendar dot indicator and Upcoming Events panel update automatically.

### 7) `jarvis:system:metrics` (host → UI)
```json
{ "cpu": 34.2, "ram": 61.0, "disk": 71.5, "ts": 1730000000000 }
```
Numbers 0–100 (percent). First valid payload switches the panel badge from
**Demo Data** to **Live** and permanently stops the simulator for the
session. Invalid values are rejected with a console warning.

### 8) `jarvis:weather:update` (host → UI)
```json
{ "tempC": 31.4, "condition": "Mostly Sunny", "location": "Mumbai" }
```
`tempC` required (number). Updates the nav weather pill; title shows the
provider came from the host.

### 9) `jarvis:news:update` (host → UI)
```json
{ "items": [
  { "id": "n1", "headline": "Real headline text", "publisher": "Reuters",
    "time": "12 minutes ago", "tag": "World",
    "url": "https://example.com/article", "summary": "optional body text" }
] }
```
Items without a headline are dropped. Non-`http(s)` URLs are stripped
(still render, but without an external link). Badge flips to **Live** and
the source filter rebuilds from publishers.

### 10) `jarvis:app:open` (UI → host)
```json
{ "app": "chrome", "source": "ui" }
```
Sent by the *Open App* quick action / *Open Chrome* chip after the user
confirms in a dialog. The host decides what is allowed to launch and should
surface its own confirmation for unknown apps.

### 11) `jarvis:file:open` (UI → host)
```json
{ "path": "C:\\Users\\you\\Documents\\report.docx", "source": "ui" }
```
Sent by the *Open File* quick action or Files nav item. The host must
validate/allowlist the path; the UI sends whatever the user typed.

### 12) `jarvis:backup:request` (UI → host)
```json
{ "scope": "ui-data", "source": "ui" }
```

### 13) `jarvis:screenshare:toggle` (UI → host)
```json
{ "requested": true, "source": "ui" }
```
Sent from the nav *Screen Share* button and the status-bar cell. In
standalone mode these are explicit "host required" notices, never fake UI.

### 14) `jarvis:voice:transcript` (both directions)
```json
{ "text": "exit combat mode", "final": true, "confidence": 0.93,
  "source": "browser-sr" }
```
- UI → host: final transcripts from browser speech recognition
  (`source: "browser-sr"`).
- host → UI: transcripts from your own microphone subsystem
  (any `source` except `"browser-sr"` to avoid echo). Non-final/interim
  transcripts are ignored by the UI.

**Activation phrases** recognised (case-insensitive, tolerant of surrounding
words like "please switch to ... now"): `combat mode`, `deep research mode`,
`normal mode`, `exit combat mode`, `exit deep research mode` (also accepts
leave/quit/deactivate/turn off/disable/cancel/stop/end before the mode name,
and `research mode` without "deep"). Matched via `J.Modes.matchModePhrase(text)`
— usable by your host code through `window.JARVIS.NormalModeUI` as well.

### 15) `jarvis:voice:state` (UI → host)
```json
{ "state": "listening" }
```
`state` ∈ `idle | listening | processing | permission-denied | unsupported |
stopped`. Sent on every mic-state change.

### 16) `jarvis:shortcut:update` (both directions)
```json
{ "action": "add", "shortcut": { "id": "id-s", "name": "Docs",
  "url": "https://docs.example.com" } }
```
`action` ∈ `add | update | delete`. Host → UI changes are validated (http/s
only, duplicates rejected) then merged and persisted.

---

## 4. Lifecycle

```
UI loads ──> jarvis:ui:ready ────────────────> host initialises panels:
                                               push runtime:state, system:metrics,
                                               weather, news, existing tasks
user acts ──> jarvis:message:submit / mode:change / task:update / ...
host acts ──> jarvis:message:response / mode:change / runtime:state / ...
```

## 5. Python / WebView2 host example

```python
import json
# WebView2 (pythonnet) sketch — adapt to your existing host.
def on_web_message_received(sender, args):
    env = json.loads(args.WebMessageAsJson)
    if env.get("source") != "jarvis-ui":
        return
    t, p = env.get("type"), env.get("payload", {})
    if t == "jarvis:message:submit":
        reply = jarvis_engine.answer(p["text"])          # your existing runtime
        send("jarvis:message:response",
             {"id": p["id"], "text": reply, "ts": now_ms(), "final": True})
    elif t == "jarvis:mode:change":
        jarvis_engine.set_mode(p["mode"])                # your existing runtime
        send("jarvis:runtime:state", {"state": "ready"})
    elif t == "jarvis:app:open":
        if allowlisted(p.get("app")): launch(p["app"])   # your policy
    elif t == "jarvis:system:metrics" is not needed      # host -> UI only

def send(event_type, payload):
    core_webview.PostWebMessageAsJson(
        json.dumps({"source": "jarvis-host", "type": event_type,
                    "payload": payload, "ts": now_ms()}))

# Push telemetry every 3 s from your collectors:
send("jarvis:system:metrics", {"cpu": psutil.cpu_percent(),
                               "ram": psutil.virtual_memory().percent,
                               "disk": psutil.disk_usage("C:\\").percent})
```

pywebview (EdgeChromium) alternative without postMessage plumbing — evaluate
CustomEvents directly:

```python
import json
def push(window, event_type, payload):
    window.evaluate_js(
        "window.dispatchEvent(new CustomEvent(%s, {detail: %s}))"
        % (json.dumps(event_type), json.dumps(payload))
    )

push(window, "jarvis:system:metrics", {"cpu": 34, "ram": 61, "disk": 70})
```

For UI → host with pywebview, expose a `js_api` object and (if you prefer the
envelope path) call it from a tiny bootstrap script, or simply listen for the
CustomEvents the UI dispatches by injecting a forwarder:

```javascript
// host_forwarder.js — run once after load
["jarvis:message:submit","jarvis:mode:change","jarvis:task:update",
 "jarvis:app:open","jarvis:file:open","jarvis:shortcut:update",
 "jarvis:voice:transcript","jarvis:voice:state","jarvis:ui:ready",
 "jarvis:backup:request","jarvis:screenshare:toggle"].forEach(function (t) {
  window.addEventListener(t, function (e) {
    window.pywebview.api.on_ui_event(t, JSON.stringify(e.detail || {}));
  });
});
```

## 6. Direct JS API (no events needed)

`window.JARVIS.NormalModeUI` exposes:

| Method | Effect |
|---|---|
| `setState(state, detail?)` | Drive the sphere/status state machine |
| `setMode(mode)` | Change operating mode (same as a card click) |
| `respond(id, text, meta?)` | Deliver an assistant response |
| `pushRuntimeState(p)` / `pushMetrics(p)` / `pushWeather(p)` / `pushNews(p)` / `pushTask(p)` / `pushVoiceTranscript(p)` | Same payloads as the matching events |
| `state` / `mode` getters | Read current UI state |

## 7. Renaming events for an existing runtime

Edit **only** the `EVENTS` map in `js/bridge.js`:

```js
var EVENTS = {
  MESSAGE_SUBMIT:  'my-jarvis:user-says',   // example rename
  MESSAGE_RESPONSE:'my-jarvis:jarvis-replies',
  ...
};
```

Every module references `J.Bridge.EVENTS.*`, so the rename propagates
everywhere. Update `INTEGRATION.md` afterwards to keep docs truthful.

## 8. Security notes

- The frontend performs no `eval`, no remote scripts, no inline event-handler
  HTML. User text is rendered with `textContent` only.
- Inbound host payloads are type-checked; unknown shapes are dropped.
- Suggested CSP for production (WebView2 or server):
  `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'
  https://www.google.com; connect-src 'none'` plus whatever your host needs.
  (`img-src` covers favicon thumbnails; remove it for a fully offline build.)
- The UI treats the host as untrusted input the same way it treats users.
