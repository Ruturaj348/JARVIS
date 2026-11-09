/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — composer.js
   The message composer + the message pipeline.

   MessagePipeline is the single entry point for every user message
   (typed, chipped or spoken):
     - host connected  -> jarvis:message:submit (UI waits for a response)
     - standalone demo -> DemoResponder answers locally, clearly labelled
   Responses always arrive through Pipeline.receive(), so swapping the demo
   for the real JARVIS engine later requires zero rendering changes.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var logEl, formEl, inputEl, sendBtn, micBtn;
  var MAX_LOG_ROWS = 120;

  function buildRow(kind, text, demoTag) {
    var who = U.el('span', { class: 'msg-who', text: kind === 'user' ? 'You' : 'JARVIS' });
    var p = U.el('p');
    if (demoTag) {
      p.appendChild(U.el('span', { class: 'msg-tag', text: 'DEMO' }));
      p.appendChild(document.createTextNode(text));
    } else {
      p.textContent = text;
    }
    return U.el('div', { class: 'msg-row msg-' + kind }, who, p);
  }

  function trimLog() {
    while (logEl.children.length > MAX_LOG_ROWS) logEl.removeChild(logEl.firstChild);
  }

  function pushRow(kind, text, demoTag) {
    if (!logEl) return;
    logEl.hidden = false;
    logEl.appendChild(buildRow(kind, text, demoTag));
    trimLog();
    logEl.scrollTop = logEl.scrollHeight;
  }

  function rowKind(role) {
    return role === 'user' ? 'user' : 'jarvis';
  }

  /* Replace the visible log with a stored conversation. */
  function loadConversation(messages) {
    if (!logEl) return;
    logEl.innerHTML = '';
    var list = Array.isArray(messages) ? messages : [];
    list.forEach(function (m) {
      if (!m || typeof m.text !== 'string') return;
      logEl.appendChild(buildRow(rowKind(m.role), m.text, false));
    });
    logEl.hidden = list.length === 0;
    trimLog();
    logEl.scrollTop = logEl.scrollHeight;
  }

  /* Insert older messages above what is already shown. */
  function prependConversation(messages) {
    if (!logEl) return;
    var list = Array.isArray(messages) ? messages : [];
    if (!list.length) return;
    var before = logEl.scrollHeight;
    var fragment = document.createDocumentFragment();
    list.forEach(function (m) {
      if (!m || typeof m.text !== 'string') return;
      fragment.appendChild(buildRow(rowKind(m.role), m.text, false));
    });
    logEl.insertBefore(fragment, logEl.firstChild);
    logEl.hidden = false;
    trimLog();
    logEl.scrollTop += (logEl.scrollHeight - before);
  }

  function clearConversation() {
    if (!logEl) return;
    logEl.innerHTML = '';
    logEl.hidden = true;
    logEl.scrollTop = 0;
    var earlier = U.byId('composerLoadEarlier');
    if (earlier) earlier.hidden = true;
  }

  /* ------------------------------------------------------------ responder */
  var DemoResponder = {
    reply: function (msg) {
      var t = String(msg.text || '').toLowerCase().trim();

      /* Mode activation phrases run through the real mode system. */
      var mode = J.Modes.matchModePhrase(t);
      if (mode) {
        var res = J.Modes.request(mode, { via: 'demo' });
        var label = J.State.MODE_LABEL[mode];
        if (res.changed === false) {
          return 'Already in ' + label + '. How can I help you?';
        }
        return label + ' engaged locally. In the integrated build the JARVIS host confirms this switch and takes over mode-specific behaviour.';
      }

      if (/\b(time|clock)\b/.test(t)) {
        var now = new Date();
        return 'Your local clock reads ' + U.fmtTime12(now) + ', ' + U.fmtDateNav(now) + '.';
      }
      if (/\b(date|today|what day)\b/.test(t)) {
        var d = new Date();
        return 'Today is ' + U.DAYS[d.getDay()] + ', ' + d.getDate() + ' ' + U.MONTHS[d.getMonth()] + ' ' + d.getFullYear() + '.';
      }
      if (/\b(task|todo)\b/.test(t)) {
        var todayIso = U.isoDate(new Date());
        var all = J.Tasks.countFor(todayIso);
        var open = J.Tasks.listFor(todayIso).filter(function (x) { return !x.done; }).length;
        return 'You have ' + all + ' task' + (all === 1 ? '' : 's') + ' for today, ' + open + ' still open. Add or edit them in the calendar panel.';
      }
      if (/^(hi|hello|hey|yo)\b/.test(t) || /\bgood (morning|afternoon|evening)\b/.test(t)) {
        return 'Online and standing by. This is the local demo responder — connect the JARVIS host for full conversation.';
      }
      if (/\bhelp|what can you do|commands\b/.test(t)) {
        return 'Demo capabilities: ask for the time or date, ask about today\'s tasks, or say "Combat mode", "Deep research mode", "Normal mode" or "Exit combat mode". Full AI replies arrive with the JARVIS host integration.';
      }
      if (/\bwho are you\b/.test(t)) {
        return 'I am J.A.R.V.I.S. — running in standalone demo mode right now, so my replies are local and clearly labelled. Your host runtime replaces this responder via jarvis:message:response.';
      }
      if (/\bplay (a )?(song|music)\b/.test(t)) {
        return 'Media playback is handled by the JARVIS host in the integrated build. In this standalone demo I cannot start your music player — the request would be dispatched as jarvis:app:open.';
      }
      if (/\bexplain\b/.test(t)) {
        return 'I do not have the surrounding context "this" refers to in demo mode. Once the JARVIS host is connected, this composer forwards your full message — with any attached context — to the real engine.';
      }

      return 'Message received. The real JARVIS engine is not connected in this standalone build, so I cannot process that request. See INTEGRATION.md to wire the host — meanwhile try "help", the time, or a mode command.';
    }
  };

  /* -------------------------------------------------------------- pipeline */
  var Pipeline = {
    busy: false,
    readyTimer: null,

    submit: function (text, source) {
      var clean = String(text == null ? '' : text).trim();
      if (!clean) return { ok: false, error: 'empty' };
      if (this.busy) return { ok: false, error: 'busy' };

      var msg = { id: U.uid(), text: clean.slice(0, 2000), ts: Date.now(), source: source || 'text' };
      this.busy = true;
      if (sendBtn) sendBtn.disabled = true;

      pushRow('user', msg.text, false);
      J.State.set('processing');

      if (J.Bridge.hostAvailable) {
        J.State.set('waiting', 'host');
        J.Bridge.send(J.Bridge.EVENTS.MESSAGE_SUBMIT, msg);
        /* If the host never answers, surface an honest timeout (12s). */
        var self = this;
        this._timeout = setTimeout(function () {
          if (self.busy) {
            self.receive({
              id: msg.id, ts: Date.now(), final: true,
              text: 'No response from the JARVIS host (12s timeout). Check that the runtime is running and answering jarvis:message:submit.'
            });
          }
        }, 12000);
      } else {
        var reply = DemoResponder.reply(msg);
        this.receive({ id: msg.id, ts: Date.now(), final: true, demo: true, text: reply });
      }
      return { ok: true, id: msg.id };
    },

    /** Single entry for assistant responses (host path AND demo path). */
    receive: function (resp) {
      if (this._timeout) { clearTimeout(this._timeout); this._timeout = null; }
      if (!resp || typeof resp !== 'object') return;
      var text = typeof resp.text === 'string' ? resp.text : (typeof resp.message === 'string' ? resp.message : null);
      if (!text) {
        console.warn('[jarvis pipeline] rejected malformed response payload');
        if (this.busy) this._unlock();
        return;
      }
      pushRow('jarvis', text.slice(0, 2000), !!resp.demo);
      this._unlock();
      J.State.set('completed');
      if (J.Bridge.hostAvailable && J.Sessions && J.Sessions.refreshSoon) J.Sessions.refreshSoon();
      var self = this;
      if (this.readyTimer) clearTimeout(this.readyTimer);
      this.readyTimer = setTimeout(function () {
        if (J.State.state === 'completed') J.State.set('ready');
      }, 2600);
    },

    _unlock: function () {
      this.busy = false;
      if (sendBtn) sendBtn.disabled = false;
    }
  };

  /* -------------------------------------------------------------- composer */
  var Composer = {
    init: function () {
      logEl = U.byId('composerLog');
      formEl = U.byId('composerForm');
      inputEl = U.byId('composerInput');
      sendBtn = U.byId('composerSend');
      micBtn = U.byId('composerMic');

      if (formEl) {
        formEl.addEventListener('submit', function (e) {
          e.preventDefault();
          if (!inputEl) return;
          var res = Pipeline.submit(inputEl.value, 'text');
          if (res.ok) inputEl.value = '';
          else if (res.error === 'empty') inputEl.focus();
        });
      }

      /* Global shortcut: "/" focuses the composer. */
      document.addEventListener('keydown', function (e) {
        if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
        var tag = (document.activeElement && document.activeElement.tagName) || '';
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
        e.preventDefault();
        if (inputEl) inputEl.focus();
      });

      /* Attach: honest adapter — the host owns file access. */
      var attachBtn = U.byId('attachBtn');
      if (attachBtn) {
        attachBtn.addEventListener('click', function () {
          var body = U.el('div', null,
            U.el('p', {
              class: 'lead',
              text: 'Attachments are collected and delivered to JARVIS by the host runtime, which is the only component allowed to read files.'
            }),
            U.el('p', {
              class: 'fineprint',
              text: 'In the integrated build the composer will hand the selected file path to the host alongside jarvis:message:submit. No host is connected in this standalone demo, so attaching is disabled.'
            }),
            U.el('div', { class: 'modal-actions' },
              U.el('button', { class: 'btn btn-ghost', type: 'button', text: 'Close',
                onclick: function () { J.Dialogs.close(); } }))
          );
          J.Dialogs.open({ title: 'Attachments — host integration required', content: body });
        });
      }

      this.initChips();
    },

    initChips: function () {
      var wrap = U.qs('.composer-chips');
      if (!wrap) return;
      wrap.addEventListener('click', function (e) {
        var chip = e.target.closest('[data-chip]');
        if (!chip) return;
        var kind = chip.dataset.chip;
        if (kind === 'open-chrome') {
          J.Bridge.send(J.Bridge.EVENTS.APP_OPEN, { app: 'chrome', source: 'ui' });
          J.Toast.show('Requested the JARVIS host to open Chrome. Standalone mode cannot launch desktop apps.', 'warn');
        } else if (kind === 'search-google') {
          J.QuickActions.run('search');
        } else if (kind === 'play-song') {
          Pipeline.submit('Play a song', 'chip');
        } else if (kind === 'explain') {
          Pipeline.submit('Explain this', 'chip');
        } else if (kind === 'more') {
          var p = U.byId('panelQuick');
          if (p) {
            p.scrollIntoView({ block: 'nearest', behavior: U.reducedMotion() ? 'auto' : 'smooth' });
            p.classList.remove('is-flash');
            void p.offsetWidth;
            p.classList.add('is-flash');
          }
        }
      });
    }
  };

  J.Pipeline = Pipeline;
  J.DemoResponder = DemoResponder;
  J.Composer = Composer;
  J.Composer._pushRow = pushRow; /* shared with voice.js for interim display */
  J.Composer.loadConversation = loadConversation;
  J.Composer.prependConversation = prependConversation;
  J.Composer.clearConversation = clearConversation;
})();
