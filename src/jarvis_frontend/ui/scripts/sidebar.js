/* JARVIS Sidebar — sidebar.js
   The complete sidebar component: DOM construction, rendering,
   and behavior. Exposes window.JARVIS_SIDEBAR_CORE.
   integration-api.js wraps this into window.JARVIS_SIDEBAR.
   All dynamic text is inserted via textContent (XSS-safe). */
(function (global) {
  'use strict';

  var VERSION = '1.0.0';
  var TABS = ['chat', 'tasks', 'memory', 'tools'];
  var MIC_STATES = ['idle', 'ready', 'listening', 'unavailable', 'error'];
  var CONNECTION_STATES = ['online', 'connecting', 'offline', 'error'];
  var TASK_STATES = ['queued', 'running', 'done', 'failed'];
  var MAX_MESSAGES_DEFAULT = 300;

  var MIC_LABELS = {
    idle: 'Microphone: not connected',
    ready: 'Microphone: ready — click to request listening',
    listening: 'Microphone: listening — click to request stop',
    unavailable: 'Microphone: unavailable',
    error: 'Microphone: error'
  };

  var STATUS_DEFAULTS = {
    online: 'Online', connecting: 'Connecting…',
    offline: 'Offline', error: 'Connection error'
  };

  /* ---------------- module state ---------------- */
  var mounted = false;
  var opts = null;
  var state = null;
  var stateUnsub = null;
  var rootEl = null;
  var els = {};
  var handlers = {
    messageSubmit: new Set(), cancel: new Set(), micToggle: new Set(),
    quickAction: new Set(), tabChange: new Set(), pinChange: new Set(),
    minimizeChange: new Set(), open: new Set(), close: new Set()
  };
  var docListeners = [];
  var timers = new Set();
  var msgCounter = 0;
  var toastSeq = 0;
  var logoCount = 0;
  var typingEl = null;
  var prevFocus = null;
  var tasks = new Map();
  var quickActions = null;

  /* ---------------- helpers ---------------- */
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isReducedMotion() {
    return !!(global.matchMedia && global.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }
  function later(fn, ms) {
    var t = setTimeout(function () { timers.delete(t); fn(); }, ms);
    timers.add(t);
    return t;
  }
  function on(target, type, fn) {
    target.addEventListener(type, fn);
    docListeners.push({ target: target, type: type, fn: fn });
  }
  function fire(name, payload) {
    handlers[name].forEach(function (fn) {
      try { fn(payload); }
      catch (e) { console.error('[JARVIS_SIDEBAR] handler error (' + name + '):', e); }
    });
  }
  function sub(name) {
    return function (fn) {
      if (typeof fn !== 'function') throw new TypeError('[JARVIS_SIDEBAR] on' + name + '() expects a function');
      handlers[name].add(fn);
      return function () { handlers[name].delete(fn); };
    };
  }

  /* ---------------- icons (static inline SVG) ---------------- */
  var ICONS = {
    pin: '<path d="M12 16.5V21"/><path d="M8.5 3h7l-1.2 6.2 2.7 2.6V14H7v-2.2l2.7-2.6z"/>',
    minus: '<path d="M5 12h14"/>',
    x: '<path d="M6 6l12 12"/><path d="M18 6L6 18"/>',
    send: '<path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4 20-7z"/>',
    stop: '<rect x="7" y="7" width="10" height="10" rx="2"/>',
    mic: '<rect x="9" y="2.5" width="6" height="11.5" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v3.5"/>',
    check: '<path d="M4.5 12.5l5 5L19.5 7"/>',
    gauge: '<circle cx="12" cy="13" r="8.5"/><path d="M12 13l4.2-4.2"/>',
    grid: '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    camera: '<rect x="3" y="7.5" width="18" height="12.5" rx="2.5"/><path d="M9 7.5l1.6-2.8h2.8L15 7.5"/><circle cx="12" cy="13.5" r="3.4"/>',
    clipboard: '<rect x="5.5" y="4.5" width="13" height="16.5" rx="2"/><path d="M9 4.5a3 3 0 0 1 6 0"/>'
  };
  function icon(name, size) {
    var s = size || 18;
    return '<svg class="jvs-ic" width="' + s + '" height="' + s + '" viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      (ICONS[name] || '') + '</svg>';
  }

  /* ---------------- arc-reactor logo ---------------- */
  function logoSVG(size) {
    logoCount++;
    var id = 'jvs-lg' + logoCount;
    var s = size || 34;
    var ticks = '', i, a, x1, y1, x2, y2;
    for (i = 0; i < 8; i++) {
      a = i * Math.PI / 4;
      x1 = (20 + Math.cos(a) * 14.2).toFixed(2); y1 = (20 + Math.sin(a) * 14.2).toFixed(2);
      x2 = (20 + Math.cos(a) * 17.2).toFixed(2); y2 = (20 + Math.sin(a) * 17.2).toFixed(2);
      ticks += '<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '"/>';
    }
    var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 40 40');
    svg.setAttribute('width', s); svg.setAttribute('height', s);
    svg.setAttribute('class', 'jvs-logo');
    svg.setAttribute('aria-hidden', 'true');
    svg.innerHTML =
      '<defs><radialGradient id="' + id + '" cx="50%" cy="42%" r="65%">' +
      '<stop offset="0%" stop-color="#fff7dc"/><stop offset="35%" stop-color="#ffd257"/>' +
      '<stop offset="70%" stop-color="#f6a821"/><stop offset="100%" stop-color="#8a5407"/>' +
      '</radialGradient></defs>' +
      '<circle cx="20" cy="20" r="18.6" fill="rgba(246,168,33,0.08)" stroke="rgba(246,168,33,0.85)" stroke-width="1.5"/>' +
      '<g stroke="rgba(246,168,33,0.75)" stroke-width="1.5" stroke-linecap="round">' + ticks + '</g>' +
      '<circle cx="20" cy="20" r="11.5" fill="none" stroke="rgba(246,168,33,0.45)" stroke-width="1"/>' +
      '<circle cx="20" cy="20" r="7.6" fill="url(#' + id + ')"/>' +
      '<circle cx="20" cy="20" r="3.1" fill="#fff9e6"/>';
    return svg;
  }

  /* ---------------- init ---------------- */
  function resolveMount(m) {
    if (m == null) return document.body;
    if (typeof m === 'string') return document.querySelector(m);
    if (m.nodeType === 1) return m;
    return null;
  }

  function init(options) {
    if (mounted) { console.warn('[JARVIS_SIDEBAR] init(): already initialized — ignoring.'); return false; }
    if (!global.JARVIS_SIDEBAR_STATE) throw new Error('[JARVIS_SIDEBAR] state.js must be loaded before sidebar.js');

    opts = Object.assign({
      mount: null, startOpen: false, demo: false, dock: 'float',
      width: 360, title: 'J.A.R.V.I.S.', micVisible: true,
      localHotkey: false, maxMessages: MAX_MESSAGES_DEFAULT
    }, options || {});

    var mountNode = resolveMount(opts.mount);
    if (!mountNode) throw new Error('[JARVIS_SIDEBAR] init(): mount target not found: ' + String(opts.mount));

    state = global.JARVIS_SIDEBAR_STATE.create({ demo: !!opts.demo });
    quickActions = [
      { id: 'system-status', label: 'System status', icon: 'gauge' },
      { id: 'open-app', label: 'Open app', icon: 'grid' },
      { id: 'screenshot', label: 'Screenshot', icon: 'camera' },
      { id: 'clipboard', label: 'Clipboard', icon: 'clipboard' }
    ];

    buildDom(mountNode);

    if (opts.width) rootEl.style.setProperty('--jvs-width', Number(opts.width) + 'px');
    els.demoChip.hidden = !opts.demo;

    stateUnsub = state.subscribe(function (evt, s) { syncDynamicUI(s); });
    syncDynamicUI(state.get());

    mounted = true;

    if (opts.startOpen) {
      requestAnimationFrame(function () { open(); });
    }
    return true;
  }

  /* ---------------- DOM construction ---------------- */
  function buildDom(mountNode) {
    rootEl = document.createElement('div');
    rootEl.className = 'jvs-root';
    rootEl.setAttribute('data-jvs-version', VERSION);

    var titleEsc = escapeHtml(opts.title);
    rootEl.innerHTML =
      '<aside class="jvs' + (opts.dock === 'edge' ? ' jvs--dock' : '') + '" data-state="closed" data-mic="idle" ' +
        'aria-label="' + titleEsc + ' assistant sidebar">' +
        '<header class="jvs__header">' +
          '<span class="jvs-logo jvs-logo-slot" aria-hidden="true"></span>' +
          '<div class="jvs__titlewrap">' +
            '<div class="jvs__titlerow">' +
              '<h2 class="jvs__title">' + titleEsc + '</h2>' +
              '<span class="jvs__demochip" hidden>DEMO</span>' +
            '</div>' +
            '<span class="jvs__status" data-connection="offline">' +
              '<span class="jvs__statusdot" aria-hidden="true"></span>' +
              '<span class="jvs__statuslabel">Offline</span>' +
            '</span>' +
          '</div>' +
          '<div class="jvs__wincontrols">' +
            '<button type="button" class="jvs__iconbtn jvs__iconbtn--pin" data-action="pin" aria-label="Pin sidebar (keep open)" aria-pressed="false">' + icon('pin', 16) + '</button>' +
            '<button type="button" class="jvs__iconbtn" data-action="minimize" aria-label="Minimize sidebar">' + icon('minus', 16) + '</button>' +
            '<button type="button" class="jvs__iconbtn jvs__iconbtn--close" data-action="close" aria-label="Close sidebar">' + icon('x', 16) + '</button>' +
          '</div>' +
        '</header>' +
        '<nav class="jvs__tabs" role="tablist" aria-label="Sidebar sections">' +
          '<button type="button" class="jvs__tab" role="tab" data-tab="chat" id="jvs-tab-chat" aria-controls="jvs-view-chat" aria-selected="true">Chat</button>' +
          '<button type="button" class="jvs__tab" role="tab" data-tab="tasks" id="jvs-tab-tasks" aria-controls="jvs-view-tasks" aria-selected="false">Tasks</button>' +
          '<button type="button" class="jvs__tab" role="tab" data-tab="memory" id="jvs-tab-memory" aria-controls="jvs-view-memory" aria-selected="false">Memory</button>' +
          '<button type="button" class="jvs__tab" role="tab" data-tab="tools" id="jvs-tab-tools" aria-controls="jvs-view-tools" aria-selected="false">Tools</button>' +
        '</nav>' +
        '<div class="jvs__views">' +
          '<section class="jvs__view" data-view="chat" role="tabpanel" id="jvs-view-chat" aria-labelledby="jvs-tab-chat">' +
            '<div class="jvs__log" role="log" aria-live="polite" aria-label="Conversation with JARVIS"></div>' +
            '<div class="jvs__composer">' +
              '<button type="button" class="jvs__mic" data-mic="idle" aria-label="Microphone: not connected">' + icon('mic', 18) + '</button>' +
              '<div class="jvs__inputwrap">' +
                '<textarea class="jvs__input" rows="1" placeholder="Type a message…" aria-label="Type a message"></textarea>' +
              '</div>' +
              '<button type="button" class="jvs__send" aria-label="Send message">' + icon('send', 16) + '</button>' +
            '</div>' +
          '</section>' +
          '<section class="jvs__view" data-view="tasks" role="tabpanel" id="jvs-view-tasks" aria-labelledby="jvs-tab-tasks" hidden>' +
            '<div class="jvs__viewhead">Tasks</div><div class="jvs-viewbody" data-body="tasks"></div>' +
          '</section>' +
          '<section class="jvs__view" data-view="memory" role="tabpanel" id="jvs-view-memory" aria-labelledby="jvs-tab-memory" hidden>' +
            '<div class="jvs__viewhead">Memory</div><div class="jvs-viewbody" data-body="memory"></div>' +
          '</section>' +
          '<section class="jvs__view" data-view="tools" role="tabpanel" id="jvs-view-tools" aria-labelledby="jvs-tab-tools" hidden>' +
            '<div class="jvs__viewhead">Quick actions</div><div class="jvs-viewbody" data-body="tools"></div>' +
          '</section>' +
        '</div>' +
        '<div class="jvs__toasts" aria-live="polite"></div>' +
      '</aside>';

    mountNode.appendChild(rootEl);

    els.aside = rootEl.querySelector('.jvs');
    els.logoSlot = rootEl.querySelector('.jvs-logo-slot');
    els.logoSlot.appendChild(logoSVG(34));
    els.demoChip = rootEl.querySelector('.jvs__demochip');
    els.status = rootEl.querySelector('.jvs__status');
    els.statusLabel = rootEl.querySelector('.jvs__statuslabel');
    els.btnPin = rootEl.querySelector('[data-action="pin"]');
    els.btnMin = rootEl.querySelector('[data-action="minimize"]');
    els.btnClose = rootEl.querySelector('[data-action="close"]');
    els.header = rootEl.querySelector('.jvs__header');
    els.tabs = Array.prototype.slice.call(rootEl.querySelectorAll('.jvs__tab'));
    els.views = {};
    rootEl.querySelectorAll('.jvs__view').forEach(function (v) {
      els.views[v.getAttribute('data-view')] = v;
    });
    els.log = rootEl.querySelector('.jvs__log');
    els.mic = rootEl.querySelector('.jvs__mic');
    els.inputWrap = rootEl.querySelector('.jvs__inputwrap');
    els.input = rootEl.querySelector('.jvs__input');
    els.send = rootEl.querySelector('.jvs__send');
    els.toasts = rootEl.querySelector('.jvs__toasts');
    els.bodies = {
      tasks: rootEl.querySelector('[data-body="tasks"]'),
      memory: rootEl.querySelector('[data-body="memory"]'),
      tools: rootEl.querySelector('[data-body="tools"]')
    };

    els.aside.inert = true; // closed initially

    /* ----- events ----- */
    els.send.addEventListener('click', function () {
      if (state.get().busy) { requestCancel(); } else { submitCurrentInput(); }
    });
    els.input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        submitCurrentInput();
      }
    });
    els.input.addEventListener('input', autosize);
    els.mic.addEventListener('click', onMicClick);
    els.btnPin.addEventListener('click', function () {
      var p = !state.get().pinned;
      state.set({ pinned: p });
      els.btnPin.setAttribute('aria-pressed', String(p));
      fire('pinChange', p);
    });
    els.btnMin.addEventListener('click', function () {
      if (state.get().minimized) { restore(); } else { minimize(); }
    });
    els.btnClose.addEventListener('click', function () { close(); });
    els.tabs.forEach(function (b) {
      b.addEventListener('click', function () { setActiveTab(b.getAttribute('data-tab'), true); });
    });
    els.inputWrap.addEventListener('animationend', function () {
      els.aside.classList.remove('jvs--shake');
    });
    els.header.addEventListener('click', function (e) {
      if (state.get().minimized && !e.target.closest('button')) restore();
    });

    /* page-local Escape handling only (global Ctrl+Space is host-owned) */
    on(document, 'keydown', function (e) {
      if (!mounted) return;
      if (e.key === 'Escape' && state.get().open) {
        if (document.activeElement === els.input) { els.input.blur(); }
        else { e.preventDefault(); close(); }
      }
    });
  }

  /* ---------------- reactive UI sync ---------------- */
  function syncDynamicUI(s) {
    if (!els.aside) return;

    /* microphone */
    els.mic.setAttribute('data-mic', s.mic.state);
    els.mic.hidden = !s.mic.visible;
    var label = MIC_LABELS[s.mic.state] + (s.mic.detail ? ' — ' + s.mic.detail : '');
    els.mic.setAttribute('aria-label', label);
    els.mic.title = label;
    var micUnavailable = s.mic.state === 'unavailable' || s.mic.state === 'error';
    els.mic.disabled = micUnavailable;
    els.mic.setAttribute('aria-disabled', String(micUnavailable));

    /* connection status */
    els.status.setAttribute('data-connection', s.status.connection);
    els.statusLabel.textContent = s.status.label;
    els.status.title = s.status.session ? ('Session: ' + s.status.session) : s.status.label;

    /* busy <-> send/stop button */
    if (s.busy) {
      els.send.classList.add('jvs__send--stop');
      els.send.innerHTML = icon('stop', 16);
      els.send.setAttribute('aria-label', 'Cancel response');
    } else {
      els.send.classList.remove('jvs__send--stop');
      els.send.innerHTML = icon('send', 16);
      els.send.setAttribute('aria-label', 'Send message');
    }

    /* minimized */
    els.aside.classList.toggle('jvs--minimized', s.minimized);
  }

  /* ---------------- open / close / toggle / minimize ---------------- */
  function open() {
    if (!mounted) return false;
    var s = state.get();
    if (s.minimized) { state.set({ minimized: false }); fire('minimizeChange', false); }
    if (!s.open) {
      prevFocus = document.activeElement;
      state.set({ open: true });
      els.aside.setAttribute('data-state', 'open');
      els.aside.inert = false;
      later(function () {
        if (mounted && state && state.get().open) focusInput();
      }, 200);
      fire('open', {});
    }
    return true;
  }

  function close() {
    if (!mounted) return false;
    var s = state.get();
    if (!s.open && !s.minimized) return true;
    var active = document.activeElement;
    if (active && els.aside.contains(active) && prevFocus && document.contains(prevFocus)) {
      try { prevFocus.focus(); } catch (e) { /* ignore */ }
    }
    state.set({ open: false, minimized: false });
    els.aside.setAttribute('data-state', 'closed');
    els.aside.inert = true;
    fire('close', {});
    return true;
  }

  function toggle() { if (!mounted) return; if (state.get().open) { close(); } else { open(); } }

  function minimize() {
    if (!mounted || !state.get().open || state.get().minimized) return false;
    state.set({ minimized: true });
    fire('minimizeChange', true);
    return true;
  }
  function restore() {
    if (!mounted || !state.get().minimized) return false;
    state.set({ minimized: false });
    fire('minimizeChange', false);
    return true;
  }
  function isOpen() { return !!(mounted && state && state.get().open); }
  function isMinimized() { return !!(mounted && state && state.get().minimized); }
  function isBusy() { return !!(mounted && state && state.get().busy); }

  /* ---------------- tabs ---------------- */
  function setActiveTab(name, fromUser) {
    if (!mounted) return false;
    if (TABS.indexOf(name) === -1) { console.warn('[JARVIS_SIDEBAR] setActiveTab(): unknown tab', name); return false; }
    state.set({ activeTab: name });
    els.tabs.forEach(function (b) {
      b.setAttribute('aria-selected', String(b.getAttribute('data-tab') === name));
    });
    Object.keys(els.views).forEach(function (v) { els.views[v].hidden = (v !== name); });
    if (fromUser) fire('tabChange', { tab: name });
    return true;
  }
  function getActiveTab() { return mounted && state ? state.get().activeTab : 'chat'; }

  /* ---------------- messages ---------------- */
  function isNearBottom(log) {
    return log.scrollHeight - log.scrollTop - log.clientHeight < 90;
  }
  function scrollToBottom(log) {
    try { log.scrollTo({ top: log.scrollHeight, behavior: 'auto' }); }
    catch (e) { log.scrollTop = log.scrollHeight; }
  }

  function addMessage(payload) {
    if (!mounted) return null;
    payload = payload || {};
    var role = payload.role;
    if (['user', 'assistant', 'system'].indexOf(role) === -1) {
      console.warn('[JARVIS_SIDEBAR] addMessage(): invalid role', role);
      return null;
    }
    var id = 'msg-' + (++msgCounter);
    var el;
    if (role === 'system') { el = buildSystemMessage(payload); }
    else { el = buildChatMessage(payload, id); }
    var stick = isNearBottom(els.log);
    els.log.appendChild(el);
    trimMessages();
    if (stick) scrollToBottom(els.log);
    return id;
  }

  function fillMessageContent(bubble, p) {
    bubble.innerHTML = '';
    if (Array.isArray(p.checklist) && p.checklist.length) {
      var ul = document.createElement('ul');
      ul.className = 'jvs-msg__checklist';
      p.checklist.forEach(function (item) {
        var li = document.createElement('li');
        var st = (item && ['done', 'active', 'error'].indexOf(item.state) > -1) ? item.state : 'done';
        li.className = 'jvs-msg__check';
        li.setAttribute('data-state', st);
        var ic = document.createElement('span');
        ic.className = 'jvs-msg__checkicon';
        ic.innerHTML = st === 'error' ? icon('x', 11) : (st === 'active' ? '<span class="jvs-activedot"></span>' : icon('check', 11));
        var tx = document.createElement('span');
        tx.textContent = String(item && item.text != null ? item.text : '');
        li.appendChild(ic); li.appendChild(tx);
        ul.appendChild(li);
      });
      bubble.appendChild(ul);
    }
    var text = p.text != null ? String(p.text) : '';
    if (text) {
      var tx = document.createElement('div');
      tx.className = 'jvs-msg__text';
      tx.textContent = text;   /* XSS-safe: never innerHTML for user/host text */
      bubble.appendChild(tx);
    }
  }

  function buildChatMessage(p, id) {
    var wrap = document.createElement('div');
    wrap.className = 'jvs-msg jvs-msg--' + p.role;
    wrap.setAttribute('data-id', id);
    if (p.role === 'assistant') {
      var av = document.createElement('span');
      av.className = 'jvs-msg__avatar';
      av.appendChild(logoSVG(26));
      wrap.appendChild(av);
    }
    var body = document.createElement('div');
    body.className = 'jvs-msg__body';
    var bubble = document.createElement('div');
    bubble.className = 'jvs-msg__bubble';
    fillMessageContent(bubble, p);
    body.appendChild(bubble);
    body.appendChild(buildTime(p.time));
    wrap.appendChild(body);
    wrap.__bubble = bubble;
    return wrap;
  }

  function buildSystemMessage(p) {
    var el = document.createElement('div');
    el.className = 'jvs-sysmsg';
    var level = ['info', 'warn', 'error'].indexOf(p.level) > -1 ? p.level : 'info';
    el.setAttribute('data-level', level);
    el.textContent = p.text != null ? String(p.text) : '';
    return el;
  }

  function buildTime(t) {
    var d = (t instanceof Date) ? t
      : (typeof t === 'number' ? new Date(t)
      : (typeof t === 'string' && t ? new Date(t) : new Date()));
    if (isNaN(d.getTime())) d = new Date();
    var el = document.createElement('div');
    el.className = 'jvs-msg__time';
    try { el.textContent = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); }
    catch (e) { el.textContent = d.toTimeString().slice(0, 5); }
    return el;
  }

  function updateMessage(id, patch) {
    if (!mounted || !id) return false;
    var wantedId = String(id);
    var el = null;
    var candidates = els.log.querySelectorAll('[data-id]');
    for (var i = 0; i < candidates.length; i++) {
      if (candidates[i].getAttribute('data-id') === wantedId) {
        el = candidates[i];
        break;
      }
    }
    if (!el || !el.__bubble) return false;
    fillMessageContent(el.__bubble, patch || {});
    if (isNearBottom(els.log)) scrollToBottom(els.log);
    return true;
  }

  function trimMessages() {
    var max = (opts && opts.maxMessages) || MAX_MESSAGES_DEFAULT;
    while (els.log.children.length > max) {
      var first = els.log.firstElementChild;
      if (!first) break;
      if (first === typingEl) { typingEl = null; state.set({ busy: false }); }
      first.remove();
    }
  }

  function setMessages(list) {
    if (!mounted) return false;
    clearConversation();
    (Array.isArray(list) ? list : []).forEach(function (m) { addMessage(m); });
    return true;
  }

  function clearConversation() {
    if (!mounted) return false;
    if (typingEl && typingEl.parentNode) typingEl.remove();
    typingEl = null;
    state.set({ busy: false });
    els.log.innerHTML = '';
    return true;
  }

  /* ---------------- assistant turn / typing / cancel ---------------- */
  function beginAssistantTurn(meta) {
    if (!mounted) return false;
    if (typingEl) return true;
    var wrap = document.createElement('div');
    wrap.className = 'jvs-msg jvs-msg--assistant jvs-msg--typing';
    wrap.setAttribute('aria-label', 'JARVIS is preparing a response');
    var av = document.createElement('span');
    av.className = 'jvs-msg__avatar';
    av.appendChild(logoSVG(26));
    var body = document.createElement('div');
    body.className = 'jvs-msg__body';
    var bubble = document.createElement('div');
    bubble.className = 'jvs-msg__bubble';
    var dots = document.createElement('span');
    dots.className = 'jvs-typing';
    dots.innerHTML = '<i></i><i></i><i></i>';
    bubble.appendChild(dots);
    if (meta && meta.label) {
      var lb = document.createElement('span');
      lb.className = 'jvs-typing__label';
      lb.textContent = String(meta.label);
      bubble.appendChild(lb);
    }
    body.appendChild(bubble);
    wrap.appendChild(av); wrap.appendChild(body);
    var stick = isNearBottom(els.log);
    els.log.appendChild(wrap);
    if (stick) scrollToBottom(els.log);
    typingEl = wrap;
    state.set({ busy: true });
    return true;
  }

  function endAssistantTurn() {
    if (!mounted) return false;
    if (typingEl && typingEl.parentNode) typingEl.remove();
    typingEl = null;
    state.set({ busy: false });
    return true;
  }

  function requestCancel() {
    if (!mounted || !state.get().busy) return false;
    if (handlers.cancel.size === 0) {
      /* No host handler: cancel the local wait only (UI state, not backend state). */
      endAssistantTurn();
      addMessage({ role: 'system', level: 'info', text: 'Response wait cancelled.' });
    } else {
      fire('cancel', { reason: 'user' });  /* host decides when the turn ends */
    }
    return true;
  }

  /* ---------------- composer ---------------- */
  function autosize() {
    var ta = els.input;
    ta.style.height = 'auto';
    ta.style.height = Math.min(ta.scrollHeight, 120) + 'px';
  }

  function shake() { els.aside.classList.add('jvs--shake'); }

  function submitCurrentInput() {
    if (!mounted) return false;
    var text = els.input.value.trim();
    if (!text) { shake(); return false; }
    var id = addMessage({ role: 'user', text: text });
    els.input.value = '';
    autosize();
    if (handlers.messageSubmit.size === 0) {
      addMessage({
        role: 'system', level: 'warn',
        text: 'JARVIS backend not connected — no onMessageSubmit() handler is registered. See INTEGRATION.md.'
      });
    } else {
      fire('messageSubmit', { id: id, text: text, time: Date.now() });
    }
    return true;
  }

  function focusInput() {
    if (mounted && state && state.get().open) {
      try { els.input.focus({ preventScroll: true }); }
      catch (e) { els.input.focus(); }
    }
  }

  /* ---------------- microphone ---------------- */
  function setMicrophoneState(s, detail) {
    if (!mounted) return false;
    if (MIC_STATES.indexOf(s) === -1) {
      console.warn('[JARVIS_SIDEBAR] setMicrophoneState(): unknown state', s);
      return false;
    }
    var mic = Object.assign({}, state.get().mic, { state: s, detail: detail ? String(detail) : '' });
    state.set({ mic: mic });
    return true;
  }
  function setMicrophoneVisible(v) {
    if (!mounted) return false;
    var mic = Object.assign({}, state.get().mic, { visible: !!v });
    state.set({ mic: mic });
    return true;
  }
  function onMicClick() {
    var cur = state.get().mic.state;
    var requested = cur === 'listening' ? 'ready' : 'listening';
    if (handlers.micToggle.size === 0) {
      if (cur === 'idle') {
        addMessage({
          role: 'system', level: 'info',
          text: 'Microphone control requires host integration (onMicrophoneToggle). See INTEGRATION.md.'
        });
      } else {
        notify({ level: 'info', title: 'Microphone', message: 'No microphone handler registered — state unchanged.' });
      }
      return;
    }
    fire('micToggle', { requested: requested, current: cur });
  }

  /* ---------------- status ---------------- */
  function setStatus(patch) {
    if (!mounted || !patch || typeof patch !== 'object') return false;
    var cur = Object.assign({}, state.get().status);
    if (patch.connection != null) {
      if (CONNECTION_STATES.indexOf(patch.connection) === -1) {
        console.warn('[JARVIS_SIDEBAR] setStatus(): unknown connection state', patch.connection);
        return false;
      }
      cur.connection = patch.connection;
      cur.label = patch.label != null ? String(patch.label) : STATUS_DEFAULTS[patch.connection];
    } else if (patch.label != null) {
      cur.label = String(patch.label);
    }
    if (patch.session != null) cur.session = String(patch.session);
    state.set({ status: cur });
    return true;
  }

  /* ---------------- tasks / memory / quick actions ---------------- */
  function normalizeTask(t) {
    return {
      id: String(t && t.id != null ? t.id : 'task-' + (++msgCounter)),
      title: String(t && t.title != null ? t.title : 'Untitled task'),
      status: (t && TASK_STATES.indexOf(t.status) > -1) ? t.status : 'queued',
      detail: (t && t.detail != null) ? String(t.detail) : ''
    };
  }
  function setTasks(list) {
    if (!mounted) return false;
    tasks.clear();
    (Array.isArray(list) ? list : []).forEach(function (t) {
      var n = normalizeTask(t); tasks.set(n.id, n);
    });
    renderTasks(); return true;
  }
  function upsertTask(t) {
    if (!mounted || !t) return false;
    var n = normalizeTask(t); tasks.set(n.id, n);
    renderTasks(); return true;
  }
  function clearTasks() { if (!mounted) return false; tasks.clear(); renderTasks(); return false; }

  function emptyEl(text) {
    var d = document.createElement('div');
    d.className = 'jvs-empty';
    d.textContent = text;
    return d;
  }

  function renderTasks() {
    var body = els.bodies.tasks;
    body.innerHTML = '';
    if (tasks.size === 0) {
      body.appendChild(emptyEl('No tasks right now.\nTasks JARVIS runs will appear here.'));
      return;
    }
    var ul = document.createElement('ul');
    ul.className = 'jvs-list';
    tasks.forEach(function (t) {
      var li = document.createElement('li');
      li.className = 'jvs-task';
      var top = document.createElement('div'); top.className = 'jvs-task__top';
      var title = document.createElement('span'); title.className = 'jvs-task__title'; title.textContent = t.title;
      var chip = document.createElement('span');
      chip.className = 'jvs-chip jvs-chip--' + t.status; chip.textContent = t.status;
      top.appendChild(title); top.appendChild(chip);
      li.appendChild(top);
      if (t.detail) {
        var d = document.createElement('div'); d.className = 'jvs-task__detail'; d.textContent = t.detail;
        li.appendChild(d);
      }
      ul.appendChild(li);
    });
    body.appendChild(ul);
  }

  function setMemories(list) {
    if (!mounted) return false;
    var items = (Array.isArray(list) ? list : []).map(function (m) {
      return {
        label: String(m && m.label != null ? m.label : ''),
        value: String(m && m.value != null ? m.value : '')
      };
    }).filter(function (m) { return m.label || m.value; });
    renderMemories(items);
    return true;
  }
  function clearMemories() { if (!mounted) return false; renderMemories([]); return false; }

  function renderMemories(items) {
    var body = els.bodies.memory;
    body.innerHTML = '';
    if (!items.length) {
      body.appendChild(emptyEl('Nothing stored yet.\nMemory the host shares will appear here.'));
      return;
    }
    var ul = document.createElement('ul');
    ul.className = 'jvs-list';
    items.forEach(function (m) {
      var li = document.createElement('li');
      li.className = 'jvs-memory';
      var l = document.createElement('div'); l.className = 'jvs-memory__label'; l.textContent = m.label;
      var v = document.createElement('div'); v.className = 'jvs-memory__value'; v.textContent = m.value;
      li.appendChild(l); li.appendChild(v);
      ul.appendChild(li);
    });
    body.appendChild(ul);
  }

  function setQuickActions(list) {
    if (!mounted) return false;
    if (!Array.isArray(list)) { console.warn('[JARVIS_SIDEBAR] setQuickActions(): expected an array'); return false; }
    quickActions = list
      .filter(function (a) { return a && a.id != null && a.label != null; })
      .map(function (a) {
        return { id: String(a.id), label: String(a.label), icon: (a.icon && ICONS[a.icon]) ? String(a.icon) : null };
      });
    renderQuickActions();
    return true;
  }

  function renderQuickActions() {
    var body = els.bodies.tools;
    body.innerHTML = '';
    if (!quickActions.length) {
      body.appendChild(emptyEl('No quick actions configured.\nThe host can set them via setQuickActions().'));
      return;
    }
    var grid = document.createElement('div');
    grid.className = 'jvs-actions';
    quickActions.forEach(function (a) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'jvs-action';
      btn.setAttribute('aria-label', a.label);
      btn.innerHTML = (a.icon ? icon(a.icon, 18) : '') + '<span></span>';
      btn.querySelector('span').textContent = a.label;
      btn.addEventListener('click', function () {
        if (handlers.quickAction.size === 0) {
          addMessage({
            role: 'system', level: 'warn',
            text: 'Quick actions require host integration (onQuickAction). See INTEGRATION.md.'
          });
          return;
        }
        fire('quickAction', { id: a.id, label: a.label });
      });
      grid.appendChild(btn);
    });
    body.appendChild(grid);
  }

  /* ---------------- notifications ---------------- */
  function notify(n) {
    if (!mounted) return null;
    n = n || {};
    var id = 'note-' + (++toastSeq);
    var level = ['info', 'success', 'warn', 'error'].indexOf(n.level) > -1 ? n.level : 'info';
    var el = document.createElement('div');
    el.className = 'jvs-toast jvs-toast--' + level;
    el.setAttribute('data-id', id);
    var t = document.createElement('div');
    t.className = 'jvs-toast__title';
    t.textContent = String(n.title != null ? n.title : 'Notification');
    el.appendChild(t);
    if (n.message != null) {
      var m = document.createElement('div');
      m.className = 'jvs-toast__msg';
      m.textContent = String(n.message);
      el.appendChild(m);
    }
    while (els.toasts.children.length >= 4) {
      var old = els.toasts.firstElementChild;
      if (old) removeToastNode(old); else break;
    }
    els.toasts.appendChild(el);
    var ms = n.timeout != null ? Number(n.timeout) : 4200;
    if (ms > 0) later(function () { dismissNotification(id); }, ms);
    return id;
  }
  function dismissNotification(id) {
    if (!mounted) return;
    var wantedId = String(id);
    var candidates = els.toasts.querySelectorAll('[data-id]');
    for (var i = 0; i < candidates.length; i++) {
      if (candidates[i].getAttribute('data-id') === wantedId) {
        removeToastNode(candidates[i]);
        return;
      }
    }
  }
  function removeToastNode(el) {
    if (el.__removing) return;
    el.__removing = true;
    el.classList.add('jvs-toast--out');
    later(function () { if (el.parentNode) el.remove(); }, 220);
  }

  /* ---------------- destroy ---------------- */
  function destroy() {
    if (!mounted) return;
    mounted = false;
    timers.forEach(function (t) { clearTimeout(t); });
    timers.clear();
    docListeners.forEach(function (l) { l.target.removeEventListener(l.type, l.fn); });
    docListeners.length = 0;
    if (stateUnsub) { stateUnsub(); stateUnsub = null; }
    Object.keys(handlers).forEach(function (k) { handlers[k].clear(); });
    if (rootEl && rootEl.parentNode) rootEl.remove();
    rootEl = null; els = {}; state = null; opts = null;
    typingEl = null; prevFocus = null;
    tasks = new Map(); quickActions = null;
  }

  /* ---------------- exports ---------------- */
  global.JARVIS_SIDEBAR_CORE = {
    version: VERSION,
    init: init,
    open: open, close: close, toggle: toggle,
    minimize: minimize, restore: restore,
    isOpen: isOpen, isMinimized: isMinimized, isBusy: isBusy,
    getActiveTab: getActiveTab, setActiveTab: setActiveTab,
    addMessage: addMessage, updateMessage: updateMessage,
    setMessages: setMessages, clearConversation: clearConversation,
    beginAssistantTurn: beginAssistantTurn, endAssistantTurn: endAssistantTurn,
    onMessageSubmit: sub('messageSubmit'),
    onCancelRequest: sub('cancel'),
    setMicrophoneState: setMicrophoneState,
    setMicrophoneVisible: setMicrophoneVisible,
    onMicrophoneToggle: sub('micToggle'),
    setStatus: setStatus,
    setTasks: setTasks, upsertTask: upsertTask, clearTasks: clearTasks,
    setMemories: setMemories, clearMemories: clearMemories,
    setQuickActions: setQuickActions,
    onQuickAction: sub('quickAction'),
    onTabChange: sub('tabChange'),
    onPinChange: sub('pinChange'),
    onMinimizeChange: sub('minimizeChange'),
    onOpen: sub('open'),
    onClose: sub('close'),
    notify: notify, dismissNotification: dismissNotification,
    focusInput: focusInput,
    destroy: destroy
  };
})(window);