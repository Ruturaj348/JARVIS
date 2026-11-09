/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — bridge.js
   ---------------------------------------------------------------------------
   Integration adapter between this UI and the JARVIS host runtime.

   Two transports are supported and auto-detected:
     1. 'webview2'    : window.chrome.webview (WebView2 postMessage)
     2. 'custom-host' : window.JarvisHost.send(...) injected by the host page
     3. 'none'        : standalone demo mode — everything still works locally

   Every event also exists as a DOM CustomEvent on `window`, so a host that
   prefers events over postMessage can simply dispatch/listen:

     Host -> UI : window.dispatchEvent(new CustomEvent('jarvis:mode:change',
                                  { detail: { mode: 'combat', source: 'host' } }))
     UI -> Host : listen for 'jarvis:app:open' on window (detail = payload)

   All event names are defined once in EVENTS below. To adapt the UI to an
   existing runtime with different names, edit EVENTS only — no other file
   needs to change (see INTEGRATION.md for payload schemas).
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;

  var EVENTS = {
    UI_READY:          'jarvis:ui:ready',
    MESSAGE_SUBMIT:    'jarvis:message:submit',
    MESSAGE_RESPONSE:  'jarvis:message:response',
    MODE_CHANGE:       'jarvis:mode:change',
    RUNTIME_STATE:     'jarvis:runtime:state',
    TASK_UPDATE:       'jarvis:task:update',
    SYSTEM_METRICS:    'jarvis:system:metrics',
    WEATHER_UPDATE:    'jarvis:weather:update',
    NEWS_UPDATE:       'jarvis:news:update',
    APP_OPEN:          'jarvis:app:open',
    FILE_OPEN:         'jarvis:file:open',
    BACKUP_REQUEST:    'jarvis:backup:request',
    SCREEN_SHARE:      'jarvis:screenshare:toggle',
    VOICE_TRANSCRIPT:  'jarvis:voice:transcript',
    VOICE_STATE:       'jarvis:voice:state',
    SHORTCUT_UPDATE:   'jarvis:shortcut:update'
  };

  /* Events the UI listens FOR (host -> UI direction). */
  var INBOUND = [
    EVENTS.MESSAGE_RESPONSE,
    EVENTS.MODE_CHANGE,
    EVENTS.RUNTIME_STATE,
    EVENTS.TASK_UPDATE,
    EVENTS.SYSTEM_METRICS,
    EVENTS.WEATHER_UPDATE,
    EVENTS.NEWS_UPDATE,
    EVENTS.VOICE_TRANSCRIPT
  ];

  var handlers = new Map();

  var Bridge = {
    EVENTS: EVENTS,
    transport: 'none',      /* 'none' | 'webview2' | 'custom-host' */
    hostAvailable: false,   /* a transport was detected at load */
    connected: false,       /* host actually sent something */

    init: function () {
      var self = this;

      /* --- transport detection --- */
      try {
        if (window.chrome && window.chrome.webview &&
            typeof window.chrome.webview.postMessage === 'function') {
          this.transport = 'webview2';
          this.hostAvailable = true;
          window.chrome.webview.addEventListener('message', function (e) {
            self._receiveEnvelope(e && e.data);
          });
        } else if (window.JarvisHost && typeof window.JarvisHost.send === 'function') {
          this.transport = 'custom-host';
          this.hostAvailable = true;
        }
      } catch (e) { /* stay standalone */ }

      /* window.postMessage envelope path (handy for tests and embedding). */
      window.addEventListener('message', function (e) {
        var d = e && e.data;
        if (d && typeof d === 'object' && d.source === 'jarvis-host') {
          self._receiveEnvelope(d);
        }
      });

      /* --- CustomEvent inbound listeners --- */
      INBOUND.forEach(function (type) {
        window.addEventListener(type, function (e) {
          /* Ignore the UI's own outbound dispatches (loop protection). */
          if (self._outing === type) return;
          self._dispatch(type, e ? e.detail : undefined);
        });
      });
    },

    /** UI -> host. Dispatches CustomEvent + posts envelope when hosted. */
    send: function (type, payload) {
      payload = payload == null ? {} : payload;
      var ts = Date.now();
      this._outing = type;
      try {
        window.dispatchEvent(new CustomEvent(type, { detail: payload }));
      } catch (e) {
        console.warn('[jarvis bridge] CustomEvent dispatch failed:', type, e);
      }
      this._outing = null;

      if (this.transport === 'webview2') {
        try {
          window.chrome.webview.postMessage({ source: 'jarvis-ui', type: type, payload: payload, ts: ts });
        } catch (e) {
          console.warn('[jarvis bridge] webview2 postMessage failed:', type, e);
        }
      } else if (this.transport === 'custom-host') {
        try {
          window.JarvisHost.send({ source: 'jarvis-ui', type: type, payload: payload, ts: ts });
        } catch (e) {
          console.warn('[jarvis bridge] JarvisHost.send failed:', type, e);
        }
      }
      return { type: type, payload: payload, ts: ts };
    },

    /** UI listens: register handler for inbound event type. Returns unbind fn. */
    on: function (type, fn) {
      if (!handlers.has(type)) handlers.set(type, new Set());
      handlers.get(type).add(fn);
      var self = this;
      return function () {
        var set = handlers.get(type);
        if (set) set.delete(fn);
        void self;
      };
    },

    /** Test/simulation hook: run inbound handlers as if the host sent it. */
    emitInbound: function (type, payload) {
      this._dispatch(type, payload);
    },

    /* --- internals --- */

    _receiveEnvelope: function (data) {
      if (!data || typeof data !== 'object') return;
      if (typeof data.type !== 'string' || data.type.indexOf('jarvis:') !== 0) return;
      if (data.source !== 'jarvis-host') return;
      if (!this.connected) {
        this.connected = true;
        J.bus.emit('bridge:connected', { transport: this.transport });
      }
      this._dispatch(data.type, data.payload);
    },

    _dispatch: function (type, payload) {
      var set = handlers.get(type);
      if (!set || !set.size) return;
      set.forEach(function (fn) {
        try { fn(payload); } catch (e) {
          console.error('[jarvis bridge] handler error for "' + type + '":', e);
        }
      });
    }
  };

  J.Bridge = Bridge;
})();
