/* JARVIS immersive-mode host.
 * Keeps the Python runtime as the authority for active mode and forwards only
 * same-origin iframe events. UI messages never grant OS permissions or run tasks.
 */
(function (global) {
  'use strict';

  var root = document.getElementById('jarvis-mode-overlay');
  var frame = document.getElementById('jarvis-mode-frame');
  var exitButton = document.getElementById('jarvis-mode-exit');
  var voiceToggle = document.getElementById('jarvis-mode-voice-toggle');
  var activeMode = 'normal';
  var activationId = null;
  var actionBusy = false;
  var lastEventAt = 0;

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
    if (voiceToggle) voiceToggle.hidden = state.mic !== true;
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
  if (voiceToggle) voiceToggle.addEventListener('click', function () {
    // The parent dashboard owns the actual microphone stream. Calling its
    // public control stops capture/recognition rather than only changing a badge.
    if (global.JARVIS && typeof global.JARVIS.setMic === 'function') {
      global.JARVIS.setMic(false);
    } else {
      post('mic', { active: false }).catch(function () {});
      voiceToggle.hidden = true;
    }
  });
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
})(window);
