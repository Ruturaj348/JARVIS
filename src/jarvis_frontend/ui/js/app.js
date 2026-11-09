/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — app.js
   Bootstrap: settings load/apply, greeting, module init order, global
   error guard, runtime-state events, and the public host-facing API.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  /* Extend the core.js Settings stub with persistence + application. */
  (function () {
    var api = J.Settings;

    api.load = function () {
      var stored = J.Storage.get('settings', {});
      if (stored && typeof stored === 'object') {
        Object.keys(api.values).forEach(function (k) {
          if (typeof stored[k] === typeof api.values[k]) api.values[k] = stored[k];
        });
      }
    };
    api.save = function () { J.Storage.set('settings', api.values); };

    api.apply = function () {
      document.documentElement.classList.toggle('reduce-motion', !!api.values.reduceMotion);
    };

    api.init = function () {
      api.load();
      api.apply();
      J.bus.on('settings:changed', function (e) {
        if (e.key === 'reduceMotion') api.apply();
        if (e.key === 'userName') updateGreeting();
      });
    };
  })();

  /* ------------------------------------------------------------- greeting */
  function updateGreeting() {
    var el = U.byId('greetText');
    if (!el) return;
    var h = new Date().getHours();
    var part = h < 12 ? 'morning' : h < 17 ? 'afternoon' : 'evening';
    var name = J.Settings.values.userName || 'Sir';
    el.textContent = 'Good ' + part + ', ' + name + '! How can I assist you today?';
  }

  /* -------------------------------------------------------- error guard */
  var lastErrorToast = 0;
  function guardError(message) {
    J.State.set('error', String(message).slice(0, 80));
    var now = Date.now();
    if (now - lastErrorToast > 8000) {
      lastErrorToast = now;
      J.Toast.show('An unexpected error occurred. Details are in the browser console.', 'error');
    }
    /* Return to ready after a pause so a single error does not stick. */
    setTimeout(function () {
      if (J.State.state === 'error') J.State.set('ready');
    }, 5000);
  }

  /* ------------------------------------------------------------ boot */
  function boot() {
    J.Toast.init();
    J.Dialogs.init();
    J.Settings.init();

    J.Bridge.init();

    J.Sphere.init();
    J.StatusBar.init();
    J.Nav.init();
    J.Calendar.init();
    J.Tasks.init();
    J.QuickActions.init();
    J.Shortcuts.init();
    J.Modes.init();
    J.SystemPanel.init();
    J.Composer.init();
    J.Sessions.init();
    J.Voice.init();

    updateGreeting();

    /* Collapsible panels (chevron buttons in panel headers). */
    U.qsa('[data-collapse]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var panel = U.byId(btn.dataset.collapse);
        if (!panel) return;
        var collapsed = panel.classList.toggle('is-collapsed');
        btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
      });
    });

    var greetClose = U.byId('greetClose');
    if (greetClose) {
      greetClose.addEventListener('click', function () {
        var bubble = U.byId('greetBubble');
        if (bubble) bubble.hidden = true;
      });
    }

    /* Host-driven runtime state (documented event). */
    J.Bridge.on(J.Bridge.EVENTS.RUNTIME_STATE, function (payload) {
      if (!payload || typeof payload !== 'object') return;
      if (typeof payload.state !== 'string' || !J.State.isValidState(payload.state)) return;
      J.State.set(payload.state, typeof payload.detail === 'string' ? payload.detail : undefined);
    });

    /* Global error surfaces, without faking success anywhere. */
    window.addEventListener('error', function (e) {
      if (e && e.message) guardError(e.message);
    });
    window.addEventListener('unhandledrejection', function (e) {
      var reason = e && e.reason ? (e.reason.message || String(e.reason)) : 'unknown promise rejection';
      guardError(reason);
    });

    /* Announce readiness to the host (documented handshake). */
    J.Bridge.send(J.Bridge.EVENTS.UI_READY, {
      version: J.version,
      modes: J.State.ALL_MODES,
      capabilities: ['tasks', 'shortcuts', 'modes', 'composer', 'calendar', 'sessions', 'system', 'voice-sr']
    });

    console.info('[JARVIS] Normal Mode UI ready — v' + J.version +
      ' (transport: ' + J.Bridge.transport + (J.Storage.available ? '' : ', storage unavailable') + ')');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  /* ------------------------------------------------------------------ *
   * Public API for the JARVIS host (also documented in INTEGRATION.md) *
   * ------------------------------------------------------------------ */
  J.NormalModeUI = {
    version: J.version,
    get state() { return J.State.state; },
    get mode() { return J.State.mode; },
    setState: function (s, detail) { return J.State.set(s, detail); },
    setMode: function (m) { return J.Modes.request(m, { via: 'api' }); },
    pushRuntimeState: function (p) { J.Bridge.emitInbound(J.Bridge.EVENTS.RUNTIME_STATE, p); },
    pushMetrics: function (p) { J.Bridge.emitInbound(J.Bridge.EVENTS.SYSTEM_METRICS, p); },
    pushWeather: function (p) { J.Bridge.emitInbound(J.Bridge.EVENTS.WEATHER_UPDATE, p); },
    pushNews: function (p) { J.Bridge.emitInbound(J.Bridge.EVENTS.NEWS_UPDATE, p); },
    pushTask: function (p) { J.Bridge.emitInbound(J.Bridge.EVENTS.TASK_UPDATE, p); },
    pushVoiceTranscript: function (p) { J.Bridge.emitInbound(J.Bridge.EVENTS.VOICE_TRANSCRIPT, p); },
    /** Deliver an assistant response for a submitted message id. */
    respond: function (id, text, meta) {
      var payload = meta && typeof meta === 'object' ? meta : {};
      payload.id = id;
      payload.text = text;
      payload.final = payload.final !== false;
      J.Pipeline.receive(payload);
    }
  };
})();
