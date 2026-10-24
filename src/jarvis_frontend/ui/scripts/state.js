/* JARVIS Sidebar — state.js
   Tiny observable store for PRESENTATION state only.
   Host-authoritative values (AI responses, connection status,
   microphone state, tasks, memory) enter through integration-api.js.
   Load order: state.js -> sidebar.js -> integration-api.js */
(function (global) {
  'use strict';

  function createState(initial) {
    var state = Object.assign({
      open: false,            // sidebar visible (any form)
      minimized: false,       // collapsed to header strip
      pinned: false,          // user pinned sidebar (host decides behavior)
      activeTab: 'chat',      // chat | tasks | memory | tools
      demo: false,            // demo badge
      busy: false,            // assistant turn in progress (typing indicator)
      status: { connection: 'offline', label: 'Offline', session: '' },
      mic: { visible: true, state: 'idle', detail: '' }
    }, initial || {});

    var listeners = new Set();

    function get() { return state; }

    function set(patch) {
      Object.assign(state, patch);
      emit({ type: 'change', patch: patch });
    }

    function subscribe(fn) {
      listeners.add(fn);
      return function unsubscribe() { listeners.delete(fn); };
    }

    function emit(evt) {
      listeners.forEach(function (fn) {
        try { fn(evt, state); }
        catch (e) { console.error('[JARVIS_SIDEBAR] state listener error:', e); }
      });
    }

    return { get: get, set: set, subscribe: subscribe };
  }

  global.JARVIS_SIDEBAR_STATE = { create: createState, version: '1.0.0' };
})(window);