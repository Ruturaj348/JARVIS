/* ============================================================
   JARVIS Sidebar Bridge — connects window.JARVIS_SIDEBAR to the
   existing JARVIS runtime (JARVIS_BRIDGE) and its /api/state.

   Design rules:
   - The sidebar never fakes data. If the AI backend is not
     connected, the honest system notice is shown by the sidebar
     itself (no onMessageSubmit fabricated answers).
   - Microphone is reported as unavailable until a real voice
     subsystem exists. Typed chat remains the functional input.
   - Tasks, memory and tools come from the real runtime snapshot.
   - Status comes from the actual Core lifecycle and capabilities.
   - The host page (index.html) calls JARVIS_SIDEBAR_BRIDGE.init()
     once, after the runtime bridge is ready.

   Load order in index.html:
     state.js -> sidebar.js -> integration-api.js
     -> (existing JARVIS_BRIDGE definition) -> sidebar-bridge.js
   ============================================================ */
(function (global) {
  'use strict';

  var STATUS_POLL_MS = 2000;

  var SB = global.JARVIS_SIDEBAR;
  var initialized = false;
  var submitSeq = 0;          /* guards against stale responses */
  var subscribed = [];        /* unsubscribe callbacks */
  var statusTimer = null;
  var activeTasksJson = '[]';
  var lastQuickActionsJson = '[]';
  var lastStatusJson = '';
  /* In-flight open/close request; declared or the strict-mode read below
     throws and the × button never reaches the runtime. */
  var pendingRequest = null;
  var bridgeReady = false;

  /* ---------------- runtime helpers ---------------- */

  function bridge() { return global.JARVIS_BRIDGE; }

  function runtimeOnline() {
    var b = bridge();
    return !!(b && typeof b.isOnline === 'function' && b.isOnline());
  }

  function latestState() {
    var b = bridge();
    return (b && b.lastState) ? b.lastState : {};
  }

  function logSyncError(err) {
    console.warn('[JARVIS_SIDEBAR_BRIDGE]', err);
  }

  /* ---------------- honest chat wiring ---------------- */

  function onMessageSubmit(msg) {
    var token = ++submitSeq;
    SB.beginAssistantTurn({ label: 'Connecting to JARVIS…' });

    var request;
    try {
      var b = bridge();
      if (!b || typeof b.command !== 'function') {
        throw new Error('JARVIS runtime bridge is not available');
      }
      request = b.command('send_message', { text: msg.text });
      if (!request || typeof request.then !== 'function') {
        return Promise.reject(new TypeError('runtime returned a non-promise result'));
      }
    } catch (err) {
      SB.endAssistantTurn();
      SB.addMessage({
        role: 'system',
        level: 'error',
        text: 'JARVIS runtime is not reachable: ' +
          String(err && err.message ? err.message : err)
      });
      return Promise.resolve();
    }

    return request.then(function (result) {
      if (token !== submitSeq) return;   /* newer submission superseded this one */
      SB.endAssistantTurn();
      var text = (result && typeof result.text === 'string' && result.text.trim())
        ? result.text
        : 'No response was produced by the JARVIS runtime.';
      SB.addMessage({ role: 'assistant', text: text });
    }).catch(function (err) {
      if (token !== submitSeq) return;
      SB.endAssistantTurn();
      SB.addMessage({
        role: 'system',
        level: 'error',
        text: 'Unable to reach the JARVIS runtime: ' +
          String(err && err.message ? err.message : err)
      });
    });
  }

  /**
   * Cancel: stop the local wait only. There is no real backend turn to
   * cancel yet, so this never claims a backend cancellation happened.
   */
  function onCancelRequest() {
    submitSeq++;               /* invalidate any in-flight submit handling */
    SB.endAssistantTurn();
    SB.addMessage({
      role: 'system',
      level: 'info',
      text: 'Response wait cancelled. No JARVIS turn was in progress.'
    });
  }

  /* ---------------- shared microphone session (backend is authoritative) ---------------- */

  var sidebarVoiceActive = false;
  var sidebarVoiceSessionId = null;
  var sidebarOwnsVoiceSession = false;
  var voicePollTimer = null;
  var voicePollBusy = false;
  var lastVoiceSequence = 0;
  var voiceStatusPrimed = false;

  function voiceAvailable() {
    var st = latestState();
    var caps = st && st.capabilities;
    return !!(caps && caps.voice_capture === true);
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

  function scheduleSidebarVoicePoll(delay) {
    if (voicePollTimer) global.clearTimeout(voicePollTimer);
    voicePollTimer = global.setTimeout(pollSidebarVoiceStatus, delay || 600);
  }

  function pollSidebarVoiceStatus() {
    if (voicePollBusy || !initialized) {
      scheduleSidebarVoicePoll(900);
      return;
    }
    voicePollBusy = true;
    voiceRequest('/api/voice/status', {}).then(function (data) {
      var session = data.active_session;
      if (session) {
        sidebarVoiceActive = true;
        sidebarVoiceSessionId = session.session_id;
        SB.setMicrophoneState('listening', 'Shared microphone is listening (' + (session.surface || 'JARVIS') + ')');
      } else {
        sidebarVoiceActive = false;
        sidebarVoiceSessionId = null;
        sidebarOwnsVoiceSession = false;
        if (voiceAvailable()) SB.setMicrophoneState('ready', 'Click to start the shared JARVIS microphone');
        else SB.setMicrophoneState('unavailable', 'Real voice input is unavailable; check Windows microphone and Vosk configuration');
      }

      var result = data.last_result;
      var sequence = Number(data.last_sequence || (result && result.sequence) || 0);
      if (!voiceStatusPrimed) {
        lastVoiceSequence = sequence;
        voiceStatusPrimed = true;
      } else if (result && sequence > lastVoiceSequence && result.text) {
        lastVoiceSequence = sequence;
        SB.addMessage({ role: 'user', text: String(result.text) });
        if (result.wake_word_detected && !result.command) {
          SB.addMessage({ role: 'assistant', text: 'Yes, I am listening.' });
        } else if (result.command && result.mode === 'normal' && result.result && result.result.reason === 'no_ai_backend') {
          SB.addMessage({ role: 'assistant', text: result.result.text || 'Your voice command was received, but the Stage 0.3 Thinking engine is not connected yet.' });
        } else if (result.command && (result.mode === 'combat' || result.mode === 'deep_research')) {
          SB.addMessage({ role: 'assistant', text: 'Voice input delivered to ' + (result.mode === 'combat' ? 'Combat Mode' : 'Deep Research Mode') + '.' });
        }
      }
    }).catch(function (err) {
      sidebarVoiceActive = false;
      SB.setMicrophoneState('error', err.message || 'Voice status could not be read');
    }).finally(function () {
      voicePollBusy = false;
      scheduleSidebarVoicePoll(650);
    });
  }

  function startSidebarVoiceSession() {
    var st = latestState();
    if (st && st.settings && st.settings.mic !== true) {
      SB.setMicrophoneState('ready', 'Enable Microphone access in JARVIS Settings first');
      SB.notify({ level: 'warn', title: 'Microphone access disabled', message: 'Open JARVIS Settings and explicitly enable Microphone access, then try again.', timeout: 5200 });
      return;
    }
    if (!voiceAvailable()) {
      SB.setMicrophoneState('unavailable', 'WASAPI or Vosk is not available');
      SB.notify({ level: 'error', title: 'Voice unavailable', message: 'Check the voice diagnostic and install the Windows voice dependencies and models.', timeout: 5200 });
      return;
    }
    if (sidebarVoiceActive) return;
    var btn = SB.getMicrophoneButton && SB.getMicrophoneButton();
    if (btn) btn.disabled = true;
    voiceRequest('/api/voice/start', { surface: 'sidebar' }).then(function (data) {
      sidebarVoiceActive = true;
      sidebarVoiceSessionId = data.session_id;
      sidebarOwnsVoiceSession = data.attached !== true;
      SB.setMicrophoneState('listening', 'Listening through the shared JARVIS voice controller');
      SB.notify({ level: 'success', title: 'Microphone active', message: data.attached ? 'Connected to the existing JARVIS microphone session.' : 'Speak the wake phrase “Hey Jarvis”.', timeout: 3500 });
      pollSidebarVoiceStatus();
    }).catch(function (err) {
      SB.setMicrophoneState('error', err.message || 'Voice session could not start');
      SB.notify({ level: 'error', title: 'Voice start failed', message: err.message || 'Unknown voice error', timeout: 5000 });
    }).finally(function () { if (btn) btn.disabled = false; });
  }

  function stopSidebarVoiceSession(discard) {
    if (!sidebarVoiceSessionId) return;
    var path = discard === true ? '/api/voice/cancel' : '/api/voice/stop';
    var btn = SB.getMicrophoneButton && SB.getMicrophoneButton();
    if (btn) btn.disabled = true;
    voiceRequest(path, { session_id: sidebarVoiceSessionId }).then(function () {
      SB.notify({ level: 'info', title: discard ? 'Voice cancelled' : 'Voice stopped', message: discard ? 'The current recording was discarded.' : 'The recording was finalized.', timeout: 2800 });
    }).catch(function (err) {
      SB.notify({ level: 'error', title: 'Voice stop failed', message: err.message || 'Unknown voice error', timeout: 4500 });
    }).finally(function () {
      sidebarVoiceActive = false;
      sidebarVoiceSessionId = null;
      sidebarOwnsVoiceSession = false;
      if (btn) btn.disabled = false;
      pollSidebarVoiceStatus();
    });
  }

  function onMicrophoneToggle(event) {
    var requested = event && event.requested;
    if (sidebarVoiceActive || requested === 'ready') {
      stopSidebarVoiceSession(false);
      return;
    }
    startSidebarVoiceSession();
  }

  /* ---------------- quick actions -> real handlers ---------------- */

  function mapQuickActions() {
    var catalog = latestState().apps || [];
    var byId = {};
    catalog.forEach(function (a) { byId[a.id] = a; });

    var actions = [
      { id: 'system-status', label: 'System status', icon: 'gauge' },
      { id: 'open-youtube',  label: 'YouTube',       icon: 'globe' }
    ];
    if (byId['notepad'])    actions.push({ id: 'notepad',    label: 'Notepad',       icon: 'file' });
    if (byId['calculator']) actions.push({ id: 'calculator', label: 'Calculator',    icon: 'grid' });
    if (byId['explorer'])   actions.push({ id: 'explorer',   label: 'File Explorer', icon: 'folder' });
    if (byId['chrome'])     actions.push({ id: 'chrome',     label: 'Chrome',        icon: 'globe' });
    return actions;
  }

  function onQuickAction(action) {
    if (action.id === 'system-status') {
      var st = latestState();
      SB.addMessage({
        role: 'assistant',
        text: 'Core: ' + (st.lifecycle || 'unknown') +
              ' · Operation: ' + (st.high_level_state || 'unknown') +
              ' · Platform: ' + (st.platform || 'unknown')
      });
      SB.setActiveTab('chat');
      return;
    }
    if (action.id === 'open-youtube') {
      var b = bridge();
      if (b && typeof b.openYouTube === 'function') {
        b.openYouTube().then(syncStatus).catch(logSyncError);
      } else {
        SB.notify({ level: 'warn', title: 'Unavailable', message: 'Browser opener is not connected.' });
      }
      return;
    }
    /* Any other action must be a real catalog app id. */
    var br = bridge();
    if (br && typeof br.launchApp === 'function') {
      br.launchApp(action.id).then(syncStatus).catch(function (err) {
        SB.notify({
          level: 'error', title: action.label + ' failed',
          message: String(err && err.message ? err.message : err), timeout: 5000
        });
      });
    } else {
      SB.notify({ level: 'warn', title: 'Unavailable', message: 'App launcher is not connected.' });
    }
  }

  /* ---------------- sidebar open/close -> runtime ---------------- */

  /**
   * True when this page is running inside the native overlay host.
   */
  function isHostOverlay() {
    return !!(global.JARVIS_HOST && global.JARVIS_HOST.reportState);
  }

  function reportHostState(open) {
    var host = global.JARVIS_HOST;
    if (!host || typeof host.reportState !== 'function') return;
    try {
      host.reportState(true, !!open);
    } catch (e) { /* reporting must never break the page */ }
  }

  function requestRuntimeSidebar(open) {
    if (pendingRequest) {
      if (pendingRequest.open === open) return pendingRequest.promise;
    }
    var b = bridge();
    if (!b || typeof b.command !== 'function') {
      SB.notify({
        level: 'error',
        title: 'JARVIS runtime',
        message: 'The runtime bridge is not available, so the sidebar cannot be ' +
                 (open ? 'opened' : 'closed') + ' right now.',
        timeout: 4000
      });
      return Promise.resolve(null);
    }
    var promise = b.command(open ? 'show_sidebar' : 'hide_sidebar', {})
      .then(function (result) {
        pendingRequest = null;
        syncStatus();
        return result;
      })
      .catch(function (err) {
        pendingRequest = null;
        logSyncError(err);
        SB.notify({
          level: 'error',
          title: 'JARVIS runtime',
          message: 'Could not ' + (open ? 'open' : 'close') +
                   ' the sidebar: ' + String(err && err.message ? err.message : err),
          timeout: 4000
        });
        return null;
      });
    pendingRequest = { open: open, promise: promise };
    return promise;
  }

  /* ---------------- state sync from the real runtime ---------------- */

  function toSidebarTasks(raw) {
    if (!raw || typeof raw !== 'object') return [];
    var out = [];
    Object.keys(raw).forEach(function (date) {
      (raw[date] || []).forEach(function (t) {
        out.push({
          id: String((t && t.id) != null ? t.id : (date + '-' + Math.random())),
          title: String((t && t.title) || 'Untitled task'),
          status: t && t.done ? 'done' : String((t && t.status) || 'queued'),
          detail: (t && t.time) ? ('Due ' + t.time) : String((t && t.detail) || '')
        });
      });
    });
    return out;
  }

  function syncStatus() {
    if (!initialized || !SB.isReady()) return;
    var st = latestState();
    if (!st || !st.lifecycle) return;

    var statusKey = JSON.stringify([
      runtimeOnline() ? 'online' : 'offline',
      'Core ' + (st.lifecycle || 'unknown'),
      st.sessionId || ''
    ]);
    if (statusKey !== lastStatusJson) {
      lastStatusJson = statusKey;
      SB.setStatus({
        connection: runtimeOnline() ? 'online' : 'offline',
        label: 'Core ' + (st.lifecycle || 'unknown'),
        session: st.sessionId || ''
      });
    }

    var tasks = toSidebarTasks(st.tasks);
    var tasksJson = JSON.stringify(tasks);
    if (tasksJson !== activeTasksJson) {
      activeTasksJson = tasksJson;
      SB.setTasks(tasks);
    }

    var qa = mapQuickActions();
    var qaJson = JSON.stringify(qa);
    if (qaJson !== lastQuickActionsJson) {
      lastQuickActionsJson = qaJson;
      SB.setQuickActions(qa);
    }

    SB.clearMemories();

    /* Microphone state from Voice Session Controller */
    if (sidebarVoiceActive) {
      SB.setMicrophoneState('listening', 'Listening for mode keywords');
    } else if (voiceAvailable()) {
      SB.setMicrophoneState('ready', 'Click to listen for mode keywords');
    } else {
      SB.setMicrophoneState('unavailable', 'No voice capture available; typed input still works');
    }
  }

  function startPolling() {
    if (statusTimer) return;
    statusTimer = setInterval(function () {
      var b = bridge();
      if (b && typeof b.sync === 'function') b.sync().then(syncStatus).catch(logSyncError);
      else syncStatus();
    }, STATUS_POLL_MS);
  }

  function stopPolling() {
    if (statusTimer) { clearInterval(statusTimer); statusTimer = null; }
  }

  /* ---------------- public bridge lifecycle ---------------- */

  function init(options) {
    if (initialized) {
      console.warn('[JARVIS_SIDEBAR_BRIDGE] init(): already initialized.');
      return global.JARVIS_SIDEBAR_BRIDGE;
    }
    if (!SB) {
      console.error('[JARVIS_SIDEBAR_BRIDGE] window.JARVIS_SIDEBAR is not available.');
      return null;
    }

    var merged = {
      mount: '#jarvis-sidebar-root',
      startOpen: false,
      demo: false,
      dock: 'float',
      width: 360,
      title: 'J.A.R.V.I.S.',
      micVisible: true,
      localHotkey: false,
      maxMessages: 300
    };
    if (options && typeof options === 'object') {
      Object.keys(options).forEach(function (k) { merged[k] = options[k]; });
    }

    if (!SB.isReady()) {
      SB.init(merged);
    }

    subscribed.push(SB.onMessageSubmit(onMessageSubmit));
    subscribed.push(SB.onCancelRequest(onCancelRequest));
    subscribed.push(SB.onMicrophoneToggle(onMicrophoneToggle));
    subscribed.push(SB.onQuickAction(onQuickAction));
    global.addEventListener('beforeunload', function () {
      if (voicePollTimer) global.clearTimeout(voicePollTimer);
      // Closing the sidebar only detaches this surface; it does not stop a
      // microphone session that may be owned by Normal/Combat/Research UI.
    });

    subscribed.push(SB.onOpen(function () {
      try { reportHostState(true); } catch (e) { /* best effort */ }
      try { if (!isHostOverlay()) requestRuntimeSidebar(true); } catch (e) { logSyncError(e); }
    }));
    subscribed.push(SB.onClose(function () {
      try { reportHostState(false); } catch (e) { /* best effort */ }
      var request = null;
      try { request = requestRuntimeSidebar(false); } catch (e) { logSyncError(e); }
      Promise.resolve(request).then(function (result) {
        if (result) return;
        /* The runtime is unreachable; hide the native window directly so
           the × never leaves an empty sidebar on screen. */
        var host = global.JARVIS_HOST;
        if (host && typeof host.hide === 'function') {
          try { host.hide(); } catch (e) { /* ignore */ }
        }
      });
    }));
    subscribed.push(SB.onMinimizeChange(function (minimized) {
      /* The minus button collapses only the HTML panel. In the native
         overlay the window itself must shrink (and grow back), otherwise a
         full-height transparent window keeps covering the desktop. */
      var host = global.JARVIS_HOST;
      if (!isHostOverlay() || !host || typeof host.setCompact !== 'function') return;
      try { host.setCompact(!!minimized); } catch (e) { /* ignore */ }
    }));

    initialized = true;
    bridgeReady = !!bridge();

    syncStatus();
    startPolling();
    scheduleSidebarVoicePoll(150);

    reportHostState(!!SB.isOpen());
    if (global.JARVIS_HOST && typeof global.JARVIS_HOST.startHostReporting === 'function') {
      global.JARVIS_HOST.startHostReporting();
    }

    global.JARVIS_SIDEBAR_BRIDGE = api;
    return api;
  }

  function teardown() {
    stopPolling();
    if (voicePollTimer) { global.clearTimeout(voicePollTimer); voicePollTimer = null; }
    subscribed.forEach(function (off) {
      try { if (typeof off === 'function') off(); } catch (e) { /* ignore */ }
    });
    subscribed = [];
    initialized = false;
    bridgeReady = false;
    submitSeq = 0;
  }

  function isReady() { return initialized; }

  var api = {
    init: init,
    teardown: teardown,
    isReady: isReady,
    syncStatus: syncStatus
  };

  global.JARVIS_SIDEBAR_BRIDGE = api;
})(window);