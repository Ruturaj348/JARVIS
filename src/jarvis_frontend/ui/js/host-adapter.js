/* J.A.R.V.I.S. Normal Mode host adapter.
 * Routes the supplied UI's public jarvis:* bridge into the existing loopback
 * runtime. No activation token is ever exposed to browser JavaScript.
 */
(function (global) {
  'use strict';
  var API = '/api/action';
  var started = false;
  var pollTimer = null;

  function toast(message, kind) {
    var J = global.JARVIS;
    if (J && J.Toast && typeof J.Toast.show === 'function') J.Toast.show(message, kind || 'info');
    else console[(kind === 'error' ? 'error' : 'info')]('[JARVIS host] ' + message);
  }
  function request(action, payload) {
    return fetch(API, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
      body: JSON.stringify(Object.assign({ action: action }, payload || {}))
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (!response.ok || !body || body.ok !== true) {
          throw new Error(body && body.error ? body.error : ('JARVIS API returned HTTP ' + response.status));
        }
        return body;
      });
    });
  }
  function inbound(name, payload) {
    var J = global.JARVIS;
    if (J && J.Bridge && J.Bridge.EVENTS && typeof J.Bridge.emitInbound === 'function') {
      J.Bridge.emitInbound(J.Bridge.EVENTS[name], payload || {});
    }
  }
  function modeName(value) {
    if (value === 'deep_research' || value === 'deep-research' || value === 'deep research') return 'deep-research';
    return value === 'combat' ? 'combat' : 'normal';
  }
  function syncModeState(state) {
    if (!state || typeof state !== 'object') return;
    var mode = modeName(state.activeMode || state.mode || 'normal');
    inbound('MODE_CHANGE', { mode: mode, source: 'runtime' });
    if (global.JARVIS_MODE_HOST && typeof global.JARVIS_MODE_HOST.sync === 'function') {
      global.JARVIS_MODE_HOST.sync(state);
    }
  }
  function syncSnapshot(state) {
    if (!state || typeof state !== 'object') return;
    syncModeState(state);
    var J = global.JARVIS;
    if (!J) return;
    if (J.Tasks && state.tasks && typeof state.tasks === 'object' && !J.Tasks._runtimeHydrated) {
      var safe = {};
      Object.keys(state.tasks).forEach(function (date) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Array.isArray(state.tasks[date])) return;
        safe[date] = state.tasks[date].filter(function (t) {
          return t && typeof t === 'object' && typeof t.text === 'string';
        }).map(function (t) {
          return { id: String(t.id || ''), text: t.text.slice(0, 200), done: !!t.done,
            createdAt: Number(t.createdAt) || Date.now(), doneAt: t.doneAt || null };
        });
      });
      J.Tasks.store = safe;
      J.Tasks._runtimeHydrated = true;
      if (J.Storage) J.Storage.set('tasks', safe);
      if (typeof J.Tasks.refresh === 'function') J.Tasks.refresh();
    }
    var resources = state.resources || {};
    if (['cpu', 'ram', 'disk'].every(function (k) { return Number.isFinite(Number(resources[k])); })) {
      inbound('SYSTEM_METRICS', { cpu: Number(resources.cpu), ram: Number(resources.ram), disk: Number(resources.disk) });
    }
    if (state.newsStatus === 'ok' && Array.isArray(state.news) && state.news.length) {
      inbound('NEWS_UPDATE', { items: state.news.map(function (item) {
        return { id: item.id, headline: item.headline || item.title,
          publisher: item.publisher || item.source || item.category || 'News',
          time: item.time || item.timeAgo || '', tag: item.tag || item.category || '',
          url: item.url || '', summary: item.summary || '' };
      }) });
    }
    if (Array.isArray(state.bookmarks) && J.Shortcuts && !J.Shortcuts._runtimeHydrated) {
      // Runtime bookmarks use the same name/url model; do not overwrite user-local
      // shortcuts when the runtime has no bookmarks yet.
      if (state.bookmarks.length) {
        var existing = state.bookmarks.filter(function (item) {
          return item && typeof item.name === 'string' && typeof item.url === 'string';
        }).map(function (item) { return { id: String(item.id || ''), name: item.name, url: item.url }; });
        if (existing.length) {
          try {
            existing.forEach(function (item) {
              if (J.Shortcuts.addOrUpdate) J.Shortcuts.addOrUpdate(item);
            });
          } catch (e) { /* local model validation still protects the UI */ }
        }
      }
      J.Shortcuts._runtimeHydrated = true;
    }
  }
  function syncStateFromResponse(body) {
    if (body && body.state) syncSnapshot(body.state);
    if (body && body.result && body.result.mode) {
      inbound('MODE_CHANGE', { mode: modeName(body.result.mode), source: 'runtime' });
    }
  }
  function replyToMessage(payload, body, error) {
    var J = global.JARVIS;
    if (!J || !J.NormalModeUI || typeof J.NormalModeUI.respond !== 'function') return;
    var result = body && body.result;
    var text = error ? ('JARVIS could not process that request: ' + error.message) :
      (result && (typeof result.text === 'string' ? result.text : result.message)) ||
      'The JARVIS runtime accepted the request but did not return a response.';
    J.NormalModeUI.respond(payload && payload.id, String(text), { final: true, demo: false, host: true });
  }
  function appId(name) {
    var n = String(name || '').trim().toLowerCase();
    if (/^(chrome|google chrome|edge|microsoft edge|browser|web browser)$/.test(n)) return 'chrome';
    if (/^(notepad|text editor)$/.test(n)) return 'notepad';
    if (/^(calculator|calc)$/.test(n)) return 'calculator';
    if (/^(explorer|file explorer|files)$/.test(n)) return 'explorer';
    return '';
  }
  function modeRequest(payload) {
    var requested = modeName(payload && payload.mode);
    var action = requested === 'normal' ? 'exit_mode' : 'activate_mode';
    var body = requested === 'normal' ? {} : { mode: requested === 'deep-research' ? 'deep_research' : 'combat', query: '' };
    request(action, body).then(function (response) {
      syncStateFromResponse(response);
      var result = response.result || {};
      if (result.text) toast(String(result.text), requested === 'normal' ? 'info' : 'success');
    }).catch(function (error) {
      toast('Mode switch failed: ' + error.message, 'error');
      fetch('/api/state', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; })
        .then(syncSnapshot).catch(function () {});
    });
  }
  function handleEnvelope(envelope) {
    if (!envelope || envelope.source !== 'jarvis-ui' || typeof envelope.type !== 'string') return;
    var type = envelope.type;
    var payload = envelope.payload && typeof envelope.payload === 'object' ? envelope.payload : {};
    if (type === 'jarvis:ui:ready') {
      started = true;
      pollState();
      return;
    }
    if (type === 'jarvis:message:submit') {
      var J = global.JARVIS;
      var sessionId = (J && J.Sessions && typeof J.Sessions.activeId === 'function')
        ? J.Sessions.activeId() : null;
      var fields = { text: String(payload.text || '').slice(0, 2000) };
      if (sessionId) fields.session_id = sessionId;
      request('send_message', fields)
        .then(function (body) {
          var result = body && body.result;
          var sid = result && result.sessionId;
          if (sid && J && J.Sessions && J.Sessions.setActiveId) J.Sessions.setActiveId(sid);
          if (J && J.Sessions && J.Sessions.refreshSoon) J.Sessions.refreshSoon();
          syncStateFromResponse(body);
          replyToMessage(payload, body, null);
        })
        .catch(function (error) {
          if (J && J.Sessions && J.Sessions.refreshSoon) J.Sessions.refreshSoon();
          replyToMessage(payload, null, error);
        });
      return;
    }
    if (type === 'jarvis:mode:change') { modeRequest(payload); return; }
    if (type === 'jarvis:task:update') {
      var task = payload.task && typeof payload.task === 'object' ? payload.task : {};
      var actionMap = { add: 'task_add', update: 'task_update', complete: 'task_toggle', delete: 'task_delete' };
      var action = actionMap[payload.action];
      if (!action || !task.id || !task.date) return;
      request(action, { date: task.date, task: task, id: task.id }).then(function (body) {
        if (body.state) syncSnapshot(body.state);
      }).catch(function (error) { toast('Task saved in this UI, but runtime sync failed: ' + error.message, 'error'); });
      return;
    }
    if (type === 'jarvis:app:open') {
      var id = appId(payload.app || payload.app_id);
      if (!id) { toast('This application is not in JARVIS’s approved launch list. Use Chrome, Notepad, Calculator, or File Explorer.', 'warn'); return; }
      request('launch_app', { app_id: id }).then(function (body) {
        var r = body.result || {};
        toast(r.ok ? ((r.label || id) + ' opened.') : (r.detail || r.error || 'The application did not start.'), r.ok ? 'success' : 'error');
      }).catch(function (error) { toast('Application launch failed: ' + error.message, 'error'); });
      return;
    }
    if (type === 'jarvis:file:open') {
      toast('Opening arbitrary files is not implemented in this runtime; no file was opened.', 'warn');
      return;
    }
    if (type === 'jarvis:voice:state') {
      // Voice-session lifecycle is NOT microphone permission. In particular,
      // ARMING/ERROR/TRANSCRIBING/IDLE must never persist mic=false. The
      // /api/voice/* endpoints own capture lifecycle; the explicit Settings
      // control alone owns the persisted microphone permission.
      return;
    }
    if (type === 'jarvis:screenshare:toggle') {
      toast('Screen sharing is not connected to a real capture engine in this build.', 'warn');
      return;
    }
    if (type === 'jarvis:backup:request') {
      toast('Backup execution is not implemented in this build; no backup was started.', 'warn');
      return;
    }
    // UI-local shortcuts persist in the browser. Never interpret unknown events as OS commands.
    if (type === 'jarvis:shortcut:update' || type === 'jarvis:ui:navigate' ||
        type === 'jarvis:runtime:state' || type === 'jarvis:weather:update') return;
  }
  function pollState() {
    if (!global.fetch || pollTimer) return;
    function poll() {
      fetch('/api/state', { cache: 'no-store' }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      }).then(syncSnapshot).catch(function () {
        if (!started) toast('JARVIS runtime is not responding. Check logs/activation_bootstrap.log.', 'error');
      }).finally(function () {
        if (started) pollTimer = global.setTimeout(poll, 5000);
        else pollTimer = null;
      });
    }
    poll();
  }
  // Must exist before app.js calls J.Bridge.init(), preventing demo-responder fallback.
  global.JarvisHost = global.JarvisHost || {};
  global.JarvisHost.send = handleEnvelope;
  global.JARVIS_NORMAL_MODE_HOST = Object.freeze({ connected: true, poll: pollState });
})(window);
