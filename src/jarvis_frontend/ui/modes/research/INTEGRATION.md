# Integration Guide - connecting the real JARVIS runtime

This UI is a standalone deliverable. It ships with a **demo transport** that
simulates a research backend locally. Everything visual is driven by one
event seam, so replacing the demo with your real runtime means plugging in a
different transport - **no UI rewrites**.

```
+--------------------------- JarvisBridge (window.JarvisBridge) ---------------------------+
|                                                                                          |
|   UI intents (app.js)                transport (pluggable)            runtime events     |
|   ------------------->  bridge.send("ui:*")  ---------------->  your backend           |
|   <-------------------  bridge.emit("runtime:*")  <-----------  (pushes events)        |
|                                                                                          |
+------------------------------------------------------------------------------------------+
```

## 1. Architecture rules (already enforced in code)

| Layer | File | Rule |
|-------|------|------|
| Presentation | `ui.js` | Renders purely from the store. No demo knowledge, no timers. |
| State | `app.js` | Only place that maps runtime events -> store mutations. |
| Integration | `bridge.js` | The ONLY seam. Transport is swappable. Keeps a rolling event log. |
| Demo data | `demo-data.js`, `demo-transport.js` | Local-only simulation. Delete both and nothing else breaks. |

The UI never imports demo data directly; it only reacts to events. When your
runtime emits the events in section 3, the interface behaves identically to
the demo.

## 2. Transport interface

A transport is any object with one required method:

```js
{
  /**
   * Receive a UI command. Types are the "ui:*" events in section 4.
   * May be synchronous or kick off async work internally.
   */
  handle: function (type, payload) { /* ... */ },

  /** Optional: called once when registered. */
  attach: function (bridge) { /* keep a reference, subscribe, etc. */ }
}
```

Register it and push runtime events back through the bridge singleton:

```js
var myTransport = {
  handle: function (type, payload) {
    window.chrome.webview.postMessage({ source: 'deep-research-ui', type: type, payload: payload });
  }
};

window.JarvisBridge.setTransport(myTransport);

// Later, from messages your host pushes into the page:
function onHostMessage(runtimeEvent) {
  window.JarvisBridge.emit(runtimeEvent.type, runtimeEvent.payload);
}
```

Debugging aids: `window.JarvisBridge.getLog()` (rolling 400-event log with
direction tags), `window.JarvisBridge.clearLog()`.

## 3. Runtime -> UI events (your backend pushes these)

All events go through `window.JarvisBridge.emit(type, payload)`. Unknown
types are ignored safely, so you can add extras without touching the UI.

| Type | Payload | When / notes |
|------|---------|--------------|
| `session:created` | `{ sessionId, query, scenarioId?, startedAt, demo? }` | Research session accepted. Resets the workspace to running. |
| `stages:sync` | `{ sessionId, stages: [{ id, title, weight, status, tasks: [{ id, label, status }] }] }` | Snapshot of the whole pipeline. Send on every stage/task change. `status`: `pending / active / done / failed / skipped`. **Weights must sum to 100** - progress % is derived from them. |
| `live:status` | `{ sessionId, text }` | Human-readable status line (header + status strip). |
| `sources:upsert` | `{ sessionId, source: { id, type, title, domain, url (nullable), summary, relevance (0-100), verification } }` | New or updated source. `type`: `web / docs / news / forums / repos / models`. `verification`: `verified / cross-checked / pending / unverified`. Send again with the same `id` to update (e.g. verification upgrade). |
| `findings:upsert` | `{ sessionId, category, item: { text, refs: [sourceId, ...] } }` | One finding. `category`: `key / supporting / conflicting / uncertainties / conclusions / open`. |
| `question:raised` | `{ sessionId, question: { id, text, choices: [{ id, label, detail? }], allowFreeText, defaultChoiceId } }` | **Blocking** decision. Pauses the pipeline UI until `question:resolved`. |
| `question:resolved` | `{ sessionId }` | Closes the dialog; running resumes. |
| `recommendation:update` | `{ sessionId, recommendedId, reason }` | Re-rank the recommended option (e.g. after an answer). |
| `options:ready` | `{ sessionId, options: [OptionCard], recommendedId, intro }` | Comparison data. **Omit this event entirely when there are no meaningful alternatives** - the panel stays hidden. |
| `summary:ready` | `{ sessionId, text, choiceNote, advice }` | Analysis summary panel content. |
| `report:ready` | `{ sessionId, report: Report }` | Terminal success. Opens the Report view. |
| `progress:set` | `{ sessionId, percent }` | OPTIONAL override when you cannot provide stage/task granularity. Without it, % is derived from `stages:sync`. |
| `task:failed` | `{ sessionId, stageId, taskId, message }` | Marks a task failed (shows retry affordance together with a `failed` task status in `stages:sync`). |
| `session:error` | `{ sessionId, error: { message, recoverable } }` | Terminal failure state with Retry / Standby actions. |
| `session:cancelled` | `{ sessionId, reason }` | Terminal cancelled state; partial results are kept visible. |

`OptionCard` shape:

```js
{
  id: 'A',
  name: 'Quantized 3B-class model',
  tag: 'Recommended',            // Recommended | Good | Alternative
  tagline: 'Best answer quality within the hardware budget',
  pros: ['...'], cons: ['...'],
  scores: { Quality: 9, Speed: 5, Cost: 7, Maintenance: 6 },  // 0-10, keys free-form
  evidence: 'Strong',            // Strong | Moderate | Limited
  tradeoff: 'Trades speed for quality.'
}
```

`Report` shape:

```js
{
  title: 'Deep Research Report',
  query: '...',                       // echoed research question
  generatedAt: Date | ISO string,
  durationLabel: '00:42',             // optional
  demoNote: '...',                    // honesty note shown under the meta line
  sections: [
    { heading: 'Summary',       type: 'para',  body: '...' },
    { heading: 'Key findings',  type: 'list',  items: [{ text, refs: [1, 2] }] },  // numbers into references
    { heading: 'Recommended option', type: 'option',
      option: { id: 'A', name: '...', tagline: '...', evidence: 'Strong', note: '...' } }
  ],
  references: [ { id, title, domain, url (nullable) }, ... ]
}
```

## 4. UI -> runtime commands (you receive these in `handle`)

| Type | Payload | Trigger |
|------|---------|---------|
| `ui:research:start` | `{ query, scenarioId }` | Composer submit or quick chip. |
| `ui:research:cancel` | `{ reason }` | Stop button (composer or progress panel). |
| `ui:question:answer` | `{ questionId?, choiceId, text }` | Decision dialog. `choiceId` is null for free text. |
| `ui:retry` | `{}` | "Retry failed step" button. |
| `ui:retry-session` | *(sent as `ui:session:new` + `ui:research:start`)* | "Retry session" after an error. |
| `ui:option:select` | `{ optionId }` | Selecting an option card (inspection). |
| `ui:option:confirm` | `{ optionId }` | Confirming the choice. |
| `ui:source:open` | `{ sourceId, url }` | User opened a source link (the browser also navigates normally). |
| `ui:report:copy` | `{}` | "Copy report" clicked. |
| `ui:session:new` | `{ previousSessionId }` | Fresh standby requested (also used before re-starts). |
| `ui:followup:submit` | *(arrives as `ui:research:start` with the follow-up text)* | Composer used after completion. |

## 5. Wiring pattern for WebView2 (your existing host)

**Host side (C#, WinForms/WPF):**

```csharp
// Forward UI commands from the page to your runtime
webView.CoreWebView2.WebMessageReceived += (s, e) =>
{
    var msg = System.Text.Json.JsonSerializer.Deserialize<JsMessage>(e.WebMessageAsJson);
    // msg.source == "deep-research-ui", msg.type like "ui:research:start"
    jarvisRuntime.Dispatch(msg.type, msg.payload);
};

// Push runtime events into the page
void PushToUi(string type, object payload) =>
    webView.CoreWebView2.PostWebMessageAsJson(
        System.Text.Json.JsonSerializer.Serialize(new { type, payload }));
```

**Page side (add one small file, e.g. `js/host-transport.js`, loaded after `bridge.js`):**

```js
(function () {
  'use strict';
  var bridge = window.JarvisBridge;

  var webviewTransport = {
    handle: function (type, payload) {
      if (window.chrome && window.chrome.webview) {
        window.chrome.webview.postMessage({ source: 'deep-research-ui', type: type, payload: payload });
      }
    }
  };

  if (window.chrome && window.chrome.webview) {
    window.chrome.webview.addEventListener('message', function (e) {
      var msg = e.data || {};
      if (msg.type) bridge.emit(msg.type, msg.payload);   // host -> UI events
    });
    bridge.setTransport(webviewTransport);                 // replaces the demo transport
  }
})();
```

Add `<script src="js/host-transport.js"></script>` **after** `bridge.js` in
`index.html` and **before** `app.js`. That is the whole integration.

## 6. Wiring pattern for HTTP backends

```js
var httpTransport = {
  handle: function (type, payload) {
    fetch('/jarvis/research', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: type, payload: payload })
    });
  }
};
window.JarvisBridge.setTransport(httpTransport);

var es = new EventSource('/jarvis/research/events?sessionId=...');
es.onmessage = function (m) {
  var evt = JSON.parse(m.data);
  window.JarvisBridge.emit(evt.type, evt.payload);
};
```

Map commands to routes if you prefer REST over a single endpoint - the UI
does not care.

## 7. Replacing or editing demo content

- To change only the sample scenarios: edit `js/demo-data.js`. Keep stage
  weights summing to 100 (validated at boot and in the test suite).
- To change pacing only: edit the delay values in `js/demo-transport.js`.
- To remove the demo entirely: delete `demo-data.js` / `demo-transport.js`
  references from `index.html` and ship only a real transport. `app.js` shows
  a clear error card if no transport is attached when a command is sent
  (`bridge.send` returns `false` and logs a warning).

## 8. Theming

All colors, radii, fonts and motion tokens live in `:root` CSS variables at
the top of `styles.css` (`--cyan`, `--blue`, `--violet`, `--pink`, `--panel`,
...). Restyle the whole mode without touching markup or logic. The layout
responds from ~360 px embedded width up to large desktops; the 4-column grid
collapses in two documented breakpoints (`1200px`, `980px`).

## 9. Contract tests

`tests/run-tests.js` asserts the shapes the UI depends on (stage weights,
source/findings integrity, option cards, report builder, transport event
ordering). Keep those tests green when you implement your transport against
the same contract - they double as executable documentation.
