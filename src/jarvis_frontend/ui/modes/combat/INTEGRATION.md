# INTEGRATION GUIDE — J.A.R.V.I.S. Combat Mode UI

How to connect the real JARVIS runtime to this UI. The adapter
(`js/adapter.js`) is transport-agnostic, small (~150 lines), and documented
inline. Read this file once; everything else is in `js/adapter.js`.

---

## 1. Architecture rules

- Combat Mode is a **presentation and interaction layer**. It never executes
  actions, never touches the OS, and never holds credentials.
- The runtime owns truth. The UI displays states the runtime sends and emits
  user intents the runtime may accept or ignore.
- The UI works with **zero runtime** attached (standalone demo mode). All demo
  activity is labelled as simulated.

## 2. Transports (auto-detected at load)

| Transport | Detection | Outbound (UI → runtime) | Inbound (runtime → UI) |
|-----------|-----------|--------------------------|------------------------|
| `webview2` | `window.chrome.webview.postMessage` exists | `chrome.webview.postMessage(JSON.stringify(envelope))` | Host calls `PostWebMessageAsJson(msg)` — the adapter listens on `chrome.webview` `message` events |
| `custom-host` | `window.JARVIS_HOST = { post(msg) }` defined before/at load | `JARVIS_HOST.post(envelope)` | Host calls `JARVIS_COMBAT.receive(type, payload)` |
| `standalone` | neither found | events recorded in memory (`JARVIS_COMBAT.getOutLog()`) | demo scenarios drive the UI internally |

There is also a transport-independent inbound bridge:

```js
window.dispatchEvent(new CustomEvent('jarvis-combat-event', {
  detail: { type: 'combat:status', payload: { message: 'Hello' } }
}));
```

Check the active transport any time via `JARVIS_COMBAT.transport`.

## 3. Message envelope (both directions)

```json
{
  "source": "jarvis-combat-ui",        // UI sends this; runtime uses "jarvis-runtime"
  "version": "1.0.0",
  "type": "combat:task-start",
  "payload": { },
  "ts": "2026-10-25T09:00:00.000Z"
}
```

`version` is the UI release version. Unknown `type` values are ignored safely
(`receive()` returns `false`), so the runtime can evolve independently.

## 4. Inbound events (runtime → UI)

Call exactly one of:

```js
JARVIS_COMBAT.receive('combat:task-start', { ...payload });   // any JS host
// or
chrome.webview.postWebMessageAsJson(envelope);                 // WebView2 host
// or dispatch the CustomEvent bridge (see §2)
```

### `combat:mode-enter`
Combat Mode became the active presentation.
Payload: `{ "mode": "combat" }` (informational; logged).

### `combat:mode-exit`
Runtime is about to leave Combat Mode. The UI acknowledges with outbound
`combat:mode-exit-request` and shows a hand-off toast. Payload: `{}`.

### `combat:listening-start`
UI → LISTENING (only from READY).
Payload: `{ "source": "voice" | "text" }`.

### `combat:listening-stop`
UI → READY if currently LISTENING. Payload: `{}`.

### `combat:task-start`
Begin a real task. Replaces any active demo run.
```json
{
  "taskId": "task-2026-10-25-001",
  "title": "Recalibrate targeting subsystem",
  "intro": "Optional one-line plan summary shown while analysing.",
  "steps": [
    { "id": "s1", "label": "Establish diagnostic link", "detail": "Shown in the detail strip." },
    { "id": "s2", "label": "Baseline sensor sweep", "detail": "..." }
  ]
}
```
`step.id` values must be stable — they key all progress updates.

### `combat:task-progress`
Update one step. Send repeatedly as work proceeds.
```json
{
  "stepId": "s1",
  "status": "running" | "completed" | "failed" | "pending",
  "detail": "Optional replacement detail text.",
  "statusMessage": "Optional caption under the core."
}
```

### `combat:task-await-input`
Raise a decision. The UI switches to `AWAITING_INPUT` and opens the amber
confirmation dialog.
```json
{
  "requestId": "req-0007",
  "title": "Approve file overwrite",
  "message": "Writing the new profile will replace MARK42_targeting.cal.",
  "consequence": "FILE OPERATION - RESTRICTED ACTION"
}
```
The dialog stays open until the user decides **or** the runtime sends
`combat:task-progress` / `combat:task-resume` / `combat:task-complete`
(which closes it). The UI never approves on the user's behalf.

### `combat:task-resume`
Close the dialog and return to `EXECUTING` after an `await-input`.
Payload: `{}`.

### `combat:task-complete`
```json
{ "summary": "Diagnostics complete. All systems nominal." }
```

### `combat:task-fail`
```json
{ "code": "SERVO_TIMEOUT", "message": "Servo controller did not respond.", "recoverable": true }
```
`recoverable: true` enables the RETRY button (which tells the runtime via a
new `combat:command-submit`-style flow in demo, or simply re-issues
`combat:task-start` in live mode).

### `combat:status`
Update the caption line without touching task state.
Payload: `{ "message": "Scanning deck 7…" }`.

### `combat:reset`
Return the UI to READY and clear the task model. Payload: `{}`.

## 5. Outbound events (UI → runtime)

Subscribe on the host side (WebView2: `WebMessageReceived`, parse the JSON
envelope, check `source === "jarvis-combat-ui"`).

### `combat:ui-ready`
Sent once at boot. `{ "transport": "webview2", "version": "1.0.0", "states": [...] }`.

### `combat:state-change`
Every FSM transition. `{ "from": "READY", "to": "EXECUTING" }`.

### `combat:command-submit`
User submitted a command.
`{ "text": "recalibrate targeting", "source": "text" | "voice-demo" | "demo-bar" | "retry" }`.
The runtime decides what to do (usually: validate, then `combat:task-start`).

### `combat:cancel-request`
User pressed ABORT/Esc. `{ "state": "EXECUTING" }`. The runtime should stop
work and send `combat:task-fail`/`combat:task-complete`/`combat:reset`.
The UI has already returned to READY locally to stay responsive.

### `combat:decision-submit`
User answered a decision dialog — the most safety-critical event:
```json
{ "requestId": "req-0007", "decision": "approve" | "reject" }
```
Nothing is approved until the runtime receives and authorises this. If the
runtime disagrees (e.g. approval expired), send `combat:task-await-input`
again or `combat:task-fail`.

### `combat:mode-exit-request`
User/flow asked to leave Combat Mode. The host shell should hide/replace the
window content.

## 6. State coverage matrix

| Runtime situation | Events to send |
|---|---|
| User speaks a command | `combat:listening-start` → `combat:listening-stop` → `combat:task-start` |
| Multi-step work | `combat:task-start` + repeated `combat:task-progress` |
| Needs approval | `combat:task-await-input` → (user decides) → `combat:task-progress`/`combat:task-resume` |
| Done | `combat:task-complete` |
| Failed | `combat:task-fail` (optional new `combat:task-start` to retry) |
| Shell closing mode | `combat:mode-exit` |

## 7. WebView2 hosting recipe (C#)

```csharp
// 1. Load the UI
webView.CoreWebView2.Navigate("file:///C:/JARVIS/shell/combat/index.html");

// 2. OUTBOUND (runtime -> UI): post a JSON envelope
string json = """
  {"source":"jarvis-runtime","version":"1.0","type":"combat:task-start",
   "payload":{"taskId":"t1","title":"Recalibrate targeting",
     "steps":[{"id":"s1","label":"Link"},{"id":"s2","label":"Sweep"}]},"ts":"..."}
  """;
webView.CoreWebView2.PostWebMessageAsJson(json);

// 3. INBOUND (UI -> runtime): receive JSON envelopes
webView.CoreWebView2.WebMessageReceived += (s, e) =>
{
    var msg = JsonSerializer.Deserialize<CombatEnvelope>(e.WebMessageAsJson);
    if (msg.Source == "jarvis-combat-ui" && msg.Type == "combat:decision-submit")
        AuthorizeDecision(msg.Payload);   // your existing authorised engine decides
};
```

Notes:
- The adapter wires `chrome.webview` `message` events automatically — no extra
  script injection needed for inbound messages.
- Alternatively call `ExecuteScriptAsync("JARVIS_COMBAT.receive('combat:status', {...})")`.
- The UI is static; hosting it from `file://` or a localhost server both work.

## 8. Security rules honoured by this UI

- **No secrets in JS.** No API keys, tokens, activation codes or credentials
  exist anywhere in the bundle (verified by `tests/verify-static.js`). The
  runtime must inject/proxy any privileged material server-side or in the host
  process.
- **No privileges.** No `window.chrome` beyond the documented WebView2
  messaging surface, no shell execution, no OS automation, no remote control.
- **Decisions are explicit.** Approval requires a deliberate click or
  Ctrl+Enter; `Esc` always rejects; nothing auto-approves on a timer.
- **Honest labels.** Demo/simulated activity is labelled as such everywhere it
  appears.

## 9. Extension points

- New inbound event: add handling in `app.js → wireRuntimeEvents()`; declare
  the name in `adapter.js → INBOUND` and document it here.
- New state: extend `STATES`/`TRANSITIONS` in `js/state.js`, add a colour theme
  and `MODE_LINES`/`SYSTEMS_LINES` entry in `app.js`, then update the help
  overlay table in `index.html`.
- Different demo data: edit `js/scenarios.js` (validated at boot; problems are
  logged, never thrown).
