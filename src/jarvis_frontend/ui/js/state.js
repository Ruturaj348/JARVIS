/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — state.js
   Central application state: UI state machine + operating mode.
   Modules never poke each other's DOM directly for these; they observe
   bus events 'state:changed' and 'mode:changed'.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;

  var APP_STATES = ['ready', 'listening', 'processing', 'executing', 'waiting', 'completed', 'error'];
  var MODES = ['normal', 'combat', 'deep-research'];
  var MODE_LABEL = {
    'normal': 'Normal Mode',
    'combat': 'Combat Mode',
    'deep-research': 'Deep Research Mode'
  };

  J.State = {
    ALL_STATES: APP_STATES,
    ALL_MODES: MODES,
    MODE_LABEL: MODE_LABEL,

    state: 'ready',
    detail: '',
    mode: 'normal',

    isValidState: function (s) { return APP_STATES.indexOf(s) !== -1; },
    isValidMode: function (m) { return MODES.indexOf(m) !== -1; },

    /** Set the UI state. Returns true when accepted. */
    set: function (state, detail) {
      if (!this.isValidState(state)) {
        console.warn('[jarvis state] rejected unknown state:', state);
        return false;
      }
      detail = detail == null ? '' : String(detail);
      if (state === this.state && detail === this.detail) return true;
      this.state = state;
      this.detail = detail;
      J.bus.emit('state:changed', { state: this.state, detail: this.detail });
      return true;
    },

    /** Change operating mode. Emits 'mode:changed'. Returns true when accepted. */
    setMode: function (mode, source) {
      if (!this.isValidMode(mode)) {
        console.warn('[jarvis state] rejected unknown mode:', mode);
        return false;
      }
      if (mode === this.mode) return false; /* no change */
      var previous = this.mode;
      this.mode = mode;
      J.bus.emit('mode:changed', { mode: mode, previous: previous, source: source || 'ui' });
      return true;
    }
  };
})();
