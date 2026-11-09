/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — quickActions.js
   The 10 quick-shortcut cards + their dialogs. Desktop-level operations
   (launching apps, opening files) are never executed from the browser —
   they are dispatched to the documented JARVIS host adapters instead.
   Also hosts the Settings dialog and a fully working local calculator.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  /* ------------------------------------------------------------------ app /
     file launch adapters — honest host integration points */
  function hostLaunchDialog(title, intro, eventName, placeholder, payloadBuilder) {
    var lead = U.el('p', { class: 'lead', text: intro });
    var field = U.el('div', { class: 'field' });
    var input = U.el('input', { type: 'text', placeholder: placeholder, 'aria-label': title });
    field.appendChild(input);
    var schema = U.el('pre', { class: 'event-schema', text: 'event: ' + eventName });
    var fine = U.el('p', {
      class: 'fineprint',
      text: 'For security, the browser frontend never executes operating-system commands. The JARVIS host receives this event and decides what is allowed to run.'
    });
    var actions = U.el('div', { class: 'modal-actions' },
      U.el('button', { class: 'btn btn-ghost', type: 'button', text: 'Cancel', onclick: function () { J.Dialogs.close(); } }),
      U.el('button', {
        class: 'btn btn-primary', type: 'button', text: 'Send to JARVIS host',
        onclick: function () {
          var payload = payloadBuilder(input.value.trim());
          J.Bridge.send(eventName, payload);
          J.Toast.show('Request dispatched to the JARVIS host adapter (' + eventName + ').', 'info');
          J.Dialogs.close();
        }
      })
    );
    J.Dialogs.open({
      title: title,
      content: U.el('div', null, lead, field, schema, fine, actions),
      onOpen: function () { input.focus(); }
    });
  }

  /* ---------------------------------------------------------------- search */
  function searchDialog() {
    var lead = U.el('p', { class: 'lead', text: 'Search the web with Google. Results open in a new browser tab.' });
    var field = U.el('div', { class: 'field' });
    var input = U.el('input', { type: 'text', placeholder: 'What are you looking for?', 'aria-label': 'Search query', autofocus: 'autofocus' });
    field.appendChild(input);
    function go() {
      var q = input.value.trim();
      if (!q) { input.focus(); return; }
      window.open('https://www.google.com/search?q=' + encodeURIComponent(q), '_blank', 'noopener');
      J.Toast.show('Search opened in a new tab.', 'success');
      J.Dialogs.close();
    }
    input.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); go(); } });
    var actions = U.el('div', { class: 'modal-actions' },
      U.el('button', { class: 'btn btn-ghost', type: 'button', text: 'Cancel', onclick: function () { J.Dialogs.close(); } }),
      U.el('button', { class: 'btn btn-primary', type: 'button', text: 'Search', onclick: go })
    );
    J.Dialogs.open({ title: 'Web Search', content: U.el('div', null, lead, field, actions), onOpen: function () { input.focus(); } });
  }

  /* ----------------------------------------------------------------- notes */
  function notesDialog() {
    var lead = U.el('p', { class: 'lead', text: 'Notes are stored locally in this browser profile and survive reloads.' });
    var field = U.el('div', { class: 'field' });
    var ta = U.el('textarea', { placeholder: 'Write a note... (first line becomes the title)', 'aria-label': 'Note text' });
    field.appendChild(ta);
    var err = U.el('p', { class: 'field-error', hidden: 'hidden' });
    var listWrap = U.el('div', null);

    function save() {
      var text = ta.value.trim();
      if (!text) {
        err.textContent = 'Note text is required.';
        err.hidden = false;
        ta.focus();
        return;
      }
      var notes = J.Storage.get('notes', []);
      notes.unshift({ id: U.uid(), text: text.slice(0, 4000), ts: Date.now() });
      J.Storage.set('notes', notes);
      ta.value = '';
      err.hidden = true;
      renderList();
      J.Toast.show('Note saved locally.', 'success');
    }

    function renderList() {
      var notes = J.Storage.get('notes', []);
      listWrap.innerHTML = '';
      if (!notes.length) {
        listWrap.appendChild(U.el('p', { class: 'fineprint', text: 'No notes saved yet.' }));
        return;
      }
      notes.slice(0, 8).forEach(function (n) {
        var firstLine = String(n.text).split('\n')[0] || 'Untitled';
        var d = new Date(n.ts);
        listWrap.appendChild(U.el('div', { class: 'note-item' },
          U.el('p', { title: firstLine, text: firstLine }),
          U.el('time', { text: U.MONTHS_SHORT[d.getMonth()] + ' ' + d.getDate() }),
          U.el('button', {
            class: 'icon-act danger', type: 'button', 'aria-label': 'Delete note',
            html: '<svg class="icon"><use href="#i-trash"></use></svg>',
            onclick: function () {
              J.Storage.set('notes', J.Storage.get('notes', []).filter(function (x) { return x.id !== n.id; }));
              renderList();
              J.Toast.show('Note deleted.', 'info');
            }
          })
        ));
      });
    }

    var actions = U.el('div', { class: 'modal-actions' },
      U.el('button', { class: 'btn btn-ghost', type: 'button', text: 'Close', onclick: function () { J.Dialogs.close(); } }),
      U.el('button', { class: 'btn btn-primary', type: 'button', text: 'Save Note', onclick: save })
    );
    J.Dialogs.open({
      title: 'Create Note',
      content: U.el('div', null, lead, field, err, listWrap, actions),
      onOpen: function () { ta.focus(); }
    });
    renderList();
  }

  /* ------------------------------------------------------------ calculator */
  function calculatorDialog() {
    var display = U.el('div', { class: 'calc-display', text: '0', 'aria-live': 'polite' });
    var grid = U.el('div', { class: 'calc-grid' });

    var st = { acc: null, op: null, cur: '0', fresh: true, err: false };
    var KEYS = [
      ['C', 'clear', 'op'], ['\u00B1', 'neg', 'op'], ['%', 'pct', 'op'], ['\u00F7', 'op/', 'op'],
      ['7', 'd7'], ['8', 'd8'], ['9', 'd9'], ['\u00D7', 'op*', 'op'],
      ['4', 'd4'], ['5', 'd5'], ['6', 'd6'], ['\u2212', 'op-', 'op'],
      ['1', 'd1'], ['2', 'd2'], ['3', 'd3'], ['+', 'op+', 'op'],
      ['0', 'd0'], ['.', 'dot'], ['\u232B', 'back', 'op'], ['=', 'eq', 'eq']
    ];

    function fmt(v) {
      if (typeof v !== 'number' || !isFinite(v)) { st.err = true; return 'Error'; }
      return String(parseFloat(v.toPrecision(12)));
    }
    function apply(a, op, b) {
      switch (op) {
        case '+': return a + b;
        case '-': return a - b;
        case '*': return a * b;
        case '/': return b === 0 ? NaN : a / b;
        default: return b;
      }
    }
    function show() { display.textContent = st.err ? 'Error' : st.cur; }

    function press(k) {
      if (k === 'clear') { st = { acc: null, op: null, cur: '0', fresh: true, err: false }; }
      else if (st.err && k !== 'eq') { st = { acc: null, op: null, cur: '0', fresh: true, err: false }; }
      else if (k.charAt(0) === 'd') {
        var d = k.slice(1);
        if (st.fresh) { st.cur = d === '0' ? '0' : d; st.fresh = false; }
        else if (st.cur.replace('-', '').replace('.', '').length < 14) {
          if (!(d === '0' && st.cur === '0')) st.cur = st.cur === '0' ? d : st.cur + d;
        }
      }
      else if (k === 'dot') {
        if (st.fresh) { st.cur = '0.'; st.fresh = false; }
        else if (st.cur.indexOf('.') === -1) st.cur += '.';
      }
      else if (k.indexOf('op') === 0 && k.length === 3) {
        var op = k.slice(2);
        var val = parseFloat(st.cur);
        if (st.acc === null) st.acc = val;
        else if (!st.fresh) { st.acc = apply(st.acc, st.op, val); st.cur = fmt(st.acc); }
        if (st.err) { show(); return; }
        st.op = op; st.fresh = true;
      }
      else if (k === 'neg') { if (st.cur !== '0') st.cur = st.cur.charAt(0) === '-' ? st.cur.slice(1) : '-' + st.cur; }
      else if (k === 'pct') { st.cur = fmt(parseFloat(st.cur) / 100); }
      else if (k === 'back') {
        if (!st.fresh) st.cur = st.cur.length > 1 ? st.cur.slice(0, -1) : '0';
      }
      else if (k === 'eq') {
        if (st.op !== null && st.acc !== null) {
          st.cur = fmt(apply(st.acc, st.op, parseFloat(st.cur)));
          st.acc = null; st.op = null; st.fresh = true;
        }
      }
      show();
    }

    var keyMap = {
      '/': 'op/', '*': 'op*', '-': 'op-', '+': 'op+',
      'Enter': 'eq', '=': 'eq', 'Backspace': 'back', 'Escape': 'clear',
      '%': 'pct', '.': 'dot'
    };
    function onKey(e) {
      var k = null;
      if (/^[0-9]$/.test(e.key)) k = 'd' + e.key;
      else if (keyMap[e.key]) k = keyMap[e.key];
      if (k) { e.preventDefault(); press(k); }
    }

    KEYS.forEach(function (def) {
      var extra = def[2] ? ' ' + (def[2] === 'eq' ? 'eq' : 'op') : '';
      var cls = 'calc-key' + (def[1] === 'eq' ? ' eq' : def[2] === 'op' ? ' op' : '') + extra;
      grid.appendChild(U.el('button', {
        class: cls, type: 'button', text: def[0],
        onclick: function () { press(def[1]); }
      }));
    });

    J.Dialogs.open({
      title: 'Calculator',
      content: U.el('div', null, display, grid),
      onOpen: function (body) { void body; }
    });

    var unbind = J.bus.on('dialog:closed', function () {
      unbind();
      document.removeEventListener('keydown', onKey, true);
    });
    document.addEventListener('keydown', onKey, true);
  }

  /* -------------------------------------------------------------- settings */
  function settingsDialog() {
    var v = J.Settings.values;

    function syncSetting(key, value) {
      if (!J.Bridge || !J.Bridge.hostAvailable) return;
      fetch('/api/action', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'settings', key: key, value: value })
      }).catch(function () { /* host is optional; local preference still applies */ });
    }

    function check(key, title, sub, sync) {
      var cb = U.el('input', { type: 'checkbox' });
      cb.checked = !!v[key];
      cb.addEventListener('change', function () {
        v[key] = cb.checked;
        J.Settings.save();
        if (sync) syncSetting(key, cb.checked);
        J.bus.emit('settings:changed', { key: key, value: cb.checked });
      });
      return U.el('label', { class: 'field-check' }, cb,
        U.el('span', { class: 'fc-txt' },
          U.el('span', { class: 'fc-title', text: title }),
          U.el('span', { class: 'fc-sub', text: sub })));
    }

    var nameField = U.el('div', { class: 'field' },
      U.el('label', { for: 'setUserName', text: 'Your name (used in the greeting)' }));
    var nameInput = U.el('input', { type: 'text', id: 'setUserName', maxlength: '30', value: v.userName });
    nameField.appendChild(nameInput);
    nameInput.addEventListener('change', function () {
      v.userName = nameInput.value.trim().slice(0, 30) || 'Sir';
      nameInput.value = v.userName;
      J.Settings.save();
      J.bus.emit('settings:changed', { key: 'userName', value: v.userName });
    });

    var danger = U.el('button', {
      class: 'btn btn-danger', type: 'button',
      text: 'Reset all JARVIS UI data',
      onclick: function () {
        J.Dialogs.confirm({
          title: 'Reset all data',
          message: 'This clears every task, shortcut, note and setting saved by this UI in this browser profile. The JARVIS host (if connected) is not affected. Continue?',
          confirmLabel: 'Reset everything'
        }).then(function (yes) {
          if (!yes) return;
          J.Storage.clearAll();
          window.location.reload();
        });
      }
    });

    var content = U.el('div', null,
      U.el('p', {
        class: 'lead',
        text: 'Local UI preferences. Data is stored in this browser profile only (localStorage, prefix jarvis.normal.v1).'
      }),
      nameField,
      check('demoMetrics', 'Show demonstration system metrics', 'CPU / RAM / Disk values are simulated and clearly labelled. Turn off to leave the panel empty until the host provides real telemetry.'),
      check('newsNotificationsEnabled', 'News notifications', 'Off by default: JARVIS never interrupts you with news headlines unless you turn this on.', true),
      check('confirmDeletes', 'Ask for confirmation before deleting', 'Applies to tasks, website shortcuts and notes.'),
      check('reduceMotion', 'Reduce animations', 'Also enabled automatically when your OS requests reduced motion.'),
      U.el('div', { class: 'modal-actions' }, danger)
    );
    J.Dialogs.open({ title: 'Settings', content: content });
  }

  /* ------------------------------------------------------ action registry */
  var ACTIONS = {
    'open-app': function () {
      hostLaunchDialog(
        'Open App — host integration required',
        'Type the name of the application JARVIS should launch. Launching desktop programs is done by the JARVIS host, never by this browser page.',
        J.Bridge.EVENTS.APP_OPEN,
        'e.g. Chrome, Notepad, Spotify',
        function (v) { return { app: v || 'chrome', source: 'ui' }; }
      );
    },
    'search': searchDialog,
    'youtube': function () {
      window.open('https://www.youtube.com', '_blank', 'noopener');
      J.Toast.show('YouTube opened in a new tab.', 'success');
    },
    'create-note': notesDialog,
    'assistant': function () {
      var input = U.byId('composerInput');
      if (input) {
        input.focus();
        J.Toast.show('Assistant focused — type your request or press the microphone.', 'info');
      }
    },
    'open-file': function () {
      hostLaunchDialog(
        'Open File — host integration required',
        'Type the full path of the file JARVIS should open. File access is restricted to the JARVIS host; browsers cannot read your disk.',
        J.Bridge.EVENTS.FILE_OPEN,
        'e.g. C:\\Users\\you\\Documents\\report.docx',
        function (v) { return { path: v, source: 'ui' }; }
      );
    },
    'system-info': function () {
      var p = U.byId('panelSystem');
      if (p) {
        p.scrollIntoView({ block: 'nearest', behavior: U.reducedMotion() ? 'auto' : 'smooth' });
        p.classList.remove('is-flash');
        void p.offsetWidth;
        p.classList.add('is-flash');
        p.classList.remove('is-collapsed');
      }
      J.Toast.show(J.Bridge.hostAvailable
        ? 'Connected to JARVIS host — waiting for real telemetry (jarvis:system:metrics).'
        : 'Metrics shown are demonstration data. Real telemetry arrives with the JARVIS host.', 'info');
    },
    'calculator': calculatorDialog,
    'settings': function () { settingsDialog(); },
    'add-website': function () {
      if (J.Shortcuts) J.Shortcuts.openAddDialog();
    }
  };

  J.QuickActions = {
    init: function () {
      var grid = U.byId('qaGrid');
      if (!grid) return;
      grid.addEventListener('click', function (e) {
        var card = e.target.closest('[data-action]');
        if (!card) return;
        this.run(card.dataset.action);
      }.bind(this));
    },

    run: function (action) {
      var fn = ACTIONS[action];
      if (typeof fn === 'function') fn();
      else console.warn('[jarvis quickactions] unknown action:', action);
    }
  };

  /* Settings dialog entry point (overrides the core.js stub). */
  J.Settings.open = function () { settingsDialog(); };
})();
