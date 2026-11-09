/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — statusbar.js
   Bottom status area: system readiness, current context, voice state,
   screen-share/split-screen honest placeholders, battery (real when the
   Chromium Battery API is available, honest placeholder otherwise).
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var sysDot, sysText, contextEl, voiceEl, battEl, shareVal, splitVal;
  var waves = [];

  var CONTEXT_TEXT = {
    ready: 'Listening for your command...',
    listening: 'Capturing your voice...',
    processing: 'Processing your request...',
    executing: 'Executing task...',
    waiting: 'Waiting for the JARVIS host...',
    completed: 'Task complete — standing by.',
    error: 'An error occurred — see console.'
  };

  function updateWaves(active) {
    waves.forEach(function (w) { w.classList.toggle('is-live', !!active); });
  }

  J.StatusBar = {
    init: function () {
      sysDot = U.byId('sbSysDot');
      sysText = U.byId('sbSysText');
      contextEl = U.byId('sbContext');
      voiceEl = U.byId('sbVoice');
      battEl = U.byId('sbBattVal');
      shareVal = U.byId('sbShareVal');
      splitVal = U.byId('sbSplitVal');
      waves = [U.byId('sbWaveL'), U.byId('sbWaveR')].filter(Boolean);

      var self = this;

      J.bus.on('state:changed', function (e) { self.onState(e.state); });
      J.bus.on('mode:changed', function () { self.onState(J.State.state); });
      J.bus.on('voice:changed', function (e) { self.onVoice(e.status); });
      J.bus.on('bridge:connected', function () {
        J.Toast.show('JARVIS host connected.', 'success');
      });

      /* Honest placeholders for host-provided features. */
      var shareBtn = U.byId('sbShareBtn');
      var splitBtn = U.byId('sbSplitBtn');
      if (shareBtn) {
        shareBtn.addEventListener('click', function () {
          J.Bridge.send(J.Bridge.EVENTS.SCREEN_SHARE, { requested: true, source: 'ui' });
          J.Toast.show('Screen sharing runs in the JARVIS host. No integration is connected in this demo.', 'warn');
        });
      }
      if (splitBtn) {
        splitBtn.addEventListener('click', function () {
          J.Toast.show('Split screen is a JARVIS host feature and is not available in standalone mode.', 'warn');
        });
      }

      this.initBattery();
      this.onState(J.State.state);
    },

    onState: function (state) {
      if (!sysDot) return;
      var modeSuffix = J.State.mode !== 'normal' ? '  ·  ' + J.State.MODE_LABEL[J.State.mode] : '';
      var dotClass = 'dot', text = 'All systems operational';
      if (state === 'error') { dotClass = 'dot is-error'; text = 'Error state detected'; }
      else if (state === 'waiting') { dotClass = 'dot is-warn'; text = 'Awaiting host response'; }
      else if (state === 'processing' || state === 'executing') { dotClass = 'dot is-warn'; text = 'Working...'; }
      sysDot.className = dotClass;
      sysText.textContent = text;
      contextEl.textContent = (CONTEXT_TEXT[state] || state) + modeSuffix;
    },

    onVoice: function (status) {
      if (!voiceEl) return;
      var map = {
        idle: 'Voice Standby',
        listening: 'Listening...',
        processing: 'Processing...',
        'permission-denied': 'Mic blocked',
        unsupported: 'Voice unsupported',
        stopped: 'Voice stopped'
      };
      voiceEl.textContent = map[status] || status;
      updateWaves(status === 'listening');
    },

    /* Real battery reading when the browser exposes it; otherwise an honest
       placeholder. No fabricated percentage is ever shown. */
    initBattery: function () {
      var self = this;
      if (!battEl) return;
      if (navigator.getBattery) {
        navigator.getBattery().then(function (b) {
          var render = function () {
            var pct = Math.round(b.level * 100);
            battEl.textContent = pct + '%' + (b.charging ? ' (charging)' : '');
          };
          render();
          ['levelchange', 'chargingchange'].forEach(function (evt) {
            b.addEventListener(evt, render);
          });
        }).catch(function () {
          battEl.textContent = '-- (no API)';
        });
      } else {
        battEl.textContent = '-- (no API)';
      }
    }
  };
})();
