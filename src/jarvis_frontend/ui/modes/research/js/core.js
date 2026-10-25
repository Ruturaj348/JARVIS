/* ==========================================================================
   J.A.R.V.I.S. - Deep Research Mode UI
   core.js - shared primitives: namespace, DOM helpers, escaping,
   event emitter, application store, progress computation, clipboard.
   Vanilla ES2017+, classic script (no modules) for file:// + WebView2.
   ========================================================================== */
(function () {
  'use strict';

  var JDR = window.JDR = window.JDR || {};

  /* ---------- Utilities ---------- */

  /** Escape a string for safe interpolation into innerHTML. */
  function esc(value) {
    return String(value === null || value === undefined ? '' : value)
      .replace(/[&<>"']/g, function (c) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
      });
  }

  /** Minimal unique id. */
  var uidCounter = 0;
  function uid(prefix) {
    uidCounter += 1;
    return (prefix || 'id') + '-' + Date.now().toString(36) + '-' + uidCounter;
  }

  function clamp(n, min, max) { return Math.min(max, Math.max(min, n)); }

  function formatElapsed(ms) {
    var total = Math.max(0, Math.floor(ms / 1000));
    var m = Math.floor(total / 60);
    var s = total % 60;
    return (m < 10 ? '0' + m : '' + m) + ':' + (s < 10 ? '0' + s : '' + s);
  }

  function formatClock(date) {
    var h = date.getHours(), m = date.getMinutes();
    return (h < 10 ? '0' + h : '' + h) + ':' + (m < 10 ? '0' + m : '' + m);
  }

  function prefersReducedMotion() {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  /** Announce a message to screen readers via the polite live region. */
  function announce(message) {
    var el = document.getElementById('srAnnounce');
    if (!el) return;
    el.textContent = '';
    window.setTimeout(function () { el.textContent = message; }, 30);
  }

  /** Copy text to the clipboard with a document.execCommand fallback (file://). */
  function copyText(text) {
    return new Promise(function (resolve) {
      var done = function (ok) { resolve(ok); };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(fallbackCopy(text)); });
      } else {
        done(fallbackCopy(text));
      }
    });
  }

  function fallbackCopy(text) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return ok;
    } catch (err) {
      return false;
    }
  }

  /* ---------- Event emitter ---------- */
  function Emitter() { this._handlers = {}; }
  Emitter.prototype.on = function (type, fn) {
    (this._handlers[type] = this._handlers[type] || []).push(fn);
    return this;
  };
  Emitter.prototype.off = function (type, fn) {
    var list = this._handlers[type];
    if (!list) return this;
    this._handlers[type] = list.filter(function (f) { return f !== fn; });
    return this;
  };
  Emitter.prototype.emit = function (type, payload) {
    var list = this._handlers[type] || [];
    for (var i = 0; i < list.length; i++) {
      try {
        list[i](payload);
      } catch (err) {
        if (window.console && console.error) console.error('[JDR] handler error for "' + type + '":', err);
      }
    }
    return this;
  };

  /* ---------- Application store ----------
     Single source of truth. Mutations flow through apply(event) so every
     state change is attributable to a bridge event (demo or real host).   */
  function createStore(initialState) {
    var state = initialState;
    var emitter = new Emitter();

    function get() { return state; }

    function set(mutator) {
      var next = mutator(state);
      if (next === undefined) return state;
      state = next;
      emitter.emit('change', state);
      return state;
    }

    function reset(freshState) {
      state = freshState;
      emitter.emit('change', state);
    }

    return { get: get, set: set, reset: reset, subscribe: function (fn) { return emitter.on('change', fn); } };
  }

  /* ---------- Progress computation ----------
     Progress is DERIVED from stage/task state - never from a fake animation.
     Stage weights must sum to 100. A stage contributes:
       - full weight when done
       - partial weight (its completed task fraction) when active/failed
       - 0 when pending                                           */
  function computeProgress(stages) {
    if (!stages || !stages.length) return 0;
    var total = 0;
    for (var i = 0; i < stages.length; i++) {
      var stage = stages[i];
      var w = Number(stage.weight) || 0;
      if (stage.status === 'done' || stage.status === 'skipped') {
        total += w;
        continue;
      }
      if (stage.status === 'pending') continue;
      // active or failed: count completed tasks fraction
      var tasks = stage.tasks || [];
      if (!tasks.length) {
        if (stage.status === 'done') total += w;
        continue;
      }
      var done = 0;
      for (var t = 0; t < tasks.length; t++) {
        if (tasks[t].status === 'done') done++;
      }
      total += w * (done / tasks.length);
    }
    return clamp(Math.round(total), 0, 100);
  }

  /** Validate demo scenario integrity (used by tests). */
  function validateStages(stages) {
    var sum = 0;
    var ids = {};
    for (var i = 0; i < stages.length; i++) {
      var s = stages[i];
      if (!s.id || ids[s.id]) return { ok: false, reason: 'duplicate or missing stage id: ' + s.id };
      ids[s.id] = true;
      sum += Number(s.weight) || 0;
    }
    return sum === 100 ? { ok: true } : { ok: false, reason: 'stage weights sum to ' + sum + ', expected 100' };
  }

  JDR.esc = esc;
  JDR.uid = uid;
  JDR.clamp = clamp;
  JDR.formatElapsed = formatElapsed;
  JDR.formatClock = formatClock;
  JDR.prefersReducedMotion = prefersReducedMotion;
  JDR.announce = announce;
  JDR.copyText = copyText;
  JDR.Emitter = Emitter;
  JDR.createStore = createStore;
  JDR.computeProgress = computeProgress;
  JDR.validateStages = validateStages;
})();
