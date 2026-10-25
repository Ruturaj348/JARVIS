/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — modes.js
   Operating-mode selection (Combat / Deep Research / Normal).

   - Clicking a card requests the mode: the UI applies it locally AND
     dispatches jarvis:mode:change to the documented bridge.
   - The host can confirm/override by sending jarvis:mode:change back,
     which keeps the cards and the sphere synchronized.
   - Activation phrases ("combat mode", "exit deep research mode", ...)
     are matched case-insensitively with tolerant surrounding text, and
     are exposed for the composer and voice pipeline.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var cardCombat, cardResearch, backBtn, brandSub;

  /* Ordered patterns: "exit ..." phrases win over plain activation. */
  var PHRASES = [
    { re: /\b(?:exit|leave|quit|deactivate|turn\s+off|turn\s+exit|disable|cancel|stop|end)\b[^.!?;]*\bcombat\s+mode\b/, mode: 'normal' },
    { re: /\b(?:exit|leave|quit|deactivate|turn\s+off|disable|cancel|stop|end)\b[^.!?;]*\b(?:deep\s+)?research\s+mode\b/, mode: 'normal' },
    { re: /\b(?:normal|standard|default)\s+mode\b/, mode: 'normal' },
    { re: /\bcombat\s+mode\b/, mode: 'combat' },
    { re: /\b(?:deep\s+)?research\s+mode\b/, mode: 'deep-research' }
  ];

  /**
   * Case-insensitive mode phrase detection tolerant of surrounding text.
   * Returns 'combat' | 'deep-research' | 'normal' | null.
   */
  function matchModePhrase(text) {
    var t = String(text == null ? '' : text).toLowerCase().replace(/[!.,?;]+$/, '').trim();
    if (!t) return null;
    for (var i = 0; i < PHRASES.length; i++) {
      if (PHRASES[i].re.test(t)) return PHRASES[i].mode;
    }
    return null;
  }

  J.Modes = {
    /* exposed for the composer, voice pipeline and the test harness */
    matchModePhrase: matchModePhrase,

    init: function () {
      cardCombat = U.byId('modeCombat');
      cardResearch = U.byId('modeResearch');
      backBtn = U.byId('backNormal');
      brandSub = U.qs('.brand-sub');

      var self = this;
      if (cardCombat) cardCombat.addEventListener('click', function () { self.request('combat', { via: 'card' }); });
      if (cardResearch) cardResearch.addEventListener('click', function () { self.request('deep-research', { via: 'card' }); });
      if (backBtn) backBtn.addEventListener('click', function () { self.request('normal', { via: 'card' }); });

      /* Host-driven changes keep the UI synchronized. */
      J.Bridge.on(J.Bridge.EVENTS.MODE_CHANGE, function (payload) {
        if (!payload || typeof payload !== 'object') return;
        if (!J.State.isValidMode(payload.mode)) return;
        J.State.setMode(payload.mode, 'host');
      });

      J.bus.on('mode:changed', function (e) { self._sync(e.mode); });
      this._sync(J.State.mode);
    },

    /** Request a mode change (UI action). Sends jarvis:mode:change. */
    request: function (mode, opts) {
      opts = opts || {};
      if (!J.State.isValidMode(mode)) return { ok: false, error: 'Unknown mode.' };

      if (mode === J.State.mode) {
        if (opts.via === 'card' || opts.via === 'demo') {
          J.Toast.show('Already in ' + J.State.MODE_LABEL[mode] + '.', 'info');
        }
        return { ok: true, changed: false };
      }

      var previous = J.State.mode;
      J.State.setMode(mode, 'ui');
      J.Bridge.send(J.Bridge.EVENTS.MODE_CHANGE, {
        mode: mode,
        previous: previous,
        source: 'ui',
        via: opts.via || 'ui'
      });

      if (mode === 'normal') {
        J.Toast.show('Returned to Normal Mode.', 'info');
      } else {
        J.Toast.show(
          J.State.MODE_LABEL[mode] + ' requested. The JARVIS host confirms the switch in the integrated build.',
          'info'
        );
      }
      return { ok: true, changed: true };
    },

    _sync: function (mode) {
      if (cardCombat) {
        cardCombat.classList.toggle('is-active', mode === 'combat');
        cardCombat.setAttribute('aria-pressed', mode === 'combat' ? 'true' : 'false');
      }
      if (cardResearch) {
        cardResearch.classList.toggle('is-active', mode === 'deep-research');
        cardResearch.setAttribute('aria-pressed', mode === 'deep-research' ? 'true' : 'false');
      }
      if (backBtn) backBtn.hidden = mode === 'normal';
      if (brandSub) {
        brandSub.textContent = 'Neural Command Centre \u00B7 ' + (J.State.MODE_LABEL[mode] || mode);
      }
    }
  };
})();
