/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — shortcuts.js
   Website shortcut management: validation, favicon lookup with offline
   fallback, add/edit/remove with duplicate prevention, localStorage
   persistence, and jarvis:shortcut:update bridge sync.

   IMPORTANT (honesty): these shortcuts live inside the JARVIS UI only.
   Adding one here never claims to create an operating-system desktop icon.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var gridEl, editBtn, hintEl;

  /* ------------------------------------------------------- URL validation */

  /**
   * Validate and normalise a website address.
   * Accepts "example.com", "https://example.com/x", "http://localhost:3000".
   * Rejects empty values, unsafe protocols (javascript:, data:, file: ...),
   * hostnames without a dot (unless localhost or an IP), and absurd lengths.
   * Returns { ok:true, url, key, host } or { ok:false, error }.
   */
  function validateUrl(raw) {
    var input = String(raw == null ? '' : raw).trim();
    if (!input) return { ok: false, error: 'Website URL is required.' };
    if (input.length > 2048) return { ok: false, error: 'URL is too long (max 2048 characters).' };

    /* If there is no scheme, assume https. If there IS one, vet it strictly. */
    var hasScheme = /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(input);
    var candidate = hasScheme ? input : 'https://' + input;

    var parsed;
    try {
      parsed = new URL(candidate);
    } catch (e) {
      return { ok: false, error: 'That does not look like a valid website address.' };
    }

    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return {
        ok: false,
        error: 'Protocol "' + parsed.protocol.replace(':', '') + ':" is not allowed. Only http and https websites can be added.'
      };
    }

    var host = parsed.hostname;
    var isLocalhost = host === 'localhost';
    var isIpv4 = /^\d{1,3}(\.\d{1,3}){3}$/.test(host);
    var isIpv6 = host.indexOf(':') !== -1;
    if (!host || (host.indexOf('.') === -1 && !isLocalhost && !isIpv4 && !isIpv6)) {
      return { ok: false, error: 'Enter a full website address, e.g. "example.com".' };
    }

    /* Normalised identity for duplicate detection. */
    var normHost = host.toLowerCase().replace(/^www\./, '');
    var key = normHost + parsed.pathname.replace(/\/+$/, '') + parsed.search;

    return { ok: true, url: parsed.href, key: key, host: normHost };
  }

  function validateName(raw) {
    var n = String(raw == null ? '' : raw).trim();
    if (!n) return { ok: false, error: 'Website name is required.' };
    if (n.length > 40) return { ok: false, error: 'Keep the name under 40 characters.' };
    return { ok: true, name: n };
  }

  /* ---------------------------------------------------------------- module */

  var DEFAULTS = [
    { name: 'Google', url: 'https://www.google.com' },
    { name: 'YouTube', url: 'https://www.youtube.com' },
    { name: 'ChatGPT', url: 'https://chatgpt.com' },
    { name: 'Spotify', url: 'https://open.spotify.com' },
    { name: 'GitHub', url: 'https://github.com' }
  ];

  var lastOpenAt = 0; /* single-click + double-click de-duplication */

  J.Shortcuts = {
    items: [],
    editing: false,

    init: function () {
      gridEl = U.byId('shortcutGrid');
      editBtn = U.byId('scEditBtn');
      hintEl = U.byId('scHint');
      var addBtn = U.byId('shortcutAdd');

      var stored = J.Storage.get('shortcuts', null);
      if (Array.isArray(stored)) {
        this.items = this._sanitize(stored);
      } else {
        this.items = DEFAULTS.map(function (d) {
          var v = validateUrl(d.url);
          return { id: U.uid(), name: d.name, url: v.url, key: v.key, host: v.host };
        });
        J.Storage.set('shortcuts', this.items);
      }

      if (addBtn) addBtn.addEventListener('click', function () { J.Shortcuts.openAddDialog(); });

      if (editBtn) {
        editBtn.addEventListener('click', function () {
          J.Shortcuts.editing = !J.Shortcuts.editing;
          editBtn.textContent = J.Shortcuts.editing ? 'Done' : 'Edit';
          editBtn.setAttribute('aria-pressed', J.Shortcuts.editing ? 'true' : 'false');
          if (hintEl) {
            hintEl.textContent = J.Shortcuts.editing
              ? 'Edit mode: use the pencil to rename or the cross to remove a shortcut.'
              : 'Click a card to open the site. Double-click works too.';
          }
          J.Shortcuts.render();
        });
      }

      if (gridEl) {
        gridEl.addEventListener('click', function (e) {
          var card = e.target.closest('.sc-card');
          if (!card || !card.dataset.id) return;
          var act = e.target.closest('[data-sc-act]');
          if (act) {
            e.stopPropagation();
            var id = card.dataset.id;
            if (act.dataset.scAct === 'open') J.Shortcuts.open(id);
            else if (act.dataset.scAct === 'edit') J.Shortcuts.openEditDialog(id);
            else if (act.dataset.scAct === 'remove') J.Shortcuts._confirmRemove(id);
            return;
          }
          if (J.Shortcuts.editing) {
            J.Shortcuts.openEditDialog(card.dataset.id);
          } else {
            J.Shortcuts.open(card.dataset.id);
          }
        });
        gridEl.addEventListener('dblclick', function (e) {
          var card = e.target.closest('.sc-card');
          if (!card || card.classList.contains('sc-add') || J.Shortcuts.editing) return;
          J.Shortcuts.open(card.dataset.id);
        });
        gridEl.addEventListener('keydown', function (e) {
          if (e.key !== 'Enter' && e.key !== ' ') return;
          var card = e.target.closest('.sc-card');
          if (!card || !card.dataset.id || J.Shortcuts.editing) return;
          e.preventDefault();
          J.Shortcuts.open(card.dataset.id);
        });
      }

      J.Bridge.on(J.Bridge.EVENTS.SHORTCUT_UPDATE, function (payload) {
        J.Shortcuts.applyHostUpdate(payload);
      });

      this.render();
    },

    /* ------------------------------------------------------------- store */

    _sanitize: function (arr) {
      var out = [];
      var seen = {};
      arr.forEach(function (it) {
        if (!it || typeof it !== 'object') return;
        var n = validateName(it.name);
        var v = validateUrl(it.url);
        if (!n.ok || !v.ok) return;
        if (seen[v.key]) return;
        seen[v.key] = true;
        out.push({ id: String(it.id || U.uid()), name: n.name, url: v.url, key: v.key, host: v.host });
      });
      return out;
    },

    save: function () { J.Storage.set('shortcuts', this.items); },

    /**
     * Create or update a shortcut. Returns {ok, shortcut?} or {ok:false, error}.
     * Duplicate website addresses (normalised) are rejected.
     */
    addOrUpdate: function (data) {
      var n = validateName(data.name);
      if (!n.ok) return { ok: false, error: n.error, field: 'name' };
      var v = validateUrl(data.url);
      if (!v.ok) return { ok: false, error: v.error, field: 'url' };

      var dupe = this.items.find(function (it) {
        return it.key === v.key && it.id !== data.id;
      });
      if (dupe) {
        return { ok: false, error: '"' + dupe.name + '" already points to this website.', field: 'url', dupeId: dupe.id };
      }

      var existing = data.id ? this.items.find(function (it) { return it.id === data.id; }) : null;
      var action;
      if (existing) {
        existing.name = n.name; existing.url = v.url; existing.key = v.key; existing.host = v.host;
        action = 'update';
      } else {
        this.items.push({ id: U.uid(), name: n.name, url: v.url, key: v.key, host: v.host });
        action = 'add';
      }
      this.save();
      this.render();
      var target = existing || this.items[this.items.length - 1];
      J.Bridge.send(J.Bridge.EVENTS.SHORTCUT_UPDATE, {
        action: action,
        shortcut: { id: target.id, name: target.name, url: target.url }
      });
      return { ok: true, shortcut: target };
    },

    remove: function (id) {
      var idx = this.items.findIndex(function (it) { return it.id === id; });
      if (idx === -1) return { ok: false };
      var removed = this.items.splice(idx, 1)[0];
      this.save();
      this.render();
      J.Bridge.send(J.Bridge.EVENTS.SHORTCUT_UPDATE, {
        action: 'delete',
        shortcut: { id: removed.id, name: removed.name, url: removed.url }
      });
      return { ok: true };
    },

    applyHostUpdate: function (payload) {
      if (!payload || typeof payload !== 'object' || !payload.shortcut) return;
      var s = payload.shortcut;
      if (payload.action === 'add') {
        var v = validateUrl(s.url);
        var n = validateName(s.name);
        if (!v.ok || !n.ok) return;
        if (this.items.some(function (it) { return it.key === v.key; })) return;
        this.items.push({ id: String(s.id || U.uid()), name: n.name, url: v.url, key: v.key, host: v.host });
      } else if (payload.action === 'update') {
        var it = this.items.find(function (x) { return x.id === s.id; });
        if (!it) return;
        var nv = validateUrl(s.url);
        var nn = validateName(s.name);
        if (!nv.ok || !nn.ok) return;
        it.name = nn.name; it.url = nv.url; it.key = nv.key; it.host = nv.host;
      } else if (payload.action === 'delete') {
        this.items = this.items.filter(function (x) { return x.id !== String(s.id); });
      } else {
        return;
      }
      this.save();
      this.render();
    },

    /* ------------------------------------------------------------- open */

    open: function (id) {
      var it = this.items.find(function (x) { return x.id === id; });
      if (!it) return;
      var now = Date.now();
      if (now - lastOpenAt < 500) return; /* swallow the click that precedes a dblclick */
      lastOpenAt = now;
      window.open(it.url, '_blank', 'noopener');
      J.Toast.show('Opening ' + it.name + ' in a new tab...', 'info');
    },

    _confirmRemove: function (id) {
      var self = this;
      var it = this.items.find(function (x) { return x.id === id; });
      if (!it) return;
      if (!J.Settings.values.confirmDeletes) {
        if (this.remove(id).ok) J.Toast.show('Shortcut removed.', 'info');
        return;
      }
      J.Dialogs.confirm({
        title: 'Remove shortcut',
        message: 'Remove "' + it.name + '" from your JARVIS website shortcuts?',
        confirmLabel: 'Remove'
      }).then(function (yes) {
        if (yes && self.remove(id).ok) J.Toast.show('Shortcut removed.', 'info');
      });
    },

    /* ------------------------------------------------------------ dialogs */

    openAddDialog: function () { this._shortcutDialog(null); },

    openEditDialog: function (id) {
      var it = this.items.find(function (x) { return x.id === id; });
      if (it) this._shortcutDialog(it);
    },

    _shortcutDialog: function (existing) {
      var self = this;
      var err = U.el('p', { class: 'field-error', hidden: 'hidden', role: 'alert' });

      var nameField = U.el('div', { class: 'field' },
        U.el('label', { for: 'scName', text: 'Website name' }));
      var nameInput = U.el('input', {
        type: 'text', id: 'scName', maxlength: '40',
        placeholder: 'e.g. Documentation',
        value: existing ? existing.name : ''
      });
      nameField.appendChild(nameInput);

      var urlField = U.el('div', { class: 'field' },
        U.el('label', { for: 'scUrl', text: 'Website address' }));
      var urlInput = U.el('input', {
        type: 'text', id: 'scUrl', inputmode: 'url', spellcheck: 'false',
        placeholder: 'e.g. example.com or https://example.com',
        value: existing ? existing.url : ''
      });
      urlField.appendChild(urlInput);
      urlField.appendChild(U.el('p', {
        class: 'hint',
        text: 'http and https only. Unsafe protocols like javascript: are rejected.'
      }));

      var preview = U.el('div', {
        class: 'field',
        html: '<span class="hint">Icon preview</span>'
      });
      var previewIcon = U.el('span', { class: 'sc-icon', style: 'width:34px;height:34px;' });
      preview.appendChild(previewIcon);

      function updatePreview() {
        var v = validateUrl(urlInput.value);
        previewIcon.innerHTML = '';
        if (!v.ok) {
          previewIcon.textContent = '?';
          previewIcon.style.color = '';
          return;
        }
        previewIcon.style.color = '';
        var img = document.createElement('img');
        img.alt = '';
        img.referrerPolicy = 'no-referrer';
        img.src = 'https://www.google.com/s2/favicons?domain=' + encodeURIComponent(v.host) + '&sz=64';
        img.addEventListener('error', function () {
          img.remove();
          previewIcon.textContent = (nameInput.value.trim()[0] || v.host[0] || '?').toUpperCase();
        });
        previewIcon.appendChild(img);
      }
      urlInput.addEventListener('input', U.debounce(updatePreview, 250));
      nameInput.addEventListener('input', function () { err.hidden = true; });
      urlInput.addEventListener('input', function () { err.hidden = true; });

      function save() {
        var res = self.addOrUpdate({
          id: existing ? existing.id : undefined,
          name: nameInput.value,
          url: urlInput.value
        });
        if (!res.ok) {
          err.textContent = res.error;
          err.hidden = false;
          (res.field === 'name' ? nameInput : urlInput).focus();
          return;
        }
        J.Dialogs.close();
        J.Toast.show(existing ? 'Shortcut updated.' : 'Shortcut added to JARVIS (UI only).', 'success');
      }

      nameInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); save(); } });
      urlInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); save(); } });

      var actions = U.el('div', { class: 'modal-actions' },
        U.el('button', { class: 'btn btn-ghost', type: 'button', text: 'Cancel', onclick: function () { J.Dialogs.close(); } }),
        U.el('button', { class: 'btn btn-primary', type: 'button', text: existing ? 'Save changes' : 'Add shortcut', onclick: save })
      );

      J.Dialogs.open({
        title: existing ? 'Edit website shortcut' : 'Add website shortcut',
        content: U.el('div', null,
          U.el('p', {
            class: 'lead',
            text: 'Shortcuts appear inside this JARVIS interface. Adding one here does not create an operating-system desktop icon.'
          }),
          nameField, urlField, preview, err, actions),
        onOpen: function () { nameInput.focus(); }
      });
      updatePreview();
    },

    /* ------------------------------------------------------------ render */

    render: function () {
      if (!gridEl) return;
      var self = this;
      gridEl.innerHTML = '';

      this.items.forEach(function (it) {
        var card = U.el('div', {
          class: 'sc-card' + (self.editing ? ' sc-editing' : ''),
          role: 'button',
          tabindex: '0',
          'data-id': it.id,
          'aria-label': it.name + ' — ' + it.host + (self.editing ? ' (edit mode)' : '. Press Enter to open.')
        });

        var icon = U.el('span', { class: 'sc-icon', 'aria-hidden': 'true' });
        var img = document.createElement('img');
        img.alt = '';
        img.referrerPolicy = 'no-referrer';
        img.loading = 'lazy';
        img.src = 'https://www.google.com/s2/favicons?domain=' + encodeURIComponent(it.host) + '&sz=64';
        img.addEventListener('error', function () {
          img.remove();
          var hue = 0;
          for (var i = 0; i < it.host.length; i++) hue = (hue * 31 + it.host.charCodeAt(i)) % 360;
          icon.style.background = 'hsla(' + hue + ', 70%, 45%, 0.35)';
          icon.style.borderColor = 'hsla(' + hue + ', 70%, 60%, 0.5)';
          icon.textContent = (it.name[0] || '?').toUpperCase();
        });
        icon.appendChild(img);

        var actions = U.el('span', { class: 'sc-actions' });
        actions.appendChild(U.el('button', {
          class: 'icon-act', type: 'button', 'data-sc-act': 'open',
          'aria-label': 'Open ' + it.name, title: 'Open',
          html: '<svg class="icon"><use href="#i-ext"></use></svg>'
        }));
        actions.appendChild(U.el('button', {
          class: 'icon-act', type: 'button', 'data-sc-act': 'edit',
          'aria-label': 'Edit ' + it.name, title: 'Edit',
          html: '<svg class="icon"><use href="#i-pencil"></use></svg>'
        }));
        actions.appendChild(U.el('button', {
          class: 'icon-act danger', type: 'button', 'data-sc-act': 'remove',
          'aria-label': 'Remove ' + it.name, title: 'Remove',
          html: '<svg class="icon"><use href="#i-x"></use></svg>'
        }));

        card.appendChild(icon);
        card.appendChild(U.el('span', { class: 'sc-name', text: it.name }));
        card.appendChild(U.el('span', { class: 'sc-host', text: it.host }));
        card.appendChild(actions);
        gridEl.appendChild(card);
      });
    }
  };

  J.validateUrl = validateUrl;
})();
