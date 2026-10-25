/* ============================================================================
   J.A.R.V.I.S. COMBAT MODE — js/adapter.js
   Integration adapter between the real JARVIS runtime (host) and this UI.

   TRANSPORTS (auto-detected, first match wins):
     1. 'webview2'    - window.chrome.webview.postMessage exists (WebView2).
                        Outbound: chrome.webview.postMessage(JSON string).
                        Inbound:  host uses PostWebMessageAsJson -> the adapter
                        listens on window.chrome.webview 'message' events.
     2. 'custom-host' - host defines window.JARVIS_HOST = { post(msg) }.
                        Inbound: host calls window.JARVIS_COMBAT.receive(...).
     3. 'standalone'  - no runtime attached. Outbound events are still recorded
                        in an in-memory log (see getOutLog) so the full event
                        contract can be inspected in demo mode.

   MESSAGE ENVELOPE (both directions):
     { source: 'jarvis-combat-ui' | 'jarvis-runtime',
       version: string, type: string, payload: object, ts: ISO-8601 string }

   Full event catalogue + payload schemas: see INTEGRATION.md.
   Exposes: window.JARVISCombatAdapter (aliased as window.JARVIS_COMBAT)
   ========================================================================== */
(function (global) {
  'use strict';

  var VERSION = '1.0.0';
  var SOURCE = 'jarvis-combat-ui';

  /** Events the UI understands (runtime -> UI). */
  var INBOUND = Object.freeze([
    'combat:mode-enter',
    'combat:mode-exit',
    'combat:listening-start',
    'combat:listening-stop',
    'combat:task-start',
    'combat:task-progress',
    'combat:task-await-input',
    'combat:task-resume',
    'combat:task-complete',
    'combat:task-fail',
    'combat:status',
    'combat:reset'
  ]);

  /** Events the UI emits (UI -> runtime). */
  var OUTBOUND = Object.freeze([
    'combat:ui-ready',
    'combat:state-change',
    'combat:command-submit',
    'combat:cancel-request',
    'combat:decision-submit',
    'combat:mode-exit-request'
  ]);

  var handlers = {};      // type -> Array<fn>
  var outLog = [];        // recorded outbound events (also in standalone)
  var inLog = [];         // recorded inbound events (debug aid)
  var transport = 'standalone';

  function detectTransport() {
    try {
      if (global.chrome && global.chrome.webview &&
          typeof global.chrome.webview.postMessage === 'function') {
        return 'webview2';
      }
    } catch (e) { /* access can throw in sandboxed frames */ }
    if (global.JARVIS_HOST && typeof global.JARVIS_HOST.post === 'function') {
      return 'custom-host';
    }
    return 'standalone';
  }

  function makeEnvelope(type, payload) {
    return {
      source: SOURCE,
      version: VERSION,
      type: type,
      payload: payload || {},
      ts: new Date().toISOString()
    };
  }

  /* ---------------- Outbound (UI -> runtime) ---------------- */

  function sendOut(type, payload) {
    var msg = makeEnvelope(type, payload);
    outLog.push(msg);
    if (outLog.length > 200) { outLog.shift(); }

    try {
      if (transport === 'webview2') {
        global.chrome.webview.postMessage(JSON.stringify(msg));
      } else if (transport === 'custom-host') {
        global.JARVIS_HOST.post(msg);
      }
      // 'standalone': recorded only. No fake backend is contacted.
    } catch (e) {
      // Host bridge failures must never break the UI.
    }
    return msg;
  }

  /* ---------------- Inbound (runtime -> UI) ---------------- */

  function on(type, fn) {
    if (!handlers[type]) { handlers[type] = []; }
    handlers[type].push(fn);
    return function () { off(type, fn); };
  }

  function off(type, fn) {
    var arr = handlers[type];
    var i = arr ? arr.indexOf(fn) : -1;
    if (i >= 0) { arr.splice(i, 1); }
  }

  /**
   * Entry point for the host runtime. Returns true if at least one handler
   * ran, false if the event type is unknown to the UI (or has no handlers).
   */
  function receive(type, payload) {
    if (typeof type !== 'string') { return false; }
    inLog.push(makeEnvelope(type, payload));
    if (inLog.length > 200) { inLog.shift(); }
    var arr = handlers[type];
    if (!arr || !arr.length) { return false; }
    arr.slice().forEach(function (fn) {
      try { fn(payload || {}); }
      catch (e) { /* handler errors are contained; UI keeps running */ }
    });
    return true;
  }

  /* ---------------- Transport wiring ---------------- */

  function wireWebview2Inbound() {
    try {
      if (global.chrome && global.chrome.webview &&
          typeof global.chrome.webview.addEventListener === 'function') {
        global.chrome.webview.addEventListener('message', function (event) {
          var data = event.data;
          if (typeof data === 'string') {
            try { data = JSON.parse(data); } catch (e) { return; }
          }
          if (data && data.type) { receive(data.type, data.payload); }
        });
      }
    } catch (e) { /* not in WebView2 or access denied */ }
  }

  /** Hosts may also dispatch: new CustomEvent('jarvis-combat-event', {detail:{type,payload}}) */
  function wireDomEventBridge() {
    if (typeof global.addEventListener !== 'function') { return; }
    global.addEventListener('jarvis-combat-event', function (ev) {
      var d = ev && ev.detail;
      if (d && d.type) { receive(d.type, d.payload); }
    });
  }

  transport = detectTransport();
  wireWebview2Inbound();
  wireDomEventBridge();

  var api = Object.freeze({
    VERSION: VERSION,
    INBOUND: INBOUND,
    OUTBOUND: OUTBOUND,
    transport: transport,
    on: on,
    off: off,
    receive: receive,
    sendOut: sendOut,
    getOutLog: function () { return outLog.slice(); },
    getInLog: function () { return inLog.slice(); }
  });

  global.JARVISCombatAdapter = api;
  try {
    // Convenience alias used in INTEGRATION.md examples.
    global.JARVIS_COMBAT = api;
  } catch (e) { /* read-only global in some embedders */ }

})(typeof window !== 'undefined' ? window : globalThis);
