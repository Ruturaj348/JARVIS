/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — core.js
   Namespace, utilities, event bus, storage layer, toasts, dialog system.
   Everything hangs off the single global `window.JARVIS` namespace.
   ========================================================================== */
(function () {
  'use strict';

  var J = (window.JARVIS = window.JARVIS || {});
  J.version = '1.0.0';

  /* ---------------------------------------------------------------- utils */
  var U = (J.utils = {});

  U.qs = function (sel, root) { return (root || document).querySelector(sel); };
  U.qsa = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  U.byId = function (id) { return document.getElementById(id); };

  U.escapeHtml = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  U.uid = function () {
    return 'id-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 9);
  };

  U.clamp = function (n, a, b) { return Math.min(b, Math.max(a, n)); };
  U.pad2 = function (n) { return String(n).padStart(2, '0'); };

  U.MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December'];
  U.MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  U.DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

  U.fmtTime12 = function (d) {
    var h = d.getHours(), m = U.pad2(d.getMinutes());
    var ampm = h >= 12 ? 'PM' : 'AM';
    h = h % 12; if (h === 0) h = 12;
    return h + ':' + m + ' ' + ampm;
  };

  U.fmtDateNav = function (d) {
    var days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    return days[d.getDay()] + ', ' + U.pad2(d.getDate()) + ' ' + U.MONTHS_SHORT[d.getMonth()] + ' ' + d.getFullYear();
  };

  U.isoDate = function (d) {
    return d.getFullYear() + '-' + U.pad2(d.getMonth() + 1) + '-' + U.pad2(d.getDate());
  };

  U.debounce = function (fn, ms) {
    var t;
    return function () {
      var args = arguments, self = this;
      clearTimeout(t);
      t = setTimeout(function () { fn.apply(self, args); }, ms);
    };
  };

  U.reducedMotion = function () {
    if (document.documentElement.classList.contains('reduce-motion')) return true;
    return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  };

  /* DOM builder: el('div', {class:'x', text:'hi', html:...}, child, child...) */
  U.el = function (tag, attrs) {
    var node = document.createElement(tag);
    var children = Array.prototype.slice.call(arguments, 2);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v == null) return;
        if (k === 'class') node.className = v;
        else if (k === 'text') node.textContent = v;
        else if (k === 'html') node.innerHTML = v; /* trusted static markup only */
        else if (k.indexOf('on') === 0 && typeof v === 'function') node.addEventListener(k.slice(2), v);
        else node.setAttribute(k, v);
      });
    }
    children.forEach(function (c) { if (c != null) node.appendChild(c); });
    return node;
  };

  /* ------------------------------------------------------------- event bus */
  var busMap = new Map();

  J.bus = {
    on: function (evt, fn) {
      if (!busMap.has(evt)) busMap.set(evt, new Set());
      busMap.get(evt).add(fn);
      return function () { J.bus.off(evt, fn); };
    },
    off: function (evt, fn) {
      var set = busMap.get(evt);
      if (set) set.delete(fn);
    },
    emit: function (evt, data) {
      var set = busMap.get(evt);
      if (!set) return;
      set.forEach(function (fn) {
        try { fn(data); } catch (e) { console.error('[jarvis bus] handler error for "' + evt + '":', e); }
      });
    }
  };

  /* ------------------------------------------------- storage (persistence) */
  /* Small, isolated localStorage wrapper. Swap this object out to connect
     the real JARVIS runtime persistence later (see INTEGRATION.md).        */
  var PREFIX = 'jarvis.normal.v1.';

  J.Storage = {
    PREFIX: PREFIX,
    available: (function () {
      try {
        var k = PREFIX + '__probe';
        localStorage.setItem(k, '1');
        localStorage.removeItem(k);
        return true;
      } catch (e) { return false; }
    })(),
    get: function (key, fallback) {
      try {
        var raw = localStorage.getItem(PREFIX + key);
        if (raw === null) return fallback;
        return JSON.parse(raw);
      } catch (e) {
        console.warn('[jarvis storage] read failed for "' + key + '":', e);
        return fallback;
      }
    },
    set: function (key, value) {
      try {
        localStorage.setItem(PREFIX + key, JSON.stringify(value));
        return true;
      } catch (e) {
        console.warn('[jarvis storage] write failed for "' + key + '":', e);
        return false;
      }
    },
    remove: function (key) {
      try { localStorage.removeItem(PREFIX + key); } catch (e) { /* ignore */ }
    },
    clearAll: function () {
      var removed = 0;
      try {
        var kill = [];
        for (var i = 0; i < localStorage.length; i++) {
          var k = localStorage.key(i);
          if (k && k.indexOf(PREFIX) === 0) kill.push(k);
        }
        kill.forEach(function (k) { localStorage.removeItem(k); removed++; });
      } catch (e) { /* ignore */ }
      return removed;
    }
  };

  /* ------------------------------------------------------------- toasts */
  J.Toast = {
    root: null,
    init: function () { this.root = U.byId('toastRoot'); },
    show: function (message, kind) {
      kind = kind || 'info';
      if (!this.root) { console.info('[jarvis toast:' + kind + ']', message); return; }
      var t = U.el('div', { class: 'toast toast-' + kind, role: 'status', text: String(message) });
      this.root.appendChild(t);
      requestAnimationFrame(function () { t.classList.add('is-in'); });
      setTimeout(function () {
        t.classList.remove('is-in');
        setTimeout(function () { t.remove(); }, 320);
      }, 3600);
    }
  };

  /* ------------------------------------------------------------ dialogs */
  J.Dialogs = {
    overlay: null, box: null, titleEl: null, bodyEl: null, closeBtn: null,
    lastFocus: null, isOpen: false,

    init: function () {
      var self = this;
      this.overlay = U.byId('modalOverlay');
      this.box = U.byId('modalBox');
      this.titleEl = U.byId('modalTitle');
      this.bodyEl = U.byId('modalBody');
      this.closeBtn = U.byId('modalClose');
      if (!this.overlay) return;

      this.closeBtn.addEventListener('click', function () { self.close(); });
      this.overlay.addEventListener('mousedown', function (e) {
        if (e.target === self.overlay) self.close();
      });
      document.addEventListener('keydown', function (e) {
        if (!self.isOpen) return;
        if (e.key === 'Escape') { e.preventDefault(); self.close(); }
        if (e.key === 'Tab') self._trapTab(e);
      });
    },

    open: function (opts) {
      if (!this.overlay) return;
      opts = opts || {};
      this.lastFocus = document.activeElement;
      this.titleEl.textContent = opts.title || 'Dialog';
      this.bodyEl.innerHTML = '';
      if (typeof opts.content === 'string') {
        /* Callers pass strings only for trusted static markup. */
        this.bodyEl.innerHTML = opts.content;
      } else if (opts.content) {
        this.bodyEl.appendChild(opts.content);
      }
      this.overlay.hidden = false;
      this.isOpen = true;

      var focusTarget = this.bodyEl.querySelector('[autofocus]') ||
        this.bodyEl.querySelector('input, textarea, select, button, [tabindex]') ||
        this.closeBtn;
      if (focusTarget) setTimeout(function () { focusTarget.focus(); }, 30);

      J.bus.emit('dialog:opened', { title: opts.title || '' });
      if (typeof opts.onOpen === 'function') opts.onOpen(this.bodyEl);
    },

    close: function () {
      if (!this.overlay || !this.isOpen) return;
      this.overlay.hidden = true;
      this.isOpen = false;
      this.bodyEl.innerHTML = '';
      if (this.lastFocus && typeof this.lastFocus.focus === 'function') {
        try { this.lastFocus.focus(); } catch (e) { /* ignore */ }
      }
      J.bus.emit('dialog:closed', {});
    },

    _trapTab: function (e) {
      var focusables = U.qsa(
        'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
        this.box
      ).filter(function (n) { return !n.disabled && n.offsetParent !== null; });
      if (!focusables.length) return;
      var first = focusables[0];
      var last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault(); last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault(); first.focus();
      }
    },

    /* Promise-based confirmation for destructive actions. */
    confirm: function (opts) {
      opts = opts || {};
      var self = this;
      return new Promise(function (resolve) {
        var msg = U.el('p', { class: 'lead', text: opts.message || 'Are you sure?' });
        var actions = U.el('div', { class: 'modal-actions' });
        var cancel = U.el('button', {
          class: 'btn btn-ghost', type: 'button', text: opts.cancelLabel || 'Cancel',
          onclick: function () { settle(false); }
        });
        var ok = U.el('button', {
          class: 'btn ' + (opts.danger === false ? 'btn-primary' : 'btn-danger'),
          type: 'button', text: opts.confirmLabel || 'Delete',
          onclick: function () { settle(true); }
        });
        actions.appendChild(cancel); actions.appendChild(ok);
        var wrap = U.el('div', null, msg, actions);
        var settled = false;
        function settle(v) { if (!settled) { settled = true; self.close(); resolve(v); } }

        self.open({
          title: opts.title || 'Please confirm',
          content: wrap,
          onOpen: function (body) {
            /* Escape / overlay-close also resolves as "cancelled". */
            var unSub = J.bus.on('dialog:closed', function () {
              unSub(); settle(false);
            });
          }
        });
      });
    }
  };

  /* ----------------------------------------------- settings (defaults only) */
  /* app.js extends this with load/save/open(); defaults live here so that
     feature modules can read values even in the test harness.              */
  J.Settings = {
    values: {
      demoMetrics: true,
      sampleNews: true,
      confirmDeletes: true,
      reduceMotion: false,
      newsNotificationsEnabled: false,
      userName: 'Sir'
    },
    load: function () {},
    save: function () {},
    open: function () {
      if (J.Toast) J.Toast.show('Settings are not initialised yet.', 'warn');
    }
  };
})();
