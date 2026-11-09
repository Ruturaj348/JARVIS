/* ============================================================
   JARVIS Host Runtime Bridge — the sidebar-only overlay page's
   runtime client.

   Why this file exists
   --------------------
   `window.JARVIS_BRIDGE` was defined ONLY inside the dashboard page
   (index.html). The native overlay loads a DIFFERENT page
   (sidebar-host.html), which never defined the bridge at all.

   Every sidebar control that needs the runtime therefore silently did
   nothing in the overlay: `requestRuntimeSidebar()` saw
   `typeof bridge().command !== 'function'`, returned `null` and dropped
   the request. That is the × button's root cause — the click handler
   ran exactly once, but the hide request never left the page, so the
   native overlay window stayed on screen and the captured application
   window stayed shrunk.

   This module provides the same contract the dashboard bridge exposes
   (command / sync / isOnline / lastState / launchApp / openYouTube),
   so sidebar.js and sidebar-bridge.js behave identically in both pages.

   It also carries the host lifecycle reporting: the overlay host owns
   the authoritative sidebar state, and the page tells the host when it
   is ready and whether its own panel is currently open. The host uses
   that to reopen the panel after a close, so the page can never be
   left showing an empty panel while the native window is visible.

   The activation token is NEVER exposed here: the page talks to the
   runtime's `/api/action` endpoint, which forwards to the activation
   component server-side.
   ============================================================ */
(function (global) {
  'use strict';

  var STATE_POLL_MS = 2000;

  var online = false;
  var lastState = null;
  var syncBusy = false;
  var syncTimer = null;
  var hostPort = null;

  /* ---------------- host (overlay) reporting ---------------- */

  function readHostPort() {
    if (hostPort !== null) return hostPort;
    var params = null;
    try {
      params = new URLSearchParams(global.location ? global.location.search : '');
    } catch (e) {
      params = null;
    }
    var raw = params ? params.get('hostport') : null;
    var port = parseInt(raw, 10);
    hostPort = (isFinite(port) && port > 0) ? port : 0;
    return hostPort;
  }

  /**
   * True when the sidebar's own panel is currently open.
   */
  function sidebarIsOpen() {
    var sb = global.JARVIS_SIDEBAR;
    if (!sb || typeof sb.isOpen !== 'function') return true;
    try {
      return !!sb.isOpen();
    } catch (e) {
      return true;
    }
  }

  /**
   * Tell the overlay host that the page is alive and what its own panel
   * state is. Uses a no-cors simple request so no preflight is needed:
   * the host's command API is on another loopback port.
   */
  function reportHostState(ready, open) {
    var port = readHostPort();
    if (!port) return Promise.resolve(false);
    var body = JSON.stringify({ ready: !!ready, open: !!open });
    try {
      return fetch('http://127.0.0.1:' + port + '/pagestate', {
        method: 'POST',
        mode: 'no-cors',
        headers: { 'Content-Type': 'text/plain;charset=UTF-8' },
        body: body
      }).then(function () { return true; }, function () { return false; });
    } catch (e) {
      return Promise.resolve(false);
    }
  }

  /**
   * Ask the overlay host to hide the native window directly.
   *
   * Fallback for the × button: if the runtime bridge is unavailable, the
   * page must still be able to close the sidebar instead of leaving an
   * empty native window on screen. The host's command API is loopback
   * only and needs no token.
   */
  function hostHide() {
    var port = readHostPort();
    if (!port) return Promise.resolve(false);
    try {
      return fetch('http://127.0.0.1:' + port + '/hide', {
        method: 'POST',
        mode: 'no-cors',
        headers: { 'Content-Type': 'text/plain;charset=UTF-8' },
        body: '{}'
      }).then(function () { return true; }, function () { return false; });
    } catch (e) {
      return Promise.resolve(false);
    }
  }

  /**
   * Periodic heartbeat.
   *
   * The host relies on the page's reported panel state to know whether it
   * has to re-open the panel. A lost report must not leave the host
   * believing the panel is still open, so the state is re-sent every few
   * seconds. The request is tiny and stays on the loopback interface.
   */
  var reportTimer = null;

  function startHostReporting() {
    if (reportTimer || !readHostPort()) return;
    reportTimer = setInterval(function () {
      reportHostState(true, sidebarIsOpen());
    }, 5000);
  }

  function stopHostReporting() {
    if (reportTimer) { clearInterval(reportTimer); reportTimer = null; }
  }

  /* ---------------- runtime helpers ---------------- */

  function api(action, payload) {
    var body = { action: action };
    if (payload) {
      Object.keys(payload).forEach(function (k) { body[k] = payload[k]; });
    }
    return fetch('/api/action', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().then(function (d) {
        if (!r.ok || !d || d.ok !== true) {
          var err = new Error((d && d.error) ? d.error : ('HTTP ' + r.status));
          err.payload = d;
          throw err;
        }
        return d.result;
      });
    });
  }

  function command(action, payload) {
    return api(action, payload || {});
  }

  function post(action, payload) {
    return api(action, payload || {});
  }

  function sync() {
    if (syncBusy) return Promise.resolve(lastState);
    syncBusy = true;
    return fetch('/api/state', { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error('state ' + r.status);
        return r.json();
      })
      .then(function (d) {
        online = true;
        lastState = d;
        return d;
      })
      .catch(function (err) {
        online = false;
        throw err;
      })
      .finally(function () { syncBusy = false; });
  }

  function launchApp(appId) {
    return command('launch_app', { app_id: appId });
  }

  function openUrl(url, label) {
    return command('open_url', { url: url, label: label });
  }

  function openYouTube() {
    return command('open_url', { service: 'youtube' });
  }

  function openYouTubeSearch(query) {
    return command('open_url', { service: 'youtube_search', query: query });
  }

  function openWebSearch(query) {
    return command('open_url', { service: 'web_search', query: query });
  }

  function setStandby(active) {
    return command('assistant_standby', { standby: !!active });
  }

  function startPolling() {
    if (syncTimer) return;
    syncTimer = setInterval(function () {
      sync().catch(function () { /* the page stays usable offline */ });
    }, STATE_POLL_MS);
  }

  function stopPolling() {
    if (syncTimer) { clearInterval(syncTimer); syncTimer = null; }
  }

  var bridge = {
    sync: sync,
    post: post,
    command: command,
    launchApp: launchApp,
    openUrl: openUrl,
    openYouTube: openYouTube,
    openYouTubeSearch: openYouTubeSearch,
    openWebSearch: openWebSearch,
    setStandby: setStandby,
    isOnline: function () { return online; },
    reportHostState: reportHostState,
    startHostReporting: startHostReporting,
    stopHostReporting: stopHostReporting,
    startPolling: startPolling,
    stopPolling: stopPolling,
    get lastState() { return lastState; }
  };

  global.JARVIS_BRIDGE = bridge;
  /**
   * Ask the overlay host to shrink the native window to the minimized bar
   * (compact=true) or expand it back (compact=false).
   *
   * The page's minus button only collapses the HTML panel; the native
   * window has to follow, otherwise a full-height transparent window is
   * left covering the desktop.
   */
  function hostSetCompact(compact) {
    var port = readHostPort();
    if (!port) return Promise.resolve(false);
    try {
      return fetch('http://127.0.0.1:' + port + '/compact', {
        method: 'POST',
        mode: 'no-cors',
        headers: { 'Content-Type': 'text/plain;charset=UTF-8' },
        body: JSON.stringify({ compact: !!compact })
      }).then(function () { return true; }, function () { return false; });
    } catch (e) {
      return Promise.resolve(false);
    }
  }

  global.JARVIS_HOST = {
    reportState: reportHostState,
    hide: hostHide,
    setCompact: hostSetCompact,
    hostPort: readHostPort
  };
})(window);
