/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — voice.js
   Unified Voice Session Controller integration (Stage 0.2.1).

   All microphone buttons (navMic, composerMic, sbMic, Voice Panel)
   route through the Voice Session Controller API.

   Browser SpeechRecognition is NOT used for microphone capture.
   The Voice Session Controller handles real WASAPI capture + Vosk STT + Piper TTS.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  // Voice Session Controller state
  var vsStatus = 'idle';  // IDLE, ARMING, LISTENING, TRANSCRIBING, PROCESSING, READY, SPEAKING, CANCELLING, COMPLETED, ERROR
  var vsSessionId = null;
  var vsTranscription = '';
  var vsResponse = '';
  var vsError = null;
  var vsMock = true;
  var vsAudioLevel = 0;
  var vsSelectedDevice = 'default';
  var vsSttEngine = 'mock';
  var vsTtsEngine = 'mock';
  var lastSeenTranscriptSequence = 0;
  var voicePollPrimed = false;
  var voicePollTimer = null;
  var voicePollInFlight = false;

  var buttons = {};   /* navMic, composerMic, sbMic, voiceStartBtn, voiceCancelBtn, voiceStopBtn, voiceDeviceSelect, voiceRefreshDevices */
  var labelEl, inputEl;
  var voicePanelEls = {};

  function setVsStatus(next) {
    if (vsStatus === next) return;
    vsStatus = next;
    J.bus.emit('voice:changed', { status: vsStatus, source: 'session', sessionId: vsSessionId });
    J.Bridge.send(J.Bridge.EVENTS.VOICE_STATE, { state: vsStatus, source: 'session', sessionId: vsSessionId });
    syncUI();
  }

  function labelFor() {
    if (vsStatus !== 'idle' && vsStatus !== 'completed') {
      switch (vsStatus) {
        case 'arming': return 'Arming...';
        case 'listening': return 'Listening...';
        case 'transcribing': return 'Transcribing...';
        case 'processing': return 'Processing...';
        case 'ready': return 'Ready';
        case 'speaking': return 'Speaking...';
        case 'cancelling': return 'Cancelling...';
        case 'completed': return 'Completed';
        case 'error': return 'Error';
        default: return 'Voice Session';
      }
    }
    return 'Voice Standby';
  }

  // Wake-word interpretation lives in the Python runtime. This module only
  // renders the authoritative transcript/session state from /api/voice/status.

  function syncUI() {
    var vsActive = vsStatus !== 'idle' && vsStatus !== 'completed';

    // All microphone buttons (navMic, composerMic, sbMic) now use the same state
    ['navMic', 'composerMic', 'sbMic'].forEach(function (id) {
      var b = buttons[id];
      if (!b) return;
      var isListening = vsStatus === 'listening';
      b.classList.toggle('is-listening', vsStatus === 'listening');
      b.classList.toggle('is-disabled', !vsStatus || vsStatus === 'idle' ? false : vsStatus === 'completed');
      b.title = vsStatus === 'listening' ? 'Stop recording'
        : vsStatus === 'idle' ? 'Voice standby — click to start voice session'
        : vsStatus === 'completed' ? 'Voice session completed'
        : vsStatus === 'error' ? 'Error — click to retry'
        : 'Voice session active';
    });

    // Voice Session Controller buttons
    if (buttons.voiceStartBtn) {
      var canStart = ['idle', 'completed', 'error'].indexOf(vsStatus) >= 0;
      buttons.voiceStartBtn.hidden = !canStart;
      buttons.voiceStartBtn.disabled = !canStart;
    }
    if (buttons.voiceStopBtn) {
      var isListening = vsStatus === 'listening';
      buttons.voiceStopBtn.hidden = !isListening;
      buttons.voiceStopBtn.disabled = !isListening;
    }
    if (buttons.voiceCancelBtn) {
      var isActive = vsStatus !== 'idle' && vsStatus !== 'completed' && vsStatus !== 'error';
      buttons.voiceCancelBtn.hidden = !isActive;
      buttons.voiceCancelBtn.disabled = !isActive;
    }
    if (buttons.voiceDeviceSelect) {
      buttons.voiceDeviceSelect.disabled = vsStatus !== 'idle';
    }
    if (buttons.voiceRefreshDevices) {
      buttons.voiceRefreshDevices.disabled = vsStatus !== 'idle';
    }

    // Voice session badge in topbar
    var badge = U.byId('voiceSessionBadge');
    if (badge) {
      badge.hidden = vsStatus === 'idle' || vsStatus === 'completed';
      badge.textContent = vsStatus.toUpperCase();
      badge.className = 'voice-session-badge ' + vsStatus.toLowerCase();
    }

    // Voice session panel
    if (voicePanelEls.stateValue) voicePanelEls.stateValue.textContent = vsStatus.toUpperCase();
    if (voicePanelEls.sessionId) voicePanelEls.sessionId.textContent = vsSessionId || '—';
    if (voicePanelEls.transcription) voicePanelEls.transcription.textContent = vsTranscription || '—';
    if (voicePanelEls.response) voicePanelEls.response.textContent = vsResponse || '—';
    if (voicePanelEls.error) {
      voicePanelEls.error.textContent = vsError || '—';
      voicePanelEls.error.className = 'voice-state-value voice-error' + (vsError ? ' has-error' : '');
    }
    if (voicePanelEls.audioLevel) {
      voicePanelEls.audioLevel.textContent = vsAudioLevel > 0 ? (vsAudioLevel + ' dB') : '—';
    }
    if (voicePanelEls.sttEngine) {
      voicePanelEls.sttEngine.textContent = vsSttEngine.toUpperCase();
    }
    if (voicePanelEls.ttsEngine) {
      voicePanelEls.ttsEngine.textContent = vsTtsEngine.toUpperCase();
    }

    // Label and input
    if (labelEl) labelEl.textContent = labelFor();
    if (inputEl) inputEl.classList.toggle('is-listening', vsStatus === 'listening');
  }

  function labelFor() {
    if (vsStatus !== 'idle' && vsStatus !== 'completed') {
      switch (vsStatus) {
        case 'arming': return 'Arming...';
        case 'listening': return 'Listening...';
        case 'transcribing': return 'Transcribing...';
        case 'processing': return 'Processing...';
        case 'ready': return 'Ready';
        case 'speaking': return 'Speaking...';
        case 'cancelling': return 'Cancelling...';
        case 'completed': return 'Completed';
        case 'error': return 'Error';
        default: return 'Voice Session';
      }
    }
    return 'Voice Standby';
  }

  // Voice Session Controller API calls
  function apiVoiceStart(surface) {
    return fetch('/api/voice/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
      body: JSON.stringify({
        surface: surface || 'normal',
        device_id: vsSelectedDevice !== 'default' ? vsSelectedDevice : undefined
      })
    }).then(function (r) { return r.json(); });
  }

  function apiVoiceCancel(sessionId) {
    return fetch('/api/voice/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
      body: JSON.stringify({ session_id: sessionId })
    }).then(function (r) { return r.json(); });
  }

  function apiVoiceStop(sessionId) {
    return fetch('/api/voice/stop', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
      body: JSON.stringify({ session_id: sessionId })
    }).then(function (r) { return r.json(); });
  }

  function apiVoiceStatus() {
    return fetch('/api/voice/status', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
      body: JSON.stringify({})
    }).then(function (r) { return r.json(); });
  }

  function apiVoiceDevices() {
    return fetch('/api/voice/devices', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
      body: JSON.stringify({})
    }).then(function (r) { return r.json(); });
  }

  function loadVoiceDevices() {
    apiVoiceDevices().then(function (data) {
      if (data && data.ok && data.devices) {
        var select = voicePanelEls.deviceSelect;
        if (!select) return;
        var currentValue = select.value;
        select.innerHTML = '';
        data.devices.forEach(function (device) {
          var option = document.createElement('option');
          option.value = device.id;
          option.textContent = device.name + (device.is_default ? ' (Default)' : '');
          select.appendChild(option);
        });
        if ([...select.options].some(opt => opt.value === currentValue)) {
          select.value = currentValue;
        }
      }
    }).catch(function () {
      // Ignore errors
    });
  }

  function scheduleVoicePoll(delay) {
    if (voicePollTimer) clearTimeout(voicePollTimer);
    voicePollTimer = setTimeout(pollVoiceStatus, delay || 650);
  }

  function pollVoiceStatus() {
    if (voicePollInFlight) { scheduleVoicePoll(800); return; }
    voicePollInFlight = true;
    apiVoiceStatus().then(function (data) {
      if (!data || !data.ok) throw new Error(data && data.error ? data.error : 'Voice status unavailable');
      var s = data.active_session;
      if (s) {
        vsSessionId = s.session_id;
        setVsStatus(String(s.state || 'LISTENING').toLowerCase());
        vsTranscription = s.partial_transcription || s.transcription || vsTranscription;
        vsError = s.error || null;
      } else {
        vsSessionId = null;
        if (['listening', 'arming', 'transcribing', 'processing', 'speaking', 'cancelling'].indexOf(vsStatus) >= 0) {
          setVsStatus('idle');
        }
      }
      vsMock = data.mock === true;
      if (data.providers) {
        vsSttEngine = data.providers.stt || 'unavailable';
        vsTtsEngine = data.providers.tts || 'unavailable';
      }
      if (typeof data.partial_transcript === 'string' && data.partial_transcript) {
        vsTranscription = data.partial_transcript;
      }
      var transcriptSequence = Number(data.last_sequence || (data.last_result && data.last_result.sequence) || 0);
      if (!voicePollPrimed) {
        lastSeenTranscriptSequence = transcriptSequence;
        voicePollPrimed = true;
      } else if (data.last_result && transcriptSequence > lastSeenTranscriptSequence) {
        lastSeenTranscriptSequence = transcriptSequence;
        vsTranscription = data.last_result.text || vsTranscription;
        // The runtime has already consumed and routed this transcript. Never
        // submit it again from the browser; that would execute commands twice.
        J.bus.emit('voice:transcript-display', data.last_result);
      }
      vsAudioLevel = s && String(s.state).toLowerCase() === 'listening' ? Number(data.audio_level || 0) : 0;
      syncUI();
    }).catch(function (err) {
      vsError = err && err.message ? err.message : 'Voice status unavailable';
      if (vsStatus !== 'idle') setVsStatus('error');
      syncUI();
    }).finally(function () {
      voicePollInFlight = false;
      scheduleVoicePoll(700);
    });
  }

  J.Voice = {
    init: function () {
      buttons.navMic = U.byId('navMic');
      buttons.composerMic = U.byId('composerMic');
      buttons.sbMic = U.byId('sbMic');
      buttons.voiceStartBtn = U.byId('voiceStartBtn');
      buttons.voiceCancelBtn = U.byId('voiceCancelBtn');
      buttons.voiceStopBtn = U.byId('voiceStopBtn');
      buttons.voiceDeviceSelect = U.byId('voiceDeviceSelect');
      buttons.voiceRefreshDevices = U.byId('voiceRefreshDevices');
      labelEl = U.byId('navMicLabel');
      inputEl = U.byId('composerInput');

      voicePanelEls.stateValue = U.byId('voiceStateValue');
      voicePanelEls.sessionId = U.byId('voiceSessionId');
      voicePanelEls.transcription = U.byId('voiceTranscription');
      voicePanelEls.response = U.byId('voiceResponse');
      voicePanelEls.error = U.byId('voiceError');
      voicePanelEls.audioLevel = U.byId('voiceAudioLevel');
      voicePanelEls.deviceSelect = U.byId('voiceDeviceSelect');
      voicePanelEls.refreshDevices = U.byId('voiceRefreshDevices');
      voicePanelEls.sttEngine = U.byId('voiceSttEngine');
      voicePanelEls.ttsEngine = U.byId('voiceTtsEngine');

      var self = this;
      // All microphone buttons use the Voice Session Controller
      ['navMic', 'composerMic', 'sbMic', 'voiceStartBtn'].forEach(function (k) {
        var b = buttons[k];
        if (!b) return;
        b.addEventListener('click', function () { self.toggle(); });
      });
      if (buttons.voiceCancelBtn) {
        buttons.voiceCancelBtn.addEventListener('click', function () { self.cancelVoiceSession(); });
      }
      if (buttons.voiceStopBtn) {
        buttons.voiceStopBtn.addEventListener('click', function () { self.stopVoiceSession(); });
      }
      if (buttons.voiceDeviceSelect) {
        buttons.voiceDeviceSelect.addEventListener('change', function () { vsSelectedDevice = buttons.voiceDeviceSelect.value; });
      }
      if (buttons.voiceRefreshDevices) {
        buttons.voiceRefreshDevices.addEventListener('click', function () { loadVoiceDevices(); });
      }

      J.bus.on('state:changed', function (e) {
        // No browser SR state to sync
      });

      // Voice transcripts are interpreted once by the Python runtime. This
      // surface only displays them; it must never submit the same transcript
      // back into the command pipeline.
      J.bus.on('voice:transcript-display', function (payload) {
        if (payload && payload.text) {
          vsTranscription = String(payload.text);
          syncUI();
        }
      });

      // Load devices and continuously mirror sessions started from any surface.
      loadVoiceDevices();
      syncUI();
      scheduleVoicePoll(100);
    },

    isSupported: function () { return true; }, // Runtime reports actual device/provider availability
    status: function () { return vsStatus; },
    vsStatus: function () { return vsStatus; },

    // Legacy toggle removed - all mics use Voice Session Controller
    toggle: function () {
      if (vsStatus === 'idle' || vsStatus === 'completed' || vsStatus === 'error') {
        this.startVoiceSession();
      } else if (vsStatus === 'listening') {
        this.stopVoiceSession();
      } else {
        this.cancelVoiceSession();
      }
    },

    startVoiceSession: function () {
      var self = this;
      var btn = buttons.voiceStartBtn;
      if (btn) { btn.disabled = true; btn.textContent = 'Starting...'; }

      vsSessionId = null;
      vsTranscription = '';
      vsResponse = '';
      vsError = null;
      setVsStatus('arming');
      syncUI();

      apiVoiceStart('normal').then(function (data) {
        if (data && data.ok) {
          vsSessionId = data.session_id;
          vsTranscription = data.transcription || '';
          vsResponse = data.response || '';
          vsError = data.error || null;
          vsMock = data.mock === true;
          if (data.providers) {
            vsSttEngine = data.providers.stt || 'mock';
            vsTtsEngine = data.providers.tts || 'mock';
          } else {
            vsSttEngine = data.stt_engine || 'mock';
            vsTtsEngine = data.tts_engine || 'mock';
          }

          if (data.state) {
            setVsStatus(data.state.toLowerCase());
          }

          if (vsError) {
            J.Toast.show('Voice session failed: ' + vsError, 'error');
          } else if (vsStatus === 'listening') {
            var engineInfo = vsMock ? '(mock)' : '(real: ' + vsSttEngine + '/' + vsTtsEngine + ')';
            J.Toast.show('Voice session started ' + engineInfo + ' - Speak now', 'info');
          }

          pollVoiceStatus();
        } else {
          vsError = data && data.error ? data.error : 'unknown';
          setVsStatus('error');
          J.Toast.show('Voice session failed: ' + vsError, 'error');
        }
        syncUI();
        var btn = buttons.voiceStartBtn;
        if (btn) { btn.disabled = false; btn.innerHTML = '<svg class="icon"><use href="#i-mic"></use></svg> Start Session'; }
      }).catch(function (err) {
        vsError = err.message || 'unknown error';
        setVsStatus('error');
        J.Toast.show('Voice session error: ' + vsError, 'error');
        var btn = buttons.voiceStartBtn;
        if (btn) { btn.disabled = false; btn.innerHTML = '<svg class="icon"><use href="#i-mic"></use></svg> Start Session'; }
        syncUI();
      });
    },

    cancelVoiceSession: function () {
      if (!vsSessionId) return;
      var btn = buttons.voiceCancelBtn;
      if (btn) { btn.disabled = true; btn.textContent = 'Cancelling...'; }

      setVsStatus('cancelling');
      syncUI();

      apiVoiceCancel(vsSessionId).then(function (data) {
        if (data && data.ok) {
          J.Toast.show('Voice session cancelled', 'info');
        } else {
          J.Toast.show('Cancel failed: ' + (data && data.error ? data.error : 'unknown'), 'error');
        }
        vsSessionId = null;
        vsTranscription = '';
        vsResponse = '';
        vsError = null;
        setVsStatus('idle');
        syncUI();
        var btn = buttons.voiceCancelBtn;
        if (btn) { btn.disabled = false; btn.innerHTML = '<svg class="icon"><use href="#i-x"></use></svg> Cancel'; }
      }).catch(function (err) {
        J.Toast.show('Cancel error: ' + err.message, 'error');
        var btn = buttons.voiceCancelBtn;
        if (btn) { btn.disabled = false; btn.innerHTML = '<svg class="icon"><use href="#i-x"></use></svg> Cancel'; }
        syncUI();
      });
    },

    stopVoiceSession: function () {
      if (!vsSessionId) return;
      var btn = buttons.voiceStopBtn;
      if (btn) { btn.disabled = true; btn.textContent = 'Stopping...'; }

      setVsStatus('processing');
      syncUI();

      apiVoiceStop(vsSessionId).then(function (data) {
        if (data && data.ok) {
          vsSessionId = data.session_id;
          vsTranscription = data.transcription || '';
          vsResponse = data.response || '';
          vsError = data.error || null;
          vsMock = data.mock === true;
          if (data.providers) {
            vsSttEngine = data.providers.stt || 'mock';
            vsTtsEngine = data.providers.tts || 'mock';
          } else {
            vsSttEngine = data.stt_engine || 'mock';
            vsTtsEngine = data.tts_engine || 'mock';
          }

          if (vsError) {
            J.Toast.show('Voice session failed: ' + vsError, 'error');
            setVsStatus('error');
          } else {
            var engineInfo = vsMock ? '(mock)' : '(real: ' + vsSttEngine + '/' + vsTtsEngine + ')';
            J.Toast.show('Voice session completed ' + engineInfo, 'info');
            setVsStatus('completed');
          }
          vsSessionId = null;
          syncUI();
          var btn = buttons.voiceStopBtn;
          if (btn) { btn.disabled = false; btn.innerHTML = '<svg class="icon"><use href="#i-x"></use></svg> Cancel'; }
        } else {
          vsError = data && data.error ? data.error : 'unknown';
          setVsStatus('error');
          J.Toast.show('Voice session failed: ' + vsError, 'error');
          syncUI();
          var btn = buttons.voiceStopBtn;
          if (btn) { btn.disabled = false; btn.innerHTML = '<svg class="icon"><use href="#i-x"></use></svg> Cancel'; }
        }
      }).catch(function (err) {
        vsError = err.message || 'unknown error';
        setVsStatus('error');
        J.Toast.show('Voice session error: ' + vsError, 'error');
        var btn = buttons.voiceStopBtn;
        if (btn) { btn.disabled = false; btn.innerHTML = '<svg class="icon"><use href="#i-x"></use></svg> Cancel'; }
        syncUI();
      });
    },
  };

  void 0;
})();
