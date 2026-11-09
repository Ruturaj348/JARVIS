/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — sessions.js
   Conversation Sessions panel.

   Lists the runtime's persistent conversations (newest first, grouped by
   day), searches them, opens one into the composer, starts a new one and
   deletes/renames with an explicit confirmation. All data comes from the
   loopback runtime: nothing is fabricated when the runtime is unreachable.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var PAGE = 20;
  var listEl, searchEl, newBtn, refreshBtn, viewAllBtn;
  var items = [];
  var total = 0;
  var activeId = null;
  var loading = false;
  var searchTimer = null;
  var refreshTimer = null;

  var openSessionId = null;
  var openHasMore = false;
  var openOldestTs = null;

  function apiGet(url) {
    return fetch(url, { cache: 'no-store' }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (!response.ok) {
          throw new Error(body && body.error ? body.error : ('HTTP ' + response.status));
        }
        return body;
      });
    });
  }

  function action(name, payload) {
    return fetch('/api/action', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
      body: JSON.stringify(Object.assign({ action: name }, payload || {}))
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (!response.ok || !body || body.ok !== true) {
          throw new Error(body && body.error ? body.error : ('HTTP ' + response.status));
        }
        return body.result;
      });
    });
  }

  function titleOf(s) {
    var t = String((s && s.title) || '').trim();
    return t || 'New conversation';
  }

  function bucket(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return 'Older';
    var now = new Date();
    var startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    var startThat = new Date(d.getFullYear(), d.getMonth(), d.getDate());
    var days = Math.round((startToday - startThat) / 86400000);
    if (days <= 0) return 'Today';
    if (days === 1) return 'Yesterday';
    if (days < 7) return 'Previous 7 days';
    return 'Older';
  }

  function timeLabel(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    var now = new Date();
    var sameDay = d.toDateString() === now.toDateString();
    try {
      return sameDay
        ? d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
        : d.toLocaleDateString([], { day: 'numeric', month: 'short' });
    } catch (e) {
      return sameDay ? d.toTimeString().slice(0, 5) : d.toDateString();
    }
  }

  function metaLabel(s) {
    var parts = [timeLabel(s.updatedAt)];
    var count = Number(s.messageCount) || 0;
    if (count) parts.push(count + (count === 1 ? ' message' : ' messages'));
    return parts.filter(Boolean).join(' \u00B7 ');
  }

  function iconBtn(icon, label, dataAttr, id) {
    var attrs = {
      class: 'icon-act session-act', type: 'button', 'aria-label': label, title: label,
      html: '<svg class="icon"><use href="#' + icon + '"></use></svg>'
    };
    attrs[dataAttr] = id;
    return U.el('button', attrs);
  }

  function rowEl(s) {
    var active = s.id === activeId;
    var row = U.el('div', {
      class: 'session-item' + (active ? ' is-active' : ''),
      role: 'listitem', 'data-session': s.id
    });
    var main = U.el('button', {
      class: 'session-main', type: 'button', 'data-open': s.id,
      'aria-current': active ? 'true' : 'false'
    },
      U.el('span', { class: 'session-title', text: titleOf(s) }),
      U.el('span', { class: 'session-preview', text: String(s.preview || 'No messages yet') }),
      U.el('span', { class: 'session-meta', text: metaLabel(s) })
    );
    var actions = U.el('div', { class: 'session-actions' },
      iconBtn('i-pencil', 'Rename conversation', 'data-rename', s.id),
      iconBtn('i-trash', 'Delete conversation', 'data-delete', s.id)
    );
    row.appendChild(main);
    row.appendChild(actions);
    return row;
  }

  function emptyEl(text) {
    return U.el('p', { class: 'task-empty', text: text });
  }

  function renderInto(container, list) {
    container.innerHTML = '';
    if (!list.length) {
      container.appendChild(emptyEl(searchEl && searchEl.value.trim()
        ? 'No conversations match that search.'
        : 'No conversations yet. Start one below.'));
      return;
    }
    var current = null;
    list.forEach(function (s) {
      var group = bucket(s.updatedAt);
      if (group !== current) {
        current = group;
        container.appendChild(U.el('div', { class: 'session-group', text: group }));
      }
      container.appendChild(rowEl(s));
    });
  }

  function render() {
    if (!listEl) return;
    renderInto(listEl, items.slice(0, PAGE));
    if (viewAllBtn) {
      viewAllBtn.hidden = total <= items.length && items.length < PAGE;
    }
  }

  function refresh() {
    if (loading) return Promise.resolve();
    loading = true;
    var q = searchEl ? searchEl.value.trim() : '';
    return apiGet('/api/sessions?q=' + encodeURIComponent(q) + '&limit=' + PAGE)
      .then(function (data) {
        items = Array.isArray(data.sessions) ? data.sessions : [];
        total = Number(data.total) || items.length;
        if (data.activeId) activeId = data.activeId;
        render();
      })
      .catch(function (err) {
        items = [];
        total = 0;
        if (listEl) {
          listEl.innerHTML = '';
          listEl.appendChild(emptyEl(
            'Conversation history needs the JARVIS runtime. (' + (err.message || 'not connected') + ')'
          ));
        }
      })
      .finally(function () { loading = false; });
  }

  function refreshSoon() {
    if (refreshTimer) clearTimeout(refreshTimer);
    refreshTimer = setTimeout(function () { refreshTimer = null; refresh(); }, 600);
  }

  function updateLoadEarlier() {
    var btn = U.byId('composerLoadEarlier');
    if (!btn) return;
    btn.hidden = !(openHasMore && openSessionId);
  }

  function open(sessionId, opts) {
    opts = opts || {};
    return apiGet('/api/sessions/' + encodeURIComponent(sessionId) + '?limit=50')
      .then(function (data) {
        activeId = data.activeId || sessionId;
        openSessionId = sessionId;
        openHasMore = !!data.hasMore;
        openOldestTs = data.oldestTs || null;
        if (J.Composer && J.Composer.loadConversation) {
          J.Composer.loadConversation(data.messages || []);
        }
        updateLoadEarlier();
        render();
        if (!opts.silent) {
          var input = U.byId('composerInput');
          if (input) input.focus();
          J.Toast.show('Opened “' + titleOf(data.session) + '”.', 'info');
        }
      })
      .catch(function (err) {
        J.Toast.show('Could not open the conversation: ' + err.message, 'error');
      });
  }

  function loadEarlier() {
    if (!openSessionId || !openHasMore || !openOldestTs) return;
    var before = openOldestTs;
    apiGet('/api/sessions/' + encodeURIComponent(openSessionId) +
      '?limit=50&before=' + encodeURIComponent(before))
      .then(function (data) {
        openHasMore = !!data.hasMore;
        openOldestTs = data.oldestTs || null;
        if (J.Composer && J.Composer.prependConversation) {
          J.Composer.prependConversation(data.messages || []);
        }
        updateLoadEarlier();
      })
      .catch(function (err) {
        J.Toast.show('Could not load earlier messages: ' + err.message, 'error');
      });
  }

  function newSession() {
    return action('sessions_new', {}).then(function (result) {
      activeId = (result && result.activeId) || null;
      openSessionId = activeId;
      openHasMore = false;
      openOldestTs = null;
      if (J.Composer && J.Composer.clearConversation) J.Composer.clearConversation();
      updateLoadEarlier();
      refresh();
      var input = U.byId('composerInput');
      if (input) input.focus();
      J.Toast.show('New conversation started.', 'success');
    }).catch(function (err) {
      J.Toast.show('Could not start a conversation: ' + err.message, 'error');
    });
  }

  function remove(sessionId, title) {
    var ask = J.Settings.values.confirmDeletes
      ? J.Dialogs.confirm({
          title: 'Delete conversation',
          message: 'Delete “' + title + '” and all of its messages? This cannot be undone.',
          confirmLabel: 'Delete conversation'
        })
      : Promise.resolve(true);
    return ask.then(function (yes) {
      if (!yes) return;
      return action('sessions_delete', { session_id: sessionId }).then(function (result) {
        if (openSessionId === sessionId) {
          openSessionId = null;
          openHasMore = false;
          openOldestTs = null;
          if (J.Composer && J.Composer.clearConversation) J.Composer.clearConversation();
          updateLoadEarlier();
        }
        activeId = (result && result.activeId) || null;
        refresh();
        J.Toast.show('Conversation deleted.', 'info');
      });
    }).catch(function (err) {
      J.Toast.show('Could not delete the conversation: ' + err.message, 'error');
    });
  }

  function rename(sessionId, currentTitle) {
    var input = U.el('input', { type: 'text', maxlength: '60', value: currentTitle });
    var body = U.el('div', null,
      U.el('p', { class: 'lead', text: 'Rename this conversation.' }),
      U.el('div', { class: 'field' }, input),
      U.el('div', { class: 'modal-actions' },
        U.el('button', {
          class: 'btn btn-ghost', type: 'button', text: 'Cancel',
          onclick: function () { J.Dialogs.close(); }
        }),
        U.el('button', {
          class: 'btn btn-primary', type: 'button', text: 'Save',
          onclick: function () {
            var next = input.value.trim();
            if (!next) { input.focus(); return; }
            action('sessions_rename', { session_id: sessionId, title: next })
              .then(function () { J.Dialogs.close(); refresh(); })
              .catch(function (err) { J.Toast.show('Rename failed: ' + err.message, 'error'); });
          }
        }))
    );
    J.Dialogs.open({ title: 'Rename conversation', content: body, onOpen: function () { input.focus(); } });
  }

  function viewAll() {
    var search = U.el('input', { type: 'search', placeholder: 'Search conversations', autocomplete: 'off' });
    var box = U.el('div', { class: 'sessions-list sessions-list--dialog' });
    var body = U.el('div', null,
      U.el('div', { class: 'sessions-search' },
        U.el('span', { class: 'icon', html: '<svg class="icon"><use href="#i-search"></use></svg>' }),
        search),
      box
    );
    var timer = null;
    function load() {
      apiGet('/api/sessions?limit=100&q=' + encodeURIComponent(search.value.trim()))
        .then(function (data) {
          var list = Array.isArray(data.sessions) ? data.sessions : [];
          renderInto(box, list);
        })
        .catch(function (err) {
          box.innerHTML = '';
          box.appendChild(emptyEl('Could not load conversations: ' + err.message));
        });
    }
    search.addEventListener('input', function () {
      if (timer) clearTimeout(timer);
      timer = setTimeout(load, 200);
    });
    box.addEventListener('click', function (e) {
      var del = e.target.closest('[data-delete]');
      if (del) {
        var id = del.getAttribute('data-delete');
        var row = del.closest('[data-session]');
        var title = row ? (row.querySelector('.session-title') || {}).textContent : 'this conversation';
        J.Dialogs.close();
        remove(id, title || 'this conversation');
        return;
      }
      var ren = e.target.closest('[data-rename]');
      if (ren) {
        var rid = ren.getAttribute('data-rename');
        var rrow = ren.closest('[data-session]');
        var rtitle = rrow ? (rrow.querySelector('.session-title') || {}).textContent : '';
        J.Dialogs.close();
        rename(rid, rtitle || '');
        return;
      }
      var openBtn = e.target.closest('[data-open]');
      if (openBtn) {
        var oid = openBtn.getAttribute('data-open');
        J.Dialogs.close();
        open(oid);
      }
    });
    J.Dialogs.open({ title: 'All conversations', content: body, onOpen: function () { search.focus(); } });
    load();
  }

  J.Sessions = {
    init: function () {
      listEl = U.byId('sessionsList');
      searchEl = U.byId('sessionsSearch');
      newBtn = U.byId('sessionsNew');
      refreshBtn = U.byId('sessionsRefresh');
      viewAllBtn = U.byId('sessionsViewAll');

      if (!listEl) return;
      listEl.addEventListener('click', function (e) {
        var del = e.target.closest('[data-delete]');
        if (del) {
          var row = del.closest('[data-session]');
          var title = row ? (row.querySelector('.session-title') || {}).textContent : 'this conversation';
          remove(del.getAttribute('data-delete'), title || 'this conversation');
          return;
        }
        var ren = e.target.closest('[data-rename]');
        if (ren) {
          var rrow = ren.closest('[data-session]');
          var rtitle = rrow ? (rrow.querySelector('.session-title') || {}).textContent : '';
          rename(ren.getAttribute('data-rename'), rtitle || '');
          return;
        }
        var openBtn = e.target.closest('[data-open]');
        if (openBtn) open(openBtn.getAttribute('data-open'));
      });
      if (newBtn) newBtn.addEventListener('click', newSession);
      if (refreshBtn) refreshBtn.addEventListener('click', function () { refresh(); });
      if (viewAllBtn) viewAllBtn.addEventListener('click', viewAll);
      if (searchEl) {
        searchEl.addEventListener('input', function () {
          if (searchTimer) clearTimeout(searchTimer);
          searchTimer = setTimeout(function () { searchTimer = null; refresh(); }, 220);
        });
      }
      var earlier = U.byId('composerLoadEarlier');
      if (earlier) earlier.addEventListener('click', loadEarlier);

      refresh().then(function () {
        if (activeId) open(activeId, { silent: true });
      });
    },

    refresh: refresh,
    refreshSoon: refreshSoon,
    activeId: function () { return activeId; },
    setActiveId: function (id) { if (id) activeId = id; },
    open: open,
    newSession: newSession,
    remove: remove,
    rename: rename
  };
})();
