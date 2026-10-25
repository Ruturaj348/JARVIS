/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — voice.js
   Microphone / speech-recognition states. Recognition runs ONLY behind an
   explicit user click, only in browsers that support it, and never listens
   silently. All six documented states are handled:
     idle | listening | processing | permission-denied | unsupported | stopped

   Transcripts are dispatched to the host as jarvis:voice:transcript and
   pushed through the same message pipeline as typed text. The Normal Mode
   UI does NOT claim to implement wake-word detection — that belongs to the
   JARVIS host microphone subsystem.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var SUPPORTED = typeof SR === 'function';

  var status = 'idle';
  var rec = null;
  var wantStop = false;
  var buttons = {};   /* navMic, composerMic, sbMic */
  var labelEl, inputEl;

  function setStatus(next) {
    if (status === next) return;
    status = next;
    J.bus.emit('voice:changed', { status: status });
    J.Bridge.send(J.Bridge.EVENTS.VOICE_STATE, { state: status });
    syncUI();
  }

  function labelFor() {
    switch (status) {
      case 'listening': return 'Listening...';
      case 'processing': return 'Processing...';
      case 'permission-denied': return 'Mic blocked';
      case 'unsupported': return 'Voice unsupported';
      case 'stopped': return 'Voice stopped';
      default: return 'Voice Standby';
    }
  }

  function syncUI() {
    var listening = status === 'listening';
    ['navMic', 'composerMic', 'sbMic'].forEach(function (id) {
      var b = buttons[id];
      if (!b) return;
      b.classList.toggle('is-listening', listening);
      b.classList.toggle('is-denied', status === 'permission-denied');
      b.classList.toggle('is-unsupported', status === 'unsupported');
      b.title = listening ? 'Stop voice input'
        : status === 'unsupported' ? 'Speech recognition is not available in this browser'
        : status === 'permission-denied' ? 'Microphone permission was denied — allow it in the browser to use voice'
        : 'Voice standby — click to start voice input';
    });
    if (labelEl) labelEl.textContent = labelFor();
    if (inputEl) inputEl.classList.toggle('is-listening', listening);
  }

  function ensureRec() {
    if (rec) return rec;
    rec = new SR();
    rec.lang = (navigator.language && navigator.language.indexOf('en') === 0)
      ? navigator.language : 'en-US';
    rec.continuous = false;
    rec.interimResults = true;
    rec.maxAlternatives = 1;

    rec.onstart = function () { setStatus('listening'); };
    rec.onaudiostart = function () { /* mic live */ };

    rec.onresult = function (e) {
      var interim = '';
      var finalText = '';
      for (var i = e.resultIndex; i < e.results.length; i++) {
        var r = e.results[i];
        if (r.isFinal) finalText += r[0].transcript;
        else interim += r[0].transcript;
      }
      if (inputEl) {
        inputEl.value = (finalText || interim).trim();
        inputEl.classList.add('is-listening');
      }
      if (finalText.trim()) {
        var text = finalText.trim();
        J.Bridge.send(J.Bridge.EVENTS.VOICE_TRANSCRIPT, {
          text: text, final: true, confidence: e.results[e.results.length - 1][0].confidence, source: 'browser-sr'
        });
        setStatus('processing');
        J.Pipeline.submit(text, 'voice');
      }
    };

    rec.onerror = function (e) {
      switch (e && e.error) {
        case 'not-allowed':
        case 'service-not-allowed':
          setStatus('permission-denied');
          J.Toast.show('Microphone permission denied. Voice input stays off until you allow it in the browser.', 'error');
          break;
        case 'no-speech':
          setStatus('stopped');
          J.Toast.show('No speech detected. Click the microphone to try again.', 'warn');
          break;
        case 'audio-capture':
          setStatus('stopped');
          J.Toast.show('No microphone was found on this device.', 'error');
          break;
        case 'network':
          setStatus('stopped');
          J.Toast.show('Speech recognition needs an internet connection.', 'error');
          break;
        default:
          setStatus('stopped');
          J.Toast.show('Voice input error: ' + (e && e.error ? e.error : 'unknown') + '.', 'error');
      }
    };

    rec.onend = function () {
      if (status === 'listening') setStatus('stopped');
      if (inputEl) inputEl.classList.remove('is-listening');
    };
    return rec;
  }

  J.Voice = {
    init: function () {
      buttons.navMic = U.byId('navMic');
      buttons.composerMic = U.byId('composerMic');
      buttons.sbMic = U.byId('sbMic');
      labelEl = U.byId('navMicLabel');
      inputEl = U.byId('composerInput');

      var self = this;
      Object.keys(buttons).forEach(function (k) {
        var b = buttons[k];
        if (!b) return;
        b.addEventListener('click', function () { self.toggle(); });
      });

      if (!SUPPORTED) {
        status = 'unsupported';
        /* Buttons stay visible but honest: disabled look + explanatory title. */
        Object.keys(buttons).forEach(function (k) {
          var b = buttons[k];
          if (b) b.classList.add('is-unsupported');
        });
      }

      J.bus.on('state:changed', function (e) {
        /* Host may drive processing state; mirror it while recognition runs. */
        if (e.state === 'processing' && status === 'listening') setStatus('processing');
      });

      syncUI();

      /* Host can push transcripts from its own speech pipeline. */
      J.Bridge.on(J.Bridge.EVENTS.VOICE_TRANSCRIPT, function (payload) {
        if (!payload || typeof payload !== 'object') return;
        if (typeof payload.text !== 'string' || !payload.text.trim()) return;
        if (payload.source === 'browser-sr') return; /* our own echo guard */
        J.Pipeline.submit(payload.text, 'voice-host');
      });
    },

    isSupported: function () { return SUPPORTED; },
    status: function () { return status; },

    toggle: function () {
      if (!SUPPORTED) {
        J.Toast.show('Speech recognition is not supported in this browser. Edge or Chrome on Windows support it.', 'warn');
        return;
      }
      if (status === 'listening') {
        wantStop = true;
        try { rec.stop(); } catch (e) { /* ignore */ }
        return;
      }
      if (status === 'permission-denied') {
        J.Toast.show('Microphone access was denied. Allow the microphone for this app, then click again.', 'error');
        return;
      }
      wantStop = false;
      try {
        ensureRec().start();
        /* 'listening' is set by onstart; if permission prompt hangs, state
           stays idle — honest, no fake listening indicator. */
      } catch (e) {
        setStatus('stopped');
        J.Toast.show('Could not start voice input: ' + (e && e.message ? e.message : 'unknown error'), 'error');
      }
    }
  };

  void wantStop;
})();
