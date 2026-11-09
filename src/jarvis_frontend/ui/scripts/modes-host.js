/* JARVIS immersive-mode host.
 * Keeps the Python runtime as the authority for active mode and forwards only
 * same-origin iframe events. UI messages never grant OS permissions or run tasks.
 */
(function (global) {
  'use strict';

  var root = document.getElementById('jarvis-mode-overlay');
  var frame = document.getElementById('jarvis-mode-frame');
  var exitButton = document.getElementById('jarvis-mode-exit');
  var activeMode = 'normal';
  var activationId = null;
  var actionBusy = false;
  var lastEventAt = 0;
  var voicePollTimer = null;
  var voicePollBusy = false;
  var lastVoiceSequence = 0;
  var voiceSessionId = null;
  var voicePollPrimed = false;

  function post(action, payload) {
    return fetch('/api/action', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({ action: action }, payload || {}))
    }).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok || !data || data.ok !== true) {
          throw new Error(data && data.error ? data.error : ('HTTP ' + response.status));
        }
        return data;
      });
    });
  }

  function voiceRequest(path, payload) {
    return fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
      body: JSON.stringify(payload || {})
    }).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok || !data || data.ok !== true) {
          throw new Error(data && data.error ? data.error : ('HTTP ' + response.status));
        }
        return data;
      });
    });
  }

  function toggleVoice(surface) {
    var mode = surface || activeMode || 'normal';
    voiceRequest('/api/voice/status', {}).then(function (status) {
      var active = status.active_session;
      if (active && active.session_id) {
        return voiceRequest('/api/voice/stop', { session_id: active.session_id });
      }
      return voiceRequest('/api/voice/start', { surface: mode });
    }).then(function (result) {
      if (result && result.session_id) voiceSessionId = result.session_id;
      pollVoiceStatus();
    }).catch(function (error) {
      if (global.JARVIS && typeof global.JARVIS.notify === 'function') {
        global.JARVIS.notify({ title: 'Voice unavailable', message: error.message || 'Could not start the microphone.', level: 'error' });
      }
    });
  }

  function sendVoiceState(payload) {
    if (!frame || !frame.contentWindow || root.hidden) return;
    try {
      frame.contentWindow.postMessage({
        source: 'jarvis-runtime',
        type: 'jarvis:voice-state',
        payload: payload || {}
      }, global.location.origin);
    } catch (_) { /* iframe may be navigating */ }
  }

  function scheduleVoicePoll(delay) {
    if (voicePollTimer) global.clearTimeout(voicePollTimer);
    voicePollTimer = global.setTimeout(pollVoiceStatus, delay || 600);
  }

  function pollVoiceStatus() {
    if (voicePollBusy) { scheduleVoicePoll(900); return; }
    voicePollBusy = true;
    voiceRequest('/api/voice/status', {}).then(function (data) {
      var session = data.active_session;
      var isActive = !!session;
      if (session) voiceSessionId = session.session_id;
      else voiceSessionId = null;
      sendVoiceState({
        active: isActive,
        session_id: session ? session.session_id : null,
        state: session ? session.state : 'IDLE',
        partial_transcript: session ? (session.partial_transcription || '') : '',
        mock: data.mock === true,
        providers: data.providers || {},
        active_mode: data.active_mode || activeMode
      });
      var result = data.last_result;
      var sequence = Number(data.last_sequence || (result && result.sequence) || 0);
      if (!voicePollPrimed) {
        lastVoiceSequence = sequence;
        voicePollPrimed = true;
      }
      if (result && sequence > lastVoiceSequence) {
        lastVoiceSequence = sequence;
        if (result.mode === activeMode) {
          sendVoiceState({
            active: isActive,
            session_id: session ? session.session_id : result.session_id,
            state: session ? session.state : 'IDLE',
            transcript: result.text || '',
            command: result.command || '',
            transcript_id: result.transcript_id,
            sequence: sequence,
            wake_word_detected: !!result.wake_word_detected,
            mode: result.mode,
            result: result.result || null
          });
        }
      }
    }).catch(function () {
      sendVoiceState({ active: false, state: 'ERROR', error: 'Voice status unavailable' });
    }).finally(function () {
      voicePollBusy = false;
      scheduleVoicePoll(650);
    });
  }

  function showNormal() {
    activeMode = 'normal';
    activationId = null;
    root.hidden = true;
    root.setAttribute('aria-hidden', 'true');
    // Unload the animation-heavy view when leaving it to release CPU/memory.
    if (frame.getAttribute('src') !== 'about:blank') frame.setAttribute('src', 'about:blank');
  }

  function sync(state) {
    if (!state || !root || !frame) return;
    var mode = state.activeMode;
    // The Python runtime is authoritative; mirror the state into the Normal Mode UI.
    if (global.JARVIS && global.JARVIS.Bridge && global.JARVIS.Bridge.EVENTS &&
        typeof global.JARVIS.Bridge.emitInbound === 'function') {
      var uiMode = mode === 'deep_research' ? 'deep-research' : (mode === 'combat' ? 'combat' : 'normal');
      global.JARVIS.Bridge.emitInbound(global.JARVIS.Bridge.EVENTS.MODE_CHANGE, { mode: uiMode, source: 'runtime' });
    }
    if (mode !== 'combat' && mode !== 'deep_research') {
      if (activeMode !== 'normal' || !root.hidden) showNormal();
      return;
    }
    var id = String(state.modeActivationId || mode);
    root.hidden = false;
    root.setAttribute('aria-hidden', 'false');
    if (activeMode === mode && activationId === id) return;

    activeMode = mode;
    activationId = id;
    var route = mode === 'combat' ? '/modes/combat/index.html' : '/modes/research/index.html';
    var query = String(state.modeQuery || '').slice(0, 2000);
    var params = new URLSearchParams();
    params.set('embedded', '1');
    if (query) params.set('q', query);
    frame.src = route + '?' + params.toString();
  }

  function exitMode() {
    if (actionBusy) return;
    actionBusy = true;
    post('exit_mode', {}).then(function (data) {
      sync(data.state || { activeMode: 'normal' });
    }).catch(function (error) {
      console.error('[JARVIS_MODE_HOST] Could not exit mode:', error);
      if (global.JARVIS && typeof global.JARVIS.notify === 'function') {
        global.JARVIS.notify({ title: 'Mode switch failed', message: error.message || 'Could not return to Normal Mode.', level: 'error' });
      }
    }).finally(function () { actionBusy = false; });
  }

  function validSourceForMode(source, mode) {
    return (mode === 'combat' && source === 'jarvis-combat-ui') ||
      (mode === 'deep_research' && source === 'jarvis-deep-research-ui');
  }

  function onMessage(event) {
    if (event.origin !== global.location.origin || !frame || event.source !== frame.contentWindow) return;
    var data = event.data;
    if (!data || typeof data !== 'object' || !validSourceForMode(data.source, activeMode)) return;
    var envelope = data.envelope && typeof data.envelope === 'object' ? data.envelope : data;
    var type = typeof envelope.type === 'string' ? envelope.type.slice(0, 100) : '';
    var payload = envelope.payload && typeof envelope.payload === 'object' && !Array.isArray(envelope.payload) ? envelope.payload : {};
    if (!type) return;
    if (type === 'combat:mode-exit-request' || type === 'ui:mode:exit') { exitMode(); return; }
    if (type === 'jarvis:voice-toggle') { toggleVoice(activeMode); return; }

    // Throttle a misbehaving child without dropping ordinary user interactions.
    var now = Date.now();
    if (now - lastEventAt < 25) return;
    lastEventAt = now;
    post('mode_event', { mode: activeMode, event_type: type, payload: payload }).then(function (data) {
      if (data.state) sync(data.state);
    }).catch(function (error) {
      console.warn('[JARVIS_MODE_HOST] Mode event was not accepted:', error.message || error);
    });
  }

  function activate(mode) {
    if (actionBusy || (mode !== 'combat' && mode !== 'deep_research')) return;
    actionBusy = true;
    post('activate_mode', { mode: mode }).then(function (data) {
      sync(data.state || {});
    }).catch(function (error) {
      console.error('[JARVIS_MODE_HOST] Could not activate mode:', error);
      if (global.JARVIS && typeof global.JARVIS.notify === 'function') {
        global.JARVIS.notify({ title: 'Mode activation failed', message: error.message || 'The JARVIS runtime did not accept the mode.', level: 'error' });
      }
    }).finally(function () { actionBusy = false; });
  }

  document.addEventListener('click', function (event) {
    var button = event.target && event.target.closest ? event.target.closest('[data-mode-launch]') : null;
    if (button) {
      event.preventDefault();
      activate(button.getAttribute('data-mode-launch'));
    }
  });
  if (exitButton) exitButton.addEventListener('click', exitMode);
  global.addEventListener('message', onMessage);
  global.addEventListener('keydown', function (event) {
    // Host can catch Escape only while focused itself; child pages also have the
    // explicit persistent RETURN TO NORMAL control for reliable keyboard-free exit.
    if (event.key === 'Escape' && !root.hidden && event.target === document.body) exitMode();
  });

  global.JARVIS_MODE_HOST = Object.freeze({
    sync: sync,
    activate: activate,
    exit: exitMode,
    current: function () { return activeMode; }
  });
  fetch('/api/state', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; })
    .then(function (state) { if (state) sync(state); }).catch(function () {});
  scheduleVoicePoll(200);
})(window);
