/* ==========================================================================
   J.A.R.V.I.S. - Deep Research Mode UI
   app.js - bootstrap and application wiring.

   Responsibilities:
     - owns the application store (single source of truth),
     - maps JarvisBridge runtime events onto store mutations,
     - wires UI intents to bridge commands,
     - handles chrome behaviors (clock, demo popover, nav drawer, toasts,
       focus management, keyboard support).

   This file contains NO demo content: behavior comes entirely from the
   attached transport (local demo transport by default; a real JARVIS
   runtime later - see INTEGRATION.md).
   ========================================================================== */
(function () {
  'use strict';

  var D = window.JDR;
  var DEMO = window.JDR_DEMO;

  /* ================= store ================= */

  function emptyFindings() {
    return { key: [], supporting: [], conflicting: [], uncertainties: [], conclusions: [], open: [] };
  }

  function freshState() {
    return {
      phase: 'idle',            // idle | running | awaiting | completed | cancelled | error
      sessionId: null,
      query: '',
      scenarioId: null,
      liveStatus: 'Ready for research.',
      stages: [],
      progressOverride: null,
      sources: [],
      sourcesFilter: 'all',
      sourcesStreaming: false,
      findings: emptyFindings(),
      activeFindingCat: 'key',
      question: null,
      options: null,
      optionsIntro: '',
      recommendedId: null,
      selectedOptionId: null,
      confirmedOptionId: null,
      summary: null,
      report: null,
      error: null,
      cancelReason: null,
      failedTask: null,
      startedAt: null,
      elapsedMs: null,
      view: 'core',
      demo: true
    };
  }

  var store = D.createStore(freshState());
  var userPickedView = false;
  var lastRun = { query: '', scenarioId: null };

  function getState() { return store.get(); }

  /* ================= toasts ================= */

  function toast(message, kind) {
    var wrap = document.getElementById('toasts');
    if (!wrap) return;
    var node = document.createElement('div');
    node.className = 'toast' + (kind === 'warn' ? ' toast-warn' : kind === 'accent' ? ' toast-accent' : '');
    var msg = document.createElement('span');
    msg.className = 'toast-msg';
    msg.textContent = message;
    var close = document.createElement('button');
    close.className = 'toast-close icon-btn';
    close.setAttribute('aria-label', 'Dismiss notification');
    close.type = 'button';
    close.innerHTML = '<svg viewBox="0 0 24 24" width="12" height="12" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
    close.addEventListener('click', function () { node.remove(); });
    node.appendChild(msg);
    node.appendChild(close);
    wrap.appendChild(node);
    window.setTimeout(function () { if (node.parentNode) node.remove(); }, 3400);
  }

  /* ================= runtime event -> store ================= */

  function upsertSource(state, src) {
    var sources = state.sources.slice();
    for (var i = 0; i < sources.length; i++) {
      if (sources[i].id === src.id) { sources[i] = src; return sources; }
    }
    sources.push(src);
    return sources;
  }

  function rebuildReport(state) {
    if (!state.options || !state.report) return state.report;
    return DEMO.buildReport({
      query: state.query,
      scenarioId: state.scenarioId,
      startedAt: state.startedAt,
      completedAt: new Date(),
      durationLabel: state.report.durationLabel,
      choiceId: state.summary && state.summary.choiceNote ? 'confirmed' : null,
      choiceNote: state.summary ? state.summary.choiceNote : '',
      sources: state.sources,
      findings: state.findings,
      options: state.options,
      summary: { base: state.summary ? state.summary.text : '', byChoice: {}, advice: '' },
      confirmedOptionId: state.confirmedOptionId,
      recommendedId: state.recommendedId,
      demoNote: state.report.demoNote
    });
  }

  var prevActiveStageId = null;
  var prevHadFindings = false;

  function applyRuntimeEvent(type, payload) {
    store.set(function (state) {
      var next = Object.assign({}, state);

      switch (type) {
        case 'session:created': {
          var fresh = freshState();
          fresh.phase = 'running';
          fresh.sessionId = payload.sessionId;
          fresh.query = payload.query;
          fresh.scenarioId = payload.scenarioId || null;
          fresh.liveStatus = 'Analyzing the question.';
          fresh.startedAt = payload.startedAt instanceof Date ? payload.startedAt : new Date(payload.startedAt || Date.now());
          fresh.elapsedMs = 0;
          return fresh;
        }
        case 'stages:sync': {
          next.stages = payload.stages || [];
          var active = null;
          var failed = null;
          for (var i = 0; i < next.stages.length; i++) {
            var st = next.stages[i];
            if (st.status === 'active' && !active) active = st;
            var tasks = st.tasks || [];
            for (var j = 0; j < tasks.length; j++) {
              if (tasks[j].status === 'failed') {
                failed = {
                  stageId: st.id,
                  taskId: tasks[j].id,
                  message: (state.failedTask && state.failedTask.taskId === tasks[j].id)
                    ? state.failedTask.message
                    : 'A step failed during "' + st.title + '".'
                };
              }
            }
          }
          if (active && active.id !== prevActiveStageId) {
            prevActiveStageId = active.id;
            D.announce('Stage: ' + active.title);
          }
          if (!active) prevActiveStageId = null;
          next.failedTask = failed;
          return next;
        }
        case 'live:status':
          next.liveStatus = payload.text || next.liveStatus;
          return next;
        case 'sources:upsert': {
          next.sources = upsertSource(next, payload.source);
          next.sourcesStreaming = false;
          return next;
        }
        case 'findings:upsert': {
          var cat = payload.category;
          if (!next.findings[cat]) next.findings[cat] = [];
          next.findings[cat] = next.findings[cat].concat([payload.item]);
          next.view = userPickedView ? next.view : 'findings';
          prevHadFindings = true;
          return next;
        }
        case 'question:raised':
          next.question = payload.question;
          next.phase = 'awaiting';
          return next;
        case 'question:resolved':
          next.question = null;
          next.phase = 'running';
          return next;
        case 'recommendation:update':
          next.recommendedId = payload.recommendedId || next.recommendedId;
          next.choiceNote = payload.reason || '';
          return next;
        case 'options:ready':
          next.options = payload.options;
          next.optionsIntro = payload.intro || '';
          next.recommendedId = payload.recommendedId || next.recommendedId;
          return next;
        case 'summary:ready':
          next.summary = { text: payload.text, choiceNote: payload.choiceNote || next.choiceNote, advice: payload.advice || '' };
          return next;
        case 'report:ready':
          next.report = payload.report;
          next.phase = 'completed';
          next.liveStatus = 'Research complete - report ready.';
          next.view = 'report';
          stopElapsed();
          return next;
        case 'progress:set':
          next.progressOverride = typeof payload.percent === 'number' ? D.clamp(payload.percent, 0, 100) : null;
          return next;
        case 'task:failed':
          next.failedTask = { stageId: payload.stageId, taskId: payload.taskId, message: payload.message };
          return next;
        case 'session:error':
          next.phase = 'error';
          next.error = payload.error || { message: 'Unknown error.', recoverable: false };
          next.question = null;
          next.liveStatus = 'Research failed.';
          stopElapsed();
          return next;
        case 'session:cancelled':
          next.phase = 'cancelled';
          next.cancelReason = payload.reason || 'Cancelled by user.';
          next.question = null;
          next.liveStatus = 'Research cancelled.';
          stopElapsed();
          return next;
        default:
          return undefined; // no change
      }
    });
  }

  /* ================= elapsed timer ================= */

  var elapsedTimer = null;

  function startElapsed() {
    stopElapsed();
    var startedAt = store.get().startedAt || new Date();
    elapsedTimer = window.setInterval(function () {
      var ms = Date.now() - startedAt.getTime();
      window.JDR_UI.setElapsed(ms);
    }, 1000);
  }

  function stopElapsed() {
    if (elapsedTimer) { window.clearInterval(elapsedTimer); elapsedTimer = null; }
  }

  /* ================= UI callbacks ================= */

  var callbacks = {
    onStart: function (query, scenarioId) {
      var s = getState();
      if (s.phase === 'running' || s.phase === 'awaiting') return;
      userPickedView = false;
      prevActiveStageId = null;
      prevHadFindings = false;
      lastRun = { query: query, scenarioId: scenarioId };
      store.set(function (st) { var n = Object.assign({}, st); n.sourcesStreaming = true; return n; });
      window.JarvisBridge.send('ui:research:start', { query: query, scenarioId: scenarioId || 'generic' });
      startElapsed();
    },
    onStop: function () {
      window.JarvisBridge.send('ui:research:cancel', { reason: 'Cancelled by user.' });
    },
    onAnswer: function (payload) {
      window.JarvisBridge.send('ui:question:answer', payload);
      var reason = getState().choiceNote;
      if (reason) toast(reason, 'accent');
    },
    onRetryTask: function () {
      window.JarvisBridge.send('ui:retry', {});
      toast('Retrying the failed step.', 'accent');
    },
    onRetrySession: function () {
      var s = getState();
      var query = s.query || lastRun.query;
      var scenarioId = s.scenarioId || lastRun.scenarioId;
      window.JarvisBridge.send('ui:session:new', { previousSessionId: s.sessionId });
      callbacks.onStart(query, scenarioId);
    },
    onNewSession: function () {
      var s = getState();
      window.JarvisBridge.send('ui:session:new', { previousSessionId: s.sessionId });
      userPickedView = false;
      prevActiveStageId = null;
      prevHadFindings = false;
      stopElapsed();
      store.reset(freshState());
    },
    onSelectOption: function (optionId) {
      store.set(function (st) { var n = Object.assign({}, st); n.selectedOptionId = optionId; return n; });
      window.JarvisBridge.send('ui:option:select', { optionId: optionId });
      var s = getState();
      if (s.phase === 'completed') {
        store.set(function (st) { var n = Object.assign({}, st); n.report = rebuildReport(n); return n; });
      }
      var opt = (s.options || []).filter(function (o) { return o.id === optionId; })[0];
      toast('Option ' + optionId + (opt ? ' - ' + opt.tagline : '') + '. Review details, then confirm.', 'accent');
    },
    onConfirmOption: function (optionId) {
      store.set(function (st) {
        var n = Object.assign({}, st);
        n.confirmedOptionId = optionId;
        n.selectedOptionId = optionId;
        return n;
      });
      window.JarvisBridge.send('ui:option:confirm', { optionId: optionId });
      var s = getState();
      if (s.phase === 'completed') {
        store.set(function (st) { var n = Object.assign({}, st); n.report = rebuildReport(n); return n; });
      }
      toast('Option ' + optionId + ' confirmed. The report and summary now reflect your choice.', 'accent');
      D.announce('Option ' + optionId + ' confirmed.');
    },
    onOpenSource: function (sourceId, url) {
      window.JarvisBridge.send('ui:source:open', { sourceId: sourceId, url: url });
    },
    onCopyReport: function () {
      var s = getState();
      if (!s.report) return;
      var text = DEMO.reportToMarkdown(s.report);
      D.copyText(text).then(function (ok) {
        if (ok) toast('Report copied to the clipboard.', 'accent');
        else toast('Copy failed - your browser blocked clipboard access. Select the report text manually.', 'warn');
      });
      window.JarvisBridge.send('ui:report:copy', {});
    },
    onSourceFilter: function (type) {
      store.set(function (st) { var n = Object.assign({}, st); n.sourcesFilter = type; return n; });
    },
    onSwitchView: function (view) {
      userPickedView = true;
      store.set(function (st) { var n = Object.assign({}, st); n.view = view; return n; });
    },
    onSwitchFindingCat: function (cat) {
      store.set(function (st) { var n = Object.assign({}, st); n.activeFindingCat = cat; return n; });
    },
    onFindingRefClick: function (refId) {
      var panel = document.getElementById('panel-sources');
      if (panel) {
        panel.classList.remove('is-collapsed');
        var toggle = panel.querySelector('.panel-toggle');
        if (toggle) toggle.setAttribute('aria-expanded', 'true');
      }
      window.JDR_UI.flashSource(refId);
    }
  };

  /* ================= chrome wiring ================= */

  function wireChrome() {
    // Shared JARVIS microphone. The parent dashboard owns the only physical
    // audio stream; this iframe only requests it and receives transcripts.
    var researchVoiceButton = document.getElementById('btnResearchVoice');
    if (researchVoiceButton) {
      researchVoiceButton.addEventListener('click', function () {
        if (window.parent === window) {
          toast('Use the JARVIS dashboard to access the shared microphone.', 'warn');
          return;
        }
        try {
          window.parent.postMessage({
            source: 'jarvis-deep-research-ui',
            type: 'jarvis:voice-toggle',
            payload: { mode: 'deep_research' }
          }, window.location.origin);
        } catch (err) {
          toast('Could not reach the JARVIS voice controller: ' + (err.message || err), 'error');
        }
      });
    }
    window.addEventListener('message', function (event) {
      if (event.origin !== window.location.origin || event.source !== window.parent) return;
      var message = event.data;
      if (!message || message.source !== 'jarvis-runtime' || message.type !== 'jarvis:voice-state') return;
      var payload = message.payload || {};
      if (researchVoiceButton) {
        researchVoiceButton.setAttribute('aria-pressed', payload.active ? 'true' : 'false');
        researchVoiceButton.textContent = payload.active ? '■ Stop voice' : '🎙 Voice';
      }
      if (payload.error) {
        toast('Voice unavailable: ' + payload.error, 'error');
        return;
      }
      if (payload.transcript) {
        var researchInput = document.getElementById('researchInput');
        if (researchInput) {
          researchInput.value = String(payload.command || payload.transcript).slice(0, 2000);
          researchInput.focus();
          toast('Voice query captured. Review it and select Start research. The current research transport is demonstration-only.', 'accent');
        }
      }
    });

    // Clock
    var clock = document.getElementById('clock');
    function tickClock() { clock.textContent = D.formatClock(new Date()); }
    tickClock();
    window.setInterval(tickClock, 30000);

    // Navigation drawer (narrow layout)
    var app = document.getElementById('app');
    var navToggle = document.getElementById('navToggle');
    var backdrop = document.getElementById('sidebarBackdrop');
    function closeDrawer() {
      app.classList.remove('nav-open');
      navToggle.setAttribute('aria-expanded', 'false');
      backdrop.hidden = true;
    }
    navToggle.addEventListener('click', function () {
      var open = app.classList.toggle('nav-open');
      navToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      backdrop.hidden = !open;
    });
    backdrop.addEventListener('click', closeDrawer);

    // Sidebar collapse (wide layout)
    document.getElementById('collapseNav').addEventListener('click', function () {
      app.classList.toggle('nav-collapsed');
    });

    // Sidebar navigation: Deep Research is the only implemented mode.
    document.querySelectorAll('.side-link').forEach(function (btn) {
      btn.addEventListener('click', function () {
        closeDrawer();
        if (btn.dataset.nav !== 'research') {
          toast('"' + btn.querySelector('.side-label').textContent + '" is outside this prototype - only Deep Research mode is implemented.', 'warn');
        }
      });
    });

    // Demo popover
    var badge = document.getElementById('demoBadge');
    var popover = document.getElementById('demoPopover');
    badge.addEventListener('click', function (e) {
      e.stopPropagation();
      var open = popover.hidden;
      popover.hidden = !open;
      badge.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    document.addEventListener('click', function (e) {
      if (!popover.hidden && !popover.contains(e.target) && e.target !== badge) {
        popover.hidden = true;
        badge.setAttribute('aria-expanded', 'false');
      }
    });

    // Demo controls
    document.querySelectorAll('input[name="demoSpeed"]').forEach(function (radio) {
      radio.addEventListener('change', function () {
        window.JDR_demoTransport.speed = Number(radio.value);
        toast('Demo speed: ' + (Number(radio.value) === 0 ? 'instant' : radio.value + 'x'), 'accent');
      });
    });
    document.getElementById('btnSimSourceError').addEventListener('click', function () {
      var ok = window.JDR_demoTransport.failSource();
      if (!ok) toast('Start a research session first - the simulation applies while running.', 'warn');
      else toast('Failure injected: the next source fetch will fail and offer a retry.', 'warn');
    });
    document.getElementById('btnSimConnFail').addEventListener('click', function () {
      var ok = window.JDR_demoTransport.connFail();
      if (!ok) toast('Start a research session first - the simulation applies while running.', 'warn');
    });
    document.getElementById('btnResetDemo').addEventListener('click', function () {
      window.JDR_demoTransport.cancel('Demo state reset.');
      window.setTimeout(function () {
        stopElapsed();
        userPickedView = false;
        prevActiveStageId = null;
        prevHadFindings = false;
        store.reset(freshState());
      }, 60);
      popover.hidden = true;
      badge.setAttribute('aria-expanded', 'false');
      toast('Demo state reset.', 'accent');
    });

    // Report actions
    document.getElementById('btnCopyReport').addEventListener('click', function () { callbacks.onCopyReport(); });
    document.getElementById('btnNewResearch').addEventListener('click', function () { callbacks.onNewSession(); });

    // Summary "View full report"
    document.getElementById('summaryBody').addEventListener('click', function (e) {
      var btn = e.target.closest('[data-action="view-report"]');
      if (btn) callbacks.onSwitchView('report');
    });

    // Report reference links -> flash source panel
    document.getElementById('reportBody').addEventListener('click', function (e) {
      var link = e.target.closest('.report-ref-link');
      if (link && link.dataset.sourceId) callbacks.onFindingRefClick(link.dataset.sourceId);
    });

    // Global keyboard: Escape closes chrome layers (never the blocking question).
    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      if (!popover.hidden) { popover.hidden = true; badge.setAttribute('aria-expanded', 'false'); return; }
      if (app.classList.contains('nav-open')) closeDrawer();
    });
  }

  /* ================= question focus management ================= */

  var lastFocusedBeforeQuestion = null;

  function wireQuestionFocus() {
    var layer = document.getElementById('questionLayer');
    var card = layer.querySelector('.question-card');

    layer.addEventListener('keydown', function (e) {
      if (e.key !== 'Tab') return;
      var focusables = card.querySelectorAll('button, input');
      if (!focusables.length) return;
      var first = focusables[0];
      var last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
  }

  function watchQuestionFocus() {
    var had = false;
    store.subscribe(function (state) {
      var has = !!state.question;
      var layer = document.getElementById('questionLayer');
      if (has && !had) {
        lastFocusedBeforeQuestion = document.activeElement;
        window.setTimeout(function () {
          var firstChoice = layer.querySelector('.q-choice');
          if (firstChoice) firstChoice.focus();
          D.announce('JARVIS needs your decision. Research is paused.');
        }, 50);
      } else if (!has && had) {
        if (lastFocusedBeforeQuestion && document.body.contains(lastFocusedBeforeQuestion)) {
          lastFocusedBeforeQuestion.focus();
        }
      }
      had = has;
    });
  }

  /* ================= bridge wiring ================= */

  function wireBridge() {
    var RUNTIME_EVENTS = [
      'session:created', 'stages:sync', 'live:status', 'sources:upsert',
      'findings:upsert', 'question:raised', 'question:resolved',
      'recommendation:update', 'options:ready', 'summary:ready',
      'report:ready', 'progress:set', 'task:failed',
      'session:error', 'session:cancelled'
    ];
    RUNTIME_EVENTS.forEach(function (type) {
      window.JarvisBridge.on(type, function (payload) {
        applyRuntimeEvent(type, payload || {});
      });
    });

    var demoTransport = new window.JDR_DemoTransport(function (type, payload) {
      window.JarvisBridge.emit(type, payload);
    });
    window.JDR_demoTransport = demoTransport;
    // Keep the supplied scripted UI workflow available, while mirroring every
    // UI intent to the integrated parent/runtime. The parent/runtime explicitly
    // marks live AI research unavailable; this adapter never invents a backend.
    var transport = {
      handle: function (type, payload) {
        demoTransport.handle(type, payload || {});
        if (window.parent !== window) {
          try {
            window.parent.postMessage({
              source: 'jarvis-deep-research-ui', type: type, payload: payload || {}
            }, window.location.origin);
          } catch (_) { /* standalone/demo UI remains usable */ }
        }
      },
      attach: function () {}
    };
    window.JarvisBridge.setTransport(transport);
  }

  /* ================= boot ================= */

  function boot() {
    if (!window.JDR || !window.JDR_DEMO || !window.JDR_DemoTransport || !window.JarvisBridge || !window.JDR_UI) {
      document.body.insertAdjacentHTML('afterbegin',
        '<div style="position:fixed;inset:0;background:#04070f;color:#ff6b7a;display:flex;align-items:center;justify-content:center;font-family:Consolas,monospace;padding:24px;text-align:center">Failed to initialize: a script module is missing. Verify that all files under js/ are present.</div>');
      return;
    }

    // Demo data sanity check (stage weights must sum to 100).
    Object.keys(DEMO.scenarios).forEach(function (id) {
      var check = D.validateStages(DEMO.scenarios[id].stages);
      if (!check.ok && window.console && console.error) {
        console.error('[JDR] demo scenario "' + id + '" invalid: ' + check.reason);
      }
    });

    window.JDR_UI.init(callbacks);
    wireChrome();
    wireQuestionFocus();
    wireBridge();
    watchQuestionFocus();

    store.subscribe(function (state) {
      window.JDR_UI.render(state);
    });
    window.JDR_UI.render(store.get());

    // The mode host may pass the query that followed the activation phrase.
    // Start the local labelled demonstration only when a non-empty query was
    // supplied; this is not live web research or AI reasoning.
    try {
      var params = new URLSearchParams(window.location.search);
      var initialQuery = (params.get('q') || '').trim();
      var input = document.getElementById('researchInput');
      if (initialQuery && input) {
        input.value = initialQuery;
        window.setTimeout(function () { callbacks.onStart(initialQuery, 'generic'); }, 180);
      }
    } catch (_) { /* URLSearchParams may be unavailable in very old browsers */ }
  }

  window.JDR_APP = {
    getState: getState,
    toast: toast,
    callbacks: callbacks
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
