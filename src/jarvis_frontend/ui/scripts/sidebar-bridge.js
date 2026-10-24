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

  /* ---------------- honest microphone wiring ---------------- */

  function voiceAvailable() {
    var st = latestState();
    var caps = st && st.capabilities;
    return !!(caps && caps.speech_to_text);
  }

  function onMicrophoneToggle() {
    /* Until a real STT/TTS subsystem is connected the microphone stays
       unavailable: visualization alone is never presented as voice input. */
    if (voiceAvailable()) return;
    SB.notify({
      level: 'warn',
      title: 'Voice unavailable',
      message: 'No speech subsystem is connected. Use typed input.',
      timeout: 3200
    });
    SB.setMicrophoneState('unavailable', 'Voice subsystem not connected');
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
   *
   * The overlay page opens its panel automatically when it loads. That
   * auto-open must NOT ask the runtime to show the sidebar: the native
   * window is already the thing being shown, and re-opening it from the
   * page would fight the user's own close (the sidebar would spring back
   * open right after they pressed x).
   */
  function isHostOverlay() {
    return !!(global.JARVIS_HOST && global.JARVIS_HOST.reportState);
  }

  /**
   * Tell the native overlay host that this page is ready, and whether the
   * panel is currently open.
   *
   * The host owns the authoritative sidebar state. The page's own panel
   * state is reported so the host can reopen the panel on the next show:
   * without this the panel stayed in its closed state and the next
   * Ctrl+Space revealed an EMPTY sidebar (visible native window, no UI).
   */
  function reportHostState(open) {
    var host = global.JARVIS_HOST;
    if (!host || typeof host.reportState !== 'function') return;
    try {
      host.reportState(true, !!open);
    } catch (e) { /* reporting must never break the page */ }
  }

  /**
   * Ask the trusted runtime to open or close the sidebar.
   *
   * The runtime forwards this to the activation component, which performs
   * the authoritative operation: hide/show the native overlay window and
   * restore (or arrange) the underlying application window. This is the
   * path used by the × button, so it restores geometry instead of just
   * hiding the HTML panel.
   *
   * Repeated requests are collapsed: while a close request is in flight a
   * second click does not start another one. The native side is
   * idempotent as well, so a duplicated request could not corrupt the
   * state, but collapsing them keeps the log and the timings honest.
   */
  var pendingRequest = null;

  function requestRuntimeSidebar(open) {
    if (pendingRequest) {
      /* A request of the same direction is already in flight. */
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

    /* Connection status reflects the real Core runtime. */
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

    /* Tasks come from the real task store — never seeded demo data. */
    var tasks = toSidebarTasks(st.tasks);
    var tasksJson = JSON.stringify(tasks);
    if (tasksJson !== activeTasksJson) {
      activeTasksJson = tasksJson;
      SB.setTasks(tasks);
    }

    /* Quick actions come from the real app catalog. */
    var qa = mapQuickActions();
    var qaJson = JSON.stringify(qa);
    if (qaJson !== lastQuickActionsJson) {
      lastQuickActionsJson = qaJson;
      SB.setQuickActions(qa);
    }

    /* Memory: no persistent memory subsystem exists yet, so the Memory
       tab stays empty rather than showing invented data. */
    SB.clearMemories();

    /* Microphone reflects the real voice subsystem. */
    if (voiceAvailable()) {
      SB.setMicrophoneState('ready');
    } else {
      SB.setMicrophoneState('unavailable', 'Voice subsystem not connected');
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

    /* Register handlers exactly once. */
    subscribed.push(SB.onMessageSubmit(onMessageSubmit));
    subscribed.push(SB.onCancelRequest(onCancelRequest));
    subscribed.push(SB.onMicrophoneToggle(onMicrophoneToggle));
    subscribed.push(SB.onQuickAction(onQuickAction));

    /* The sidebar's own controls must run the authoritative close/open path
       on the trusted side: the runtime forwards to the activation
       component, which hides the NATIVE overlay window and restores the
       captured application window. Hiding only the HTML panel would leave
       the overlay window on top and the app still shrunk. */
    subscribed.push(SB.onOpen(function () {
      reportHostState(true);
      /* In the native overlay the window is already on screen. The page
         opening its own panel must never ask the runtime to show the
         sidebar again. */
      if (!isHostOverlay()) requestRuntimeSidebar(true);
    }));
    subscribed.push(SB.onClose(function () {
      /* Report BEFORE the request: the host uses this to know that the
         panel is closed and must be reopened on the next show. */
      reportHostState(false);
      requestRuntimeSidebar(false);
    }));

    initialized = true;
    bridgeReady = !!bridge();

    syncStatus();
    startPolling();

    /* The host is the authority on visibility; tell it the page is alive
       and the panel is open so it can show the sidebar immediately, and
       keep reporting so a lost message cannot desynchronise the two. */
    reportHostState(!!SB.isOpen());
    if (global.JARVIS_HOST && typeof global.JARVIS_HOST.startHostReporting === 'function') {
      global.JARVIS_HOST.startHostReporting();
    }

    global.JARVIS_SIDEBAR_BRIDGE = api;
    return api;
  }

  function teardown() {
    stopPolling();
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