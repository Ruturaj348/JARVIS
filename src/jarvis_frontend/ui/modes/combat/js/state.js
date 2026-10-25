/* ============================================================================
   J.A.R.V.I.S. COMBAT MODE — js/state.js
   Finite state machine + task model + tiny pub/sub store.
   DOM-free: safe to load in Node-style harnesses and unit tests.
   Exposes: window.CombatState  { STATES, TRANSITIONS, createStore }
   ========================================================================== */
(function (global) {
  'use strict';

  /** All operating states of the Combat Mode core. */
  var STATES = Object.freeze([
    'READY', 'LISTENING', 'ANALYZING', 'EXECUTING',
    'AWAITING_INPUT', 'COMPLETED', 'ERROR'
  ]);

  /**
   * Allowed transitions. Anything not listed here is rejected by the store
   * and logged, so the UI can never drift into an undefined visual state.
   */
  var TRANSITIONS = Object.freeze({
    READY:          Object.freeze(['LISTENING', 'ANALYZING', 'EXECUTING', 'AWAITING_INPUT', 'ERROR']),
    LISTENING:      Object.freeze(['ANALYZING', 'READY', 'ERROR']),
    ANALYZING:      Object.freeze(['EXECUTING', 'AWAITING_INPUT', 'COMPLETED', 'ERROR', 'READY']),
    EXECUTING:      Object.freeze(['ANALYZING', 'AWAITING_INPUT', 'COMPLETED', 'ERROR', 'READY']),
    AWAITING_INPUT: Object.freeze(['EXECUTING', 'ANALYZING', 'COMPLETED', 'ERROR', 'READY']),
    COMPLETED:      Object.freeze(['READY']),
    ERROR:          Object.freeze(['READY', 'ANALYZING'])
  });

  var STEP_STATUSES = Object.freeze(['pending', 'running', 'completed', 'failed']);

  /**
   * Creates an observable combat store.
   * Topics: 'state' {from,to,detail,ts} | 'log' {text,level,ts}
   *         'status' {text,ts} | 'task' {kind, ...}
   */
  function createStore(initialState) {
    var state = initialState || 'READY';
    var listeners = { state: [], log: [], status: [], task: [] };
    var history = [{ state: state, ts: Date.now(), detail: null }];

    /* Runtime task model ------------------------------------------------- */
    var task = {
      present: false,
      id: null,
      title: null,
      intro: null,
      steps: [],          // { id, label, detail, status }
      startedAt: null,
      endedAt: null,
      outcome: null,      // 'completed' | 'failed' | 'cancelled' | null
      summary: null,
      errorCode: null,
      errorMessage: null,
      recoverable: false
    };

    function on(topic, fn) {
      if (!listeners[topic]) { listeners[topic] = []; }
      listeners[topic].push(fn);
      return function () { off(topic, fn); };
    }

    function off(topic, fn) {
      var arr = listeners[topic];
      var i = arr ? arr.indexOf(fn) : -1;
      if (i >= 0) { arr.splice(i, 1); }
    }

    function emit(topic, payload) {
      var arr = (listeners[topic] || []).slice();
      for (var i = 0; i < arr.length; i++) {
        try { arr[i](payload); }
        catch (e) { /* a broken listener must never break the store */ }
      }
    }

    function log(text, level) {
      emit('log', { text: String(text), level: level || 'info', ts: Date.now() });
    }

    function setStatus(text) {
      emit('status', { text: String(text), ts: Date.now() });
    }

    function can(next) {
      return STATES.indexOf(next) >= 0 && TRANSITIONS[state].indexOf(next) >= 0;
    }

    /** Attempts a transition. Returns true on success, false if rejected. */
    function set(next, detail) {
      if (STATES.indexOf(next) < 0) {
        log('Unknown state "' + next + '" rejected.', 'warn');
        return false;
      }
      if (next === state) { return true; }
      if (!can(next)) {
        log('Illegal transition ' + state + ' -> ' + next + ' rejected.', 'warn');
        return false;
      }
      var from = state;
      state = next;
      history.push({ state: next, ts: Date.now(), detail: detail || null });
      emit('state', { from: from, to: next, detail: detail || null, ts: Date.now() });
      return true;
    }

    /* Task actions -------------------------------------------------------- */
    function startTask(def) {
      if (!def || !def.id || !def.title || !Object.prototype.hasOwnProperty.call(def, 'steps') || !def.steps.length) {
        log('startTask rejected: invalid task definition.', 'warn');
        return false;
      }
      task.present = true;
      task.id = def.id;
      task.title = def.title;
      task.intro = def.intro || '';
      task.steps = def.steps.map(function (s) {
        return {
          id: String(s.id),
          label: String(s.label || s.id),
          detail: String(s.detail || ''),
          status: 'pending'
        };
      });
      task.startedAt = Date.now();
      task.endedAt = null;
      task.outcome = null;
      task.summary = null;
      task.errorCode = null;
      task.errorMessage = null;
      task.recoverable = false;
      emit('task', { kind: 'start', task: snapshot() });
      return true;
    }

    function setStep(stepId, status, detail) {
      if (!task.present) { return false; }
      if (STEP_STATUSES.indexOf(status) < 0) { return false; }
      var step = null;
      for (var i = 0; i < task.steps.length; i++) {
        if (task.steps[i].id === stepId) { step = task.steps[i]; break; }
      }
      if (!step) { return false; }
      step.status = status;
      if (detail) { step.detail = String(detail); }
      emit('task', { kind: 'step', stepId: stepId, status: status, task: snapshot() });
      return true;
    }

    function currentStep() {
      if (!task.present) { return null; }
      for (var i = 0; i < task.steps.length; i++) {
        if (task.steps[i].status === 'running') { return task.steps[i]; }
      }
      return null;
    }

    function progress() {
      if (!task.present || !task.steps.length) { return 0; }
      var done = 0;
      for (var i = 0; i < task.steps.length; i++) {
        if (task.steps[i].status === 'completed') { done++; }
      }
      return Math.round((done / task.steps.length) * 100);
    }

    function endTask(outcome, summary) {
      if (!task.present) { return false; }
      task.outcome = outcome;
      task.summary = summary || null;
      task.endedAt = Date.now();
      // Freeze running steps according to outcome.
      for (var i = 0; i < task.steps.length; i++) {
        if (task.steps[i].status === 'running') {
          task.steps[i].status = (outcome === 'completed') ? 'completed' : 'failed';
        }
      }
      emit('task', { kind: 'end', outcome: outcome, task: snapshot() });
      return true;
    }

    function failTask(code, message, recoverable) {
      if (!task.present) { return false; }
      task.errorCode = String(code || 'UNKNOWN');
      task.errorMessage = String(message || 'The operation failed.');
      task.recoverable = !!recoverable;
      emit('task', { kind: 'fail', task: snapshot() });
      return true;
    }

    function clearTask() {
      task.present = false;
      task.id = null; task.title = null; task.intro = null;
      task.steps = []; task.startedAt = null; task.endedAt = null;
      task.outcome = null; task.summary = null;
      task.errorCode = null; task.errorMessage = null; task.recoverable = false;
      emit('task', { kind: 'cleared', task: null });
    }

    function snapshot() {
      if (!task.present) { return null; }
      return {
        id: task.id,
        title: task.title,
        intro: task.intro,
        steps: task.steps.map(function (s) {
          return { id: s.id, label: s.label, detail: s.detail, status: s.status };
        }),
        startedAt: task.startedAt,
        endedAt: task.endedAt,
        outcome: task.outcome,
        summary: task.summary,
        errorCode: task.errorCode,
        errorMessage: task.errorMessage,
        recoverable: task.recoverable,
        progress: progress()
      };
    }

    return Object.freeze({
      on: on,
      off: off,
      can: can,
      set: set,
      get: function () { return state; },
      log: log,
      setStatus: setStatus,
      startTask: startTask,
      setStep: setStep,
      endTask: endTask,
      failTask: failTask,
      clearTask: clearTask,
      currentStep: currentStep,
      progress: progress,
      getTask: snapshot,
      hasTask: function () { return task.present; },
      history: function () { return history.slice(); },
      STATES: STATES,
      TRANSITIONS: TRANSITIONS,
      STEP_STATUSES: STEP_STATUSES
    });
  }

  global.CombatState = Object.freeze({
    STATES: STATES,
    TRANSITIONS: TRANSITIONS,
    STEP_STATUSES: STEP_STATUSES,
    createStore: createStore
  });

})(typeof window !== 'undefined' ? window : globalThis);
