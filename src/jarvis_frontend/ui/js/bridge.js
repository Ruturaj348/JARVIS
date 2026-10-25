/* J.A.R.V.I.S. Normal Mode — production host bridge.
 * Connects the generated Normal Mode UI to the existing loopback Python API.
 * The UI never executes shell commands; Windows operations are requested via
 * validated runtime actions. When opened as a standalone file, demo mode stays
 * available and actions that require the host are reported honestly.
 */
(function () {
  'use strict';
  var J = window.JARVIS;
  var EVENTS = {
    UI_READY: 'jarvis:ui:ready', NAV_CHANGE: 'jarvis:navigation:change', MESSAGE_SUBMIT: 'jarvis:message:submit',
    MESSAGE_RESPONSE: 'jarvis:message:response', MODE_CHANGE: 'jarvis:mode:change',
    RUNTIME_STATE: 'jarvis:runtime:state', TASK_UPDATE: 'jarvis:task:update',
    SYSTEM_METRICS: 'jarvis:system:metrics', WEATHER_UPDATE: 'jarvis:weather:update',
    NEWS_UPDATE: 'jarvis:news:update', APP_OPEN: 'jarvis:app:open', URL_OPEN: 'jarvis:url:open',
    FILE_OPEN: 'jarvis:file:open', BACKUP_REQUEST: 'jarvis:backup:request',
    SCREEN_SHARE: 'jarvis:screenshare:toggle', SPLIT_SCREEN: 'jarvis:splitscreen:toggle',
    VOICE_TRANSCRIPT: 'jarvis:voice:transcript', VOICE_STATE: 'jarvis:voice:state',
    SHORTCUT_UPDATE: 'jarvis:shortcut:update', SETTINGS_UPDATE: 'jarvis:settings:update'
  };
  var INBOUND = [EVENTS.MESSAGE_RESPONSE, EVENTS.MODE_CHANGE, EVENTS.RUNTIME_STATE,
    EVENTS.TASK_UPDATE, EVENTS.SYSTEM_METRICS, EVENTS.WEATHER_UPDATE,
    EVENTS.NEWS_UPDATE, EVENTS.VOICE_TRANSCRIPT, EVENTS.SHORTCUT_UPDATE];
  var handlers = new Map();
  var runtimeOnline = false;
  var lastState = null;
  var pollingTimer = null;
  var initialHydrationDone = false;
  var bookmarkIds = Object.create(null); // UI shortcut id -> runtime bookmark id
  var screenStream = null;
  var splitScreenActive = false;
  var syncBusy = false;
  var lastModeFingerprint = '';
  var lastMetricsFingerprint = '';
  var lastNewsFingerprint = '';
  var lastWeatherFingerprint = '';

  function loopbackOrigin() {
    try {
      return /^https?:$/.test(location.protocol) &&
        /^(localhost|127\.0\.0\.1|\[::1\])$/i.test(location.hostname);
    } catch (_) { return false; }
  }
  function apiAvailable() { return loopbackOrigin() && typeof fetch === 'function'; }
  function toast(message, kind) {
    if (J && J.Toast && typeof J.Toast.show === 'function') J.Toast.show(message, kind || 'info');
    else if (window.console) console.info('[JARVIS]', message);
  }
  function requestJson(url, options) {
    return fetch(url, options || {}).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (body) {
        if (!r.ok || body.ok === false) throw new Error(body.error || ('HTTP ' + r.status));
        return body;
      });
    });
  }
  function postAction(action, payload) {
    var body = Object.assign({ action: action }, payload || {});
    return requestJson('/api/action', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });
  }
  function emitInbound(type, payload) {
    var set = handlers.get(type);
    if (!set) return;
    set.forEach(function (fn) {
      try { fn(payload); } catch (e) { console.error('[JARVIS bridge] inbound handler failed:', type, e); }
    });
  }
  function modeFromRuntime(value) {
    if (value === 'combat') return 'combat';
    if (value === 'deep_research' || value === 'deep-research') return 'deep-research';
    return 'normal';
  }
  function runtimeMode(value) { return value === 'deep-research' ? 'deep_research' : value; }
  function safeArray(v) { return Array.isArray(v) ? v : []; }

  function syncTasksFromRuntime(remote, seedMissing) {
    if (!J.Tasks || !remote || typeof remote !== 'object') return;
    var local = J.Tasks.store && typeof J.Tasks.store === 'object' ? J.Tasks.store : {};
    var merged = {};
    var remoteIds = Object.create(null);
    Object.keys(remote).forEach(function (iso) {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(iso) || !Array.isArray(remote[iso])) return;
      merged[iso] = [];
      remote[iso].forEach(function (raw) {
        if (!raw || typeof raw !== 'object' || typeof raw.text !== 'string') return;
        var item = { id: String(raw.id || J.utils.uid()), text: raw.text.slice(0, 200), done: !!raw.done, createdAt: Number(raw.createdAt) || Date.now(), doneAt: raw.doneAt || null };
        merged[iso].push(item); remoteIds[iso + '|' + item.id] = true;
      });
    });
    var localOnly = [];
    Object.keys(local).forEach(function (iso) {
      (Array.isArray(local[iso]) ? local[iso] : []).forEach(function (item) {
        if (!item || !item.id || typeof item.text !== 'string') return;
        if (remoteIds[iso + '|' + item.id]) {
          var remoteItem = (merged[iso] || []).find(function (x) { return x.id === item.id; });
          if (remoteItem) { remoteItem.done = !!item.done; remoteItem.text = item.text.slice(0, 200); }
        } else {
          if (!merged[iso]) merged[iso] = [];
          merged[iso].push({ id: String(item.id), text: item.text.slice(0, 200), done: !!item.done, createdAt: Number(item.createdAt) || Date.now(), doneAt: item.doneAt || null });
          localOnly.push({ date: iso, task: { id: String(item.id), text: item.text.slice(0, 200), done: !!item.done, date: iso, createdAt: Number(item.createdAt) || Date.now() } });
        }
      });
    });
    J.Tasks.store = merged;
    J.Storage.set('tasks', merged);
    J.Tasks.refresh();
    if (typeof J.Tasks.renderEvents === 'function') J.Tasks.renderEvents();
    if (seedMissing && runtimeOnline) {
      localOnly.forEach(function (entry) {
        postAction('task_add', { date: entry.date, task: entry.task }).catch(function (e) {
          console.warn('[JARVIS bridge] could not migrate local task into runtime:', e.message);
        });
      });
    }
  }

  function normalizeRuntimeNews(items) {
    return safeArray(items).map(function (item, i) {
      if (!item || typeof item !== 'object') return null;
      var headline = String(item.headline || item.title || '').trim();
      if (!headline) return null;
      return {
        id: String(item.id || 'runtime-' + i), headline: headline,
        publisher: String(item.publisher || item.source || item.category || 'JARVIS News'),
        time: String(item.time || item.timeAgo || ''), tag: String(item.tag || item.category || ''),
        url: typeof item.url === 'string' ? item.url : '', summary: String(item.summary || '')
      };
    }).filter(Boolean);
  }

  function seedOrHydrateBookmarks(state) {
    if (!J.Shortcuts) return;
    var remote = safeArray(state.bookmarks);
    if (remote.length) {
      J.Shortcuts.items = J.Shortcuts._sanitize(remote);
      J.Shortcuts.items.forEach(function (item) { bookmarkIds[item.id] = item.id; });
      J.Shortcuts.save(); J.Shortcuts.render();
      return;
    }
    // The runtime has no bookmarks yet: seed its persistent list from the UI defaults.
    J.Shortcuts.items.forEach(function (item) {
      postAction('bookmark_add', { name: item.name, url: item.url }).then(function (body) {
        var saved = body.result && body.result.bookmark;
        if (saved && saved.id) bookmarkIds[item.id] = saved.id;
      }).catch(function (e) {
        // A concurrent instance may already have seeded the URL; do not break UI use.
        console.info('[JARVIS bridge] shortcut seed skipped:', e.message);
      });
    });
  }

  function applySnapshot(state, opts) {
    if (!state || typeof state !== 'object') return;
    opts = opts || {};
    lastState = state;
    runtimeOnline = true;
    splitScreenActive = !!state.splitScreen;
    if (J.StatusBar) {
      if (typeof J.StatusBar.setScreenShare === 'function') J.StatusBar.setScreenShare(!!state.screenShare);
      if (typeof J.StatusBar.setSplitScreen === 'function') J.StatusBar.setSplitScreen(splitScreenActive);
    }
    if (!Bridge.connected) {
      Bridge.connected = true;
      J.bus.emit('bridge:connected', { transport: Bridge.transport });
    }
    var mode = modeFromRuntime(state.activeMode);
    var modeFingerprint = String(state.activeMode || 'normal') + '|' + String(state.modeActivationId || '');
    if (J.State && J.State.isValidMode(mode) && (J.State.mode !== mode || !initialHydrationDone)) {
      J.State.setMode(mode, 'host');
    }
    lastModeFingerprint = modeFingerprint;
    if (window.JARVIS_MODE_HOST && typeof window.JARVIS_MODE_HOST.sync === 'function') {
      try { window.JARVIS_MODE_HOST.sync(state); } catch (_) {}
    }

    if (state.resources && typeof state.resources === 'object') {
      var r = state.resources;
      var metrics = { cpu: Number(r.cpu), ram: Number(r.ram), disk: Number(r.disk), ts: Date.now() };
      if ([metrics.cpu, metrics.ram, metrics.disk].every(function (n) { return isFinite(n) && n >= 0 && n <= 100; })) {
        var fingerprint = metrics.cpu + '|' + metrics.ram + '|' + metrics.disk;
        if (fingerprint !== lastMetricsFingerprint) {
          lastMetricsFingerprint = fingerprint;
          emitInbound(EVENTS.SYSTEM_METRICS, metrics);
        }
      }
      var battery = Number(r.battery);
      if (isFinite(battery) && battery >= 0 && battery <= 100) {
        var batt = document.getElementById('sbBattVal');
        if (batt && (!navigator.getBattery || batt.textContent === '--')) batt.textContent = Math.round(battery) + '%';
      }
    }
    if (state.newsStatus === 'ok' && Array.isArray(state.news)) {
      var news = normalizeRuntimeNews(state.news);
      var newsFingerprint = JSON.stringify(news);
      if (news.length && newsFingerprint !== lastNewsFingerprint) {
        lastNewsFingerprint = newsFingerprint;
        emitInbound(EVENTS.NEWS_UPDATE, { items: news });
      }
    }
    if (state.weather && typeof state.weather === 'object') {
      var w = state.weather;
      var temp = Number(w.tempC != null ? w.tempC : w.temp);
      var weather = { tempC: temp, condition: String(w.condition || w.label || 'Updated'), location: String(w.location || '') };
      var wf = JSON.stringify(weather);
      if (isFinite(temp) && wf !== lastWeatherFingerprint) {
        lastWeatherFingerprint = wf;
        emitInbound(EVENTS.WEATHER_UPDATE, weather);
      }
    }
    if (opts.hydrateTasks) syncTasksFromRuntime(state.tasks || {}, true);
    else if (opts.updateTasks) syncTasksFromRuntime(state.tasks || {}, false);
    if (opts.hydrateShortcuts) seedOrHydrateBookmarks(state);
    if (!initialHydrationDone && state.settings && J.Settings && J.Settings.values) {
      if (typeof state.settings.reducedMotion === 'boolean') {
        J.Settings.values.reduceMotion = state.settings.reducedMotion;
        if (J.Settings.apply) J.Settings.apply();
      }
    }
    initialHydrationDone = true;
  }

  function syncState(opts) {
    if (!apiAvailable()) return Promise.reject(new Error('Open JARVIS through its local runtime URL to connect its features.'));
    if (syncBusy) return Promise.resolve(lastState);
    syncBusy = true;
    return requestJson('/api/state', { cache: 'no-store' }).then(function (state) {
      applySnapshot(state, Object.assign({ hydrateTasks: !initialHydrationDone, updateTasks: false, hydrateShortcuts: !initialHydrationDone }, opts || {}));
      return state;
    }).finally(function () { syncBusy = false; });
  }

  function handleModeChange(payload) {
    var requested = String(payload.mode || 'normal');
    var mode = runtimeMode(requested);
    var action = mode === 'normal' ? 'exit_mode' : 'activate_mode';
    var body = mode === 'normal' ? {} : { mode: mode, query: String(payload.query || '').slice(0, 2000) };
    return postAction(action, body).then(function (response) {
      applySnapshot(response.state || {}, { updateTasks: false });
      var result = response.result || {};
      if (result.text) toast(result.text, result.ok === false ? 'warn' : 'success');
      emitInbound(EVENTS.MODE_CHANGE, { mode: modeFromRuntime((response.state || {}).activeMode || mode), previous: payload.previous || 'normal', source: 'host', via: payload.via || 'ui' });
      return response;
    });
  }

  function handleMessage(payload) {
    var id = String(payload.id || J.utils.uid());
    var text = String(payload.text || '').trim().slice(0, 2000);
    if (!text) throw new Error('A message is required.');
    return postAction('send_message', { text: text }).then(function (response) {
      var result = response.result || {};
      if (response.state) applySnapshot(response.state, { updateTasks: false });
      var answer = String(result.text || result.message || (result.ok === false ? 'JARVIS could not process this request.' : 'Request received.'));
      emitInbound(EVENTS.MESSAGE_RESPONSE, { id: id, text: answer, final: true, demo: false, ok: result.ok !== false, modeActivated: !!result.modeActivated });
      return response;
    }).catch(function (error) {
      emitInbound(EVENTS.MESSAGE_RESPONSE, { id: id, text: 'JARVIS runtime request failed: ' + error.message, final: true, demo: false, ok: false });
      throw error;
    });
  }

  function handleTaskUpdate(payload) {
    var action = String(payload.action || '').toLowerCase();
    var task = payload.task && typeof payload.task === 'object' ? payload.task : {};
    var date = String(task.date || payload.date || '');
    var actionName = action === 'complete' ? 'task_toggle' : 'task_' + action;
    if (!['task_add', 'task_update', 'task_delete', 'task_toggle'].includes(actionName)) return Promise.resolve();
    var body = { date: date, task: task, id: String(task.id || payload.id || '') };
    return postAction(actionName, body).then(function (response) {
      if (response.state) applySnapshot(response.state, { updateTasks: true });
      return response;
    }).catch(function (error) {
      toast('Task was saved in this UI but could not be synchronized with JARVIS: ' + error.message, 'warn');
    });
  }

  function safeAppId(value) {
    var s = String(value || '').trim().toLowerCase();
    var map = { 'google chrome':'chrome', 'microsoft edge':'chrome', 'file explorer':'explorer', 'windows explorer':'explorer', 'calc':'calculator', 'notepad.exe':'notepad' };
    return map[s] || s.replace(/\s+/g, '_');
  }
  function handleAppOpen(payload) {
    var app = String(payload.app || payload.app_id || '').trim();
    var id = safeAppId(app);
    if (id === 'youtube') return handleUrlOpen({ service: 'youtube', label: 'YouTube' });
    if (id === 'spotify') return handleUrlOpen({ url: 'https://open.spotify.com/', label: 'Spotify' });
    return postAction('launch_app', { app_id: id }).then(function (response) {
      var r = response.result || {};
      toast(r.ok ? ((r.label || app) + ' opened.') : ((r.label || app) + ' could not be opened: ' + (r.detail || r.error || 'launch failed')), r.ok ? 'success' : 'error');
      return response;
    });
  }
  function handleUrlOpen(payload) {
    var request = {};
    if (payload.service) request.service = String(payload.service);
    if (payload.query) request.query = String(payload.query).slice(0, 1000);
    if (payload.url) request.url = String(payload.url);
    if (payload.label) request.label = String(payload.label).slice(0, 100);
    return postAction('open_url', request).then(function (response) {
      var r = response.result || {};
      toast(r.ok ? ((r.label || 'Website') + ' opened.') : ((r.label || 'Website') + ' was not opened: ' + (r.detail || r.error || 'launch failed')), r.ok ? 'success' : 'error');
      return response;
    });
  }
  function handleFileOpen(payload) {
    var path = String(payload.path || '').trim();
    if (!path) { toast('Enter a full file path in the Open File dialog.', 'warn'); return Promise.resolve(); }
    return postAction('open_file', { path: path }).then(function (response) {
      var r = response.result || {};
      toast(r.ok ? ('Opened ' + (r.path || path)) : ('File was not opened: ' + (r.detail || r.error || 'operation failed')), r.ok ? 'success' : 'error');
      return response;
    });
  }

  function sendScreenShare(active) {
    return postAction('screen_share', { active: !!active });
  }
  function stopScreenCapture(showToast) {
    if (screenStream) {
      screenStream.getTracks().forEach(function (track) { try { track.stop(); } catch (_) {} });
      screenStream = null;
    }
    return sendScreenShare(false).then(function () {
      if (J.StatusBar && J.StatusBar.setScreenShare) J.StatusBar.setScreenShare(false);
      if (showToast) toast('Screen capture stopped.', 'info');
    }).catch(function (e) { console.warn('[JARVIS] screen-share stop sync failed:', e.message); });
  }
  function toggleScreenShare() {
    if (screenStream) { stopScreenCapture(true); return; }
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getDisplayMedia !== 'function') {
      toast('Screen capture is not supported here. Try the JARVIS WebView2 or a current browser.', 'warn'); return;
    }
    navigator.mediaDevices.getDisplayMedia({ video: true, audio: false }).then(function (stream) {
      screenStream = stream;
      var tracks = stream.getVideoTracks();
      if (tracks[0]) tracks[0].addEventListener('ended', function () { if (screenStream) stopScreenCapture(false); });
      return sendScreenShare(true);
    }).then(function () {
      if (J.StatusBar && J.StatusBar.setScreenShare) J.StatusBar.setScreenShare(true);
      toast('Screen capture is active locally. This build has no vision engine connected to analyze the stream.', 'warn');
    }).catch(function (error) {
      if (screenStream) { screenStream.getTracks().forEach(function (t) { try { t.stop(); } catch (_) {} }); screenStream = null; }
      console.warn('[JARVIS] screen capture request failed:', error);
      toast(error && error.name === 'NotAllowedError' ? 'Screen capture was cancelled or denied.' : ('Screen capture failed: ' + (error.message || 'unknown error')), 'error');
    });
  }
  function handleShortcutUpdate(payload) {
    var action = String(payload.action || '');
    var s = payload.shortcut || {};
    if (action === 'add') {
      return postAction('bookmark_add', { name: s.name, url: s.url }).then(function (response) {
        var b = response.result && response.result.bookmark;
        if (b && b.id) bookmarkIds[s.id] = b.id;
        return response;
      }).catch(function (error) { toast('Shortcut could not be saved to JARVIS runtime: ' + error.message, 'warn'); });
    }
    if (action === 'update') {
      var rid = bookmarkIds[s.id] || s.id;
      return postAction('bookmark_update', { id: rid, name: s.name, url: s.url }).then(function (response) {
        var b = response.result && response.result.bookmark;
        if (b && b.id) bookmarkIds[s.id] = b.id;
        return response;
      }).catch(function (error) { toast('Shortcut edit was kept locally but not synchronized: ' + error.message, 'warn'); });
    }
    if (action === 'delete') {
      var id = bookmarkIds[s.id] || s.id;
      return postAction('bookmark_remove', { id: id }).then(function (response) { delete bookmarkIds[s.id]; return response; })
        .catch(function (error) { toast('Shortcut was removed locally but the runtime could not remove it: ' + error.message, 'warn'); });
    }
    return Promise.resolve();
  }

  function dispatchRuntimeEvent(type, payload) {
    if (!apiAvailable()) {
      toast('JARVIS runtime is unavailable. Open this UI from the running JARVIS application.', 'warn');
      return Promise.resolve(null);
    }
    switch (type) {
      case EVENTS.UI_READY: return syncState();
      case EVENTS.MESSAGE_SUBMIT: return handleMessage(payload);
      case EVENTS.MODE_CHANGE: return handleModeChange(payload);
      case EVENTS.TASK_UPDATE: return handleTaskUpdate(payload);
      case EVENTS.NAV_CHANGE: return postAction('nav', { id: String(payload.id || 'home'), source: payload.source || 'normal-ui' });
      case EVENTS.APP_OPEN: return handleAppOpen(payload);
      case EVENTS.URL_OPEN: return handleUrlOpen(payload);
      case EVENTS.FILE_OPEN: return handleFileOpen(payload);
      case EVENTS.SHORTCUT_UPDATE: return handleShortcutUpdate(payload);
      case EVENTS.SCREEN_SHARE: return toggleScreenShare();
      case EVENTS.SPLIT_SCREEN:
        splitScreenActive = !splitScreenActive;
        return postAction('split_screen', { active: splitScreenActive }).then(function (response) {
          if (J.StatusBar && J.StatusBar.setSplitScreen) J.StatusBar.setSplitScreen(splitScreenActive);
          toast('Split-screen preference recorded. Automatic window arrangement is not implemented in this build.', 'warn');
          return response;
        });
      case EVENTS.BACKUP_REQUEST:
        return exportUiBackup();
      case EVENTS.SETTINGS_UPDATE:
        if (payload && payload.key === 'reduceMotion') return postAction('settings', { key: 'reducedMotion', value: !!payload.value });
        return Promise.resolve(); // remaining preferences are UI-local by design
      case EVENTS.VOICE_STATE:
        // Browser speech recognition is started only by a user gesture. Mirror
        // its real status into runtime state so the sidebar/mode host can react.
        return postAction('mic', { active: String(payload.state || '') === 'listening' });
      case EVENTS.VOICE_TRANSCRIPT:
        // The Composer pipeline sends the transcript once as MESSAGE_SUBMIT.
        // Do not process this event again or mode commands would execute twice.
        return Promise.resolve();
      default: return Promise.resolve();
    }
  }

  function exportUiBackup() {
    try {
      var backup = {
        schema: 'jarvis-normal-ui-backup-v1', createdAt: new Date().toISOString(),
        settings: J.Storage.get('settings', {}), tasks: J.Storage.get('tasks', {}),
        shortcuts: J.Storage.get('shortcuts', []), notes: J.Storage.get('notes', [])
      };
      var blob = new Blob([JSON.stringify(backup, null, 2)], { type: 'application/json' });
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url; a.download = 'jarvis-ui-backup-' + new Date().toISOString().slice(0, 10) + '.json';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
      toast('A backup of local JARVIS UI data was requested for download.', 'success');
    } catch (e) { toast('Could not create UI backup: ' + (e.message || e), 'error'); }
    return Promise.resolve();
  }

  var Bridge = {
    EVENTS: EVENTS,
    transport: 'none', hostAvailable: false, connected: false,
    init: function () {
      var self = this;
      if (apiAvailable()) { this.transport = 'http-api'; this.hostAvailable = true; }
      else if (window.chrome && window.chrome.webview && typeof window.chrome.webview.postMessage === 'function') {
        this.transport = 'webview2'; this.hostAvailable = true;
        window.chrome.webview.addEventListener('message', function (e) { self._receiveEnvelope(e && e.data); });
      } else if (window.JarvisHost && typeof window.JarvisHost.send === 'function') {
        this.transport = 'custom-host'; this.hostAvailable = true;
      }
      window.addEventListener('message', function (e) {
        var d = e && e.data; if (d && typeof d === 'object' && d.source === 'jarvis-host') self._receiveEnvelope(d);
      });
      INBOUND.forEach(function (type) {
        window.addEventListener(type, function (e) { if (self._outing !== type) self._dispatch(type, e && e.detail); });
      });
      if (this.transport === 'http-api') {
        syncState().catch(function (e) { runtimeOnline = false; self.hostAvailable = false; console.warn('[JARVIS bridge] initial state sync failed:', e.message); });
        pollingTimer = setInterval(function () { syncState().catch(function () {}); }, 2500);
      }
      J.bus.on('settings:changed', function (e) {
        if (e && e.key === 'reduceMotion') self.send(EVENTS.SETTINGS_UPDATE, { key: 'reduceMotion', value: !!e.value });
      });
      window.addEventListener('beforeunload', function () { if (pollingTimer) clearInterval(pollingTimer); if (screenStream) stopScreenCapture(false); });
    },
    send: function (type, payload) {
      payload = payload == null ? {} : payload;
      this._outing = type;
      try { window.dispatchEvent(new CustomEvent(type, { detail: payload })); }
      catch (e) { console.warn('[JARVIS bridge] custom event dispatch failed:', type, e); }
      this._outing = null;
      if (this.transport === 'http-api') {
        dispatchRuntimeEvent(type, payload).catch(function (e) {
          console.warn('[JARVIS bridge] action failed for ' + type + ':', e.message || e);
          if (type !== EVENTS.MESSAGE_SUBMIT) toast('JARVIS action failed: ' + (e.message || e), 'error');
        });
      } else if (this.transport === 'webview2') {
        try { window.chrome.webview.postMessage({ source: 'jarvis-ui', type: type, payload: payload, ts: Date.now() }); } catch (_) {}
      } else if (this.transport === 'custom-host') {
        try { window.JarvisHost.send({ source: 'jarvis-ui', type: type, payload: payload, ts: Date.now() }); } catch (_) {}
      }
      return { type: type, payload: payload, ts: Date.now() };
    },
    on: function (type, fn) { if (!handlers.has(type)) handlers.set(type, new Set()); handlers.get(type).add(fn); return function () { var set = handlers.get(type); if (set) set.delete(fn); }; },
    emitInbound: function (type, payload) { this._dispatch(type, payload); },
    _receiveEnvelope: function (data) {
      if (typeof data === 'string') { try { data = JSON.parse(data); } catch (_) { return; } }
      if (!data || typeof data !== 'object') return;
      if (typeof data.type !== 'string' || data.type.indexOf('jarvis:') !== 0 || data.source !== 'jarvis-host') return;
      if (!this.connected) { this.connected = true; J.bus.emit('bridge:connected', { transport: this.transport }); }
      this._dispatch(data.type, data.payload);
    },
    _dispatch: emitInbound,
    sync: syncState,
    lastState: null,
    get isOnline() { return runtimeOnline; }
  };
  Object.defineProperty(Bridge, 'hostAvailable', { get: function () { return this.transport === 'http-api' ? runtimeOnline || apiAvailable() : this._hostAvailable; }, set: function (v) { this._hostAvailable = !!v; }, configurable: true });
  // `lastState` is kept current for the sidebar bridge and external integration.
  Object.defineProperty(Bridge, 'lastState', { get: function () { return lastState; }, set: function (v) { lastState = v; }, configurable: true });
  J.Bridge = Bridge;

  /* Backwards-compatible surface consumed by the existing native sidebar. */
  function legacyCommand(action, payload) { return postAction(action, payload || {}).then(function (body) { if (body.state) applySnapshot(body.state, { updateTasks: action.indexOf('task_') === 0 }); return body.result == null ? body : body.result; }); }
  var legacy = {
    command: legacyCommand,
    sync: syncState,
    isOnline: function () { return runtimeOnline; },
    launchApp: function (id) { return legacyCommand('launch_app', { app_id: id }).then(function (r) { if (r && r.ok === false) throw new Error(r.detail || r.error || 'Application launch failed'); return r; }); },
    openYouTube: function () { return legacyCommand('open_url', { service: 'youtube' }).then(function (r) { if (r && r.ok === false) throw new Error(r.detail || r.error || 'Could not open YouTube'); return r; }); },
    openYouTubeSearch: function (query) { return legacyCommand('open_url', { service: 'youtube_search', query: query }).then(function (r) { if (r && r.ok === false) throw new Error(r.detail || r.error || 'Could not open YouTube search'); return r; }); },
    openWebSearch: function (query) { return legacyCommand('open_url', { service: 'web_search', query: query }).then(function (r) { if (r && r.ok === false) throw new Error(r.detail || r.error || 'Could not open search'); return r; }); },
    setStandby: function (standby) { return legacyCommand('assistant_standby', { standby: !!standby }); },
    openSettings: function () { if (J.Settings && J.Settings.open) J.Settings.open(); },
    stopMic: function () { if (J.Voice && J.Voice.status && J.Voice.status() === 'listening') J.Voice.toggle(); },
    stopScreenShare: function () { return stopScreenCapture(false); },
    get lastState() { return lastState; }
  };
  window.JARVIS_BRIDGE = legacy;
  J.notify = function (p) { p = p || {}; toast(String(p.title ? p.title + ': ' : '') + String(p.message || ''), p.level === 'error' ? 'error' : (p.level === 'warn' ? 'warn' : 'info')); };
  J.setMic = function (active) {
    if (!active) { if (J.Voice && J.Voice.status && J.Voice.status() === 'listening') J.Voice.toggle(); return postAction('mic', { active: false }); }
    if (J.Voice && J.Voice.toggle) J.Voice.toggle();
    return Promise.resolve();
  };
})();
