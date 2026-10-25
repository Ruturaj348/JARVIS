/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — tasks.js
   Task management (per-date) + the Upcoming Events panel derived from the
   same data. Persistence goes through J.Storage; every mutation is also
   dispatched to the integration bridge as jarvis:task:update, and inbound
   host updates are merged back.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var listEl, emptyEl, countEl, dateLabelEl, formEl, inputEl, errorEl, addBtn, cancelBtn;
  var eventsListEl, eventsEmptyEl, eventsViewAllBtn;

  function publicTask(item, iso) {
    return { id: item.id, text: item.text, done: item.done, date: iso, createdAt: item.createdAt };
  }

  J.Tasks = {
    store: {},          /* { 'YYYY-MM-DD': [ {id,text,done,createdAt} ] } */
    selectedIso: null,

    init: function () {
      listEl = U.byId('taskList');
      emptyEl = U.byId('taskEmpty');
      countEl = U.byId('taskCount');
      dateLabelEl = U.byId('taskDateLabel');
      formEl = U.byId('taskForm');
      inputEl = U.byId('taskInput');
      errorEl = U.byId('taskError');
      addBtn = U.byId('taskAddBtn');
      cancelBtn = U.byId('taskCancel');
      eventsListEl = U.byId('eventsList');
      eventsEmptyEl = U.byId('eventsEmpty');
      eventsViewAllBtn = U.byId('eventsViewAll');

      if (eventsViewAllBtn) {
        eventsViewAllBtn.addEventListener('click', function () { self._viewAllEvents(); });
      }

      this.store = this._sanitize(J.Storage.get('tasks', {}));
      this.selectedIso = U.isoDate(new Date());

      var self = this;

      if (addBtn) addBtn.addEventListener('click', function () { self._openForm(); });
      if (cancelBtn) cancelBtn.addEventListener('click', function () { self._closeForm(); });
      if (formEl) {
        formEl.addEventListener('submit', function (e) {
          e.preventDefault();
          var res = self.add(self.selectedIso, inputEl.value);
          if (!res.ok) {
            self._showError(res.error);
            return;
          }
          inputEl.value = '';
          self._closeForm();
          J.Toast.show('Task added.', 'success');
        });
      }
      if (inputEl) {
        inputEl.addEventListener('input', function () { self._showError(null); });
      }

      /* Row actions (complete / edit / delete) via delegation. */
      if (listEl) {
        listEl.addEventListener('click', function (e) {
          var li = e.target.closest('.task');
          if (!li) return;
          var id = li.dataset.id;
          if (e.target.closest('.task-check')) {
            self.toggle(self.selectedIso, id);
          } else if (e.target.closest('.task-del')) {
            self._confirmDelete(id);
          } else if (e.target.closest('.task-edit')) {
            self._beginEdit(li, id);
          }
        });
        listEl.addEventListener('dblclick', function (e) {
          var li = e.target.closest('.task');
          if (li && e.target.classList.contains('task-text')) self._beginEdit(li, li.dataset.id);
        });
      }

      J.bus.on('date:selected', function (e) {
        self.selectedIso = e.iso;
        self.refresh();
      });

      /* Host-driven updates. */
      J.Bridge.on(J.Bridge.EVENTS.TASK_UPDATE, function (payload) {
        self.applyHostUpdate(payload);
      });

      this.refresh();
      this.renderEvents();
    },

    /* ---------------- store API (DOM-independent) ---------------- */

    listFor: function (iso) {
      var arr = this.store[iso];
      if (!arr) return [];
      /* open tasks first, then by creation time */
      return arr.slice().sort(function (a, b) {
        if (a.done !== b.done) return a.done ? 1 : -1;
        return a.createdAt - b.createdAt;
      });
    },

    countFor: function (iso) { return (this.store[iso] || []).length; },

    datesWithTasks: function () {
      var out = {};
      Object.keys(this.store).forEach(function (iso) {
        if (Array.isArray(J.Tasks.store[iso]) && J.Tasks.store[iso].length) {
          out[iso] = J.Tasks.store[iso].length;
        }
      });
      return out;
    },

    _validateText: function (text) {
      var t = String(text == null ? '' : text).trim();
      if (!t) return { ok: false, error: 'Task description is required.' };
      if (t.length > 200) return { ok: false, error: 'Keep tasks under 200 characters.' };
      return { ok: true, text: t };
    },

    add: function (iso, text) {
      var v = this._validateText(text);
      if (!v.ok) return v;
      var item = { id: U.uid(), text: v.text, done: false, createdAt: Date.now() };
      if (!Array.isArray(this.store[iso])) this.store[iso] = [];
      this.store[iso].push(item);
      this._commit(iso, { action: 'add', task: publicTask(item, iso) });
      return { ok: true, task: item };
    },

    toggle: function (iso, id) {
      var item = this._find(iso, id);
      if (!item) return { ok: false, error: 'Task not found.' };
      item.done = !item.done;
      item.doneAt = item.done ? Date.now() : null;
      this._commit(iso, { action: 'complete', task: publicTask(item, iso) });
      return { ok: true };
    },

    rename: function (iso, id, text) {
      var item = this._find(iso, id);
      if (!item) return { ok: false, error: 'Task not found.' };
      var v = this._validateText(text);
      if (!v.ok) return v;
      item.text = v.text;
      this._commit(iso, { action: 'update', task: publicTask(item, iso) });
      return { ok: true };
    },

    remove: function (iso, id) {
      var arr = this.store[iso];
      if (!Array.isArray(arr)) return { ok: false, error: 'Task not found.' };
      var idx = arr.findIndex(function (t) { return t.id === id; });
      if (idx === -1) return { ok: false, error: 'Task not found.' };
      var removed = arr.splice(idx, 1)[0];
      if (!arr.length) delete this.store[iso];
      this._commit(iso, { action: 'delete', task: publicTask(removed, iso) });
      return { ok: true };
    },

    /* Merge host-side updates (documented contract, see INTEGRATION.md). */
    applyHostUpdate: function (payload) {
      if (!payload || typeof payload !== 'object' || !payload.task) return;
      var t = payload.task;
      if (typeof t.date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(t.date)) return;
      var iso = t.date;
      if (!Array.isArray(this.store[iso])) this.store[iso] = [];

      if (payload.action === 'add') {
        if (!t.id || this._find(iso, t.id)) return;
        this.store[iso].push({
          id: String(t.id), text: String(t.text || '').slice(0, 200),
          done: !!t.done, createdAt: Number(t.createdAt) || Date.now()
        });
      } else if (payload.action === 'update' || payload.action === 'complete') {
        var item = this._find(iso, t.id);
        if (!item) return;
        if (typeof t.text === 'string' && t.text.trim()) item.text = t.text.trim().slice(0, 200);
        if (payload.action === 'complete' || typeof t.done === 'boolean') item.done = !!t.done;
      } else if (payload.action === 'delete') {
        var arr = this.store[iso];
        var idx = arr.findIndex(function (x) { return x.id === t.id; });
        if (idx !== -1) arr.splice(idx, 1);
        if (!arr.length) delete this.store[iso];
      } else {
        return;
      }
      J.bus.emit('tasks:changed', { iso: iso, source: 'host' });
    },

    /* ---------------- internals ---------------- */

    _find: function (iso, id) {
      var arr = this.store[iso];
      if (!Array.isArray(arr)) return null;
      return arr.find(function (t) { return t.id === id; }) || null;
    },

    _sanitize: function (raw) {
      var out = {};
      if (!raw || typeof raw !== 'object') return out;
      Object.keys(raw).forEach(function (iso) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(iso) || !Array.isArray(raw[iso])) return;
        var arr = [];
        raw[iso].forEach(function (t) {
          if (!t || typeof t !== 'object' || typeof t.text !== 'string') return;
          arr.push({
            id: String(t.id || U.uid()),
            text: t.text.slice(0, 200),
            done: !!t.done,
            createdAt: Number(t.createdAt) || Date.now(),
            doneAt: t.doneAt || null
          });
        });
        if (arr.length) out[iso] = arr;
      });
      return out;
    },

    _commit: function (iso, bridgePayload) {
      J.Storage.set('tasks', this.store);
      J.bus.emit('tasks:changed', { iso: iso, source: 'ui' });
      J.Bridge.send(J.Bridge.EVENTS.TASK_UPDATE, bridgePayload);
      this.refresh(); /* keep the visible list/count in sync */
    },

    /* ---------------- rendering ---------------- */

    refresh: function () {
      if (!listEl) return;
      var iso = this.selectedIso;
      var items = this.listFor(iso);
      var todayIso = U.isoDate(new Date());

      var label = iso === todayIso ? "Today's Tasks"
        : 'Tasks \u00B7 ' + U.MONTHS_SHORT[new Date(iso + 'T12:00:00').getMonth()] + ' ' +
          new Date(iso + 'T12:00:00').getDate();
      if (dateLabelEl) dateLabelEl.textContent = label;
      if (countEl) countEl.textContent = String(items.length);

      listEl.innerHTML = '';
      emptyEl.hidden = items.length > 0;
      listEl.hidden = items.length === 0;

      var self = this;
      items.forEach(function (t) {
        var li = U.el('li', { class: 'task' + (t.done ? ' done' : ''), 'data-id': t.id });
        var check = U.el('button', {
          class: 'task-check', type: 'button',
          'aria-label': t.done ? 'Mark task as not done' : 'Mark task as done',
          'aria-pressed': t.done ? 'true' : 'false',
          html: '<svg class="icon"><use href="#i-check"></use></svg>'
        });
        var text = U.el('span', { class: 'task-text', title: 'Double-click to edit', text: t.text });
        var actions = U.el('div', { class: 'task-actions' },
          U.el('button', {
            class: 'icon-act task-edit', type: 'button', 'aria-label': 'Edit task', title: 'Edit',
            html: '<svg class="icon"><use href="#i-pencil"></use></svg>'
          }),
          U.el('button', {
            class: 'icon-act danger task-del', type: 'button', 'aria-label': 'Delete task', title: 'Delete',
            html: '<svg class="icon"><use href="#i-trash"></use></svg>'
          })
        );
        li.appendChild(check); li.appendChild(text); li.appendChild(actions);
        li._task = t;
        listEl.appendChild(li);
      });

      void self;
      this.renderEvents();
    },

    _showError: function (msg) {
      if (!errorEl) return;
      if (msg) { errorEl.textContent = msg; errorEl.hidden = false; }
      else { errorEl.hidden = true; }
    },

    _openForm: function () {
      if (!formEl) return;
      formEl.hidden = false;
      addBtn.hidden = true;
      this._showError(null);
      if (inputEl) { inputEl.focus(); }
    },

    _closeForm: function () {
      if (!formEl) return;
      formEl.hidden = true;
      addBtn.hidden = false;
      if (inputEl) inputEl.value = '';
      this._showError(null);
    },

    _confirmDelete: function (id) {
      var self = this;
      var iso = this.selectedIso; /* capture: the user may change the day while the dialog is open */
      var item = this._find(iso, id);
      if (!item) return;
      if (!J.Settings.values.confirmDeletes) {
        var res0 = this.remove(iso, id);
        if (res0.ok) J.Toast.show('Task deleted.', 'info');
        return;
      }
      J.Dialogs.confirm({
        title: 'Delete task',
        message: 'Delete "' + (item.text.length > 60 ? item.text.slice(0, 60) + '...' : item.text) + '"?',
        confirmLabel: 'Delete'
      }).then(function (yes) {
        if (!yes) return;
        var res = self.remove(iso, id);
        if (res.ok) J.Toast.show('Task deleted.', 'info');
      });
    },

    _beginEdit: function (li, id) {
      var self = this;
      var item = this._find(this.selectedIso, id);
      if (!item || li.querySelector('.task-edit-input')) return;
      var input = U.el('input', { class: 'task-edit-input', type: 'text', value: item.text, maxlength: '200' });
      var textEl = li.querySelector('.task-text');
      if (!textEl) return;
      textEl.replaceWith(input);
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);

      var done = false;
      function finish(save) {
        if (done) return;
        done = true;
        if (save) {
          var res = self.rename(self.selectedIso, id, input.value);
          if (!res.ok) {
            J.Toast.show(res.error, 'error');
            input.focus();
            done = false;
            return;
          }
          J.Toast.show('Task updated.', 'success');
        }
        self.refresh();
      }
      input.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') { e.preventDefault(); finish(true); }
        else if (e.key === 'Escape') { e.preventDefault(); finish(false); }
      });
      input.addEventListener('blur', function () { finish(true); });
    },

    /* ---------------- upcoming events (derived from tasks) ---------------- */

    _upcomingRows: function (days) {
      var today = new Date();
      var rows = [];
      for (var off = 0; off <= days; off++) {
        var d = new Date(today.getFullYear(), today.getMonth(), today.getDate() + off);
        var iso = U.isoDate(d);
        var items = (this.store[iso] || []).filter(function (t) { return !t.done; });
        if (!items.length) continue;
        var when = off === 0 ? 'Today' : off === 1 ? 'Tomorrow'
          : U.MONTHS_SHORT[d.getMonth()] + ' ' + d.getDate();
        rows.push({ iso: iso, when: when, count: items.length, first: items[0].text, items: items });
      }
      return rows;
    },

    _viewAllEvents: function () {
      var rows = this._upcomingRows(30);
      var body = U.el('div');
      if (!rows.length) {
        body.appendChild(U.el('p', {
          class: 'lead',
          text: 'No open tasks in the next 30 days. Events appear here automatically from your calendar tasks.'
        }));
      } else {
        body.appendChild(U.el('p', { class: 'lead', text: 'Open tasks in the next 30 days:' }));
        rows.forEach(function (r) {
          var item = U.el('div', { class: 'note-item' },
            U.el('span', { class: 'event-date', text: r.when }),
            U.el('p', { title: r.items.map(function (t) { return t.text; }).join('\n'),
              text: r.items.map(function (t) { return t.text; }).join('  \u00B7  ') }),
            U.el('time', { text: r.count + (r.count > 1 ? ' tasks' : ' task') })
          );
          body.appendChild(item);
        });
        body.appendChild(U.el('p', {
          class: 'fineprint',
          text: 'Derived from tasks saved in this UI. Events created by the JARVIS host will appear here once task sync is connected.'
        }));
      }
      var actions = U.el('div', { class: 'modal-actions' },
        U.el('button', { class: 'btn btn-ghost', type: 'button', text: 'Close',
          onclick: function () { J.Dialogs.close(); } }));
      body.appendChild(actions);
      J.Dialogs.open({ title: 'Upcoming Events', content: body });
    },

    renderEvents: function () {
      if (!eventsListEl || !eventsEmptyEl) return;
      var rows = this._upcomingRows(14);
      eventsListEl.innerHTML = '';
      if (!rows.length) {
        eventsEmptyEl.hidden = false;
        eventsListEl.hidden = true;
        return;
      }
      eventsEmptyEl.hidden = true;
      eventsListEl.hidden = false;
      rows.slice(0, 4).forEach(function (r) {
        eventsListEl.appendChild(U.el('li', { class: 'event-item' },
          U.el('span', { class: 'event-date', text: r.when }),
          U.el('span', { class: 'event-text', title: r.first, text: r.first }),
          U.el('span', { class: 'event-count', text: r.count + (r.count > 1 ? ' tasks' : ' task') })
        ));
      });
    }
  };
})();
