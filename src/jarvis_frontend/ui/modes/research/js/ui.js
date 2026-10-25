/* ==========================================================================
   J.A.R.V.I.S. - Deep Research Mode UI
   ui.js - state-driven rendering layer.

   Every region renders purely from the application store. This module
   holds no business state of its own: it reads state passed by app.js,
   paints the DOM, and forwards user intents through callbacks supplied
   to init(). All dynamic content is HTML-escaped via JDR.esc().
   ========================================================================== */
(function () {
  'use strict';

  var D = window.JDR;
  var DEMO = window.JDR_DEMO;

  var el = {}; // cached elements

  var VERIFY_META = {
    'verified':    { label: 'Verified',    cls: 'v-verified' },
    'cross-checked': { label: 'Cross-checked', cls: 'v-cross' },
    'pending':     { label: 'Pending',    cls: 'v-pending' },
    'unverified':  { label: 'Unverified', cls: 'v-unverified' }
  };

  var CHANNEL_ICONS = {
    web: '<circle cx="12" cy="12" r="7.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M4.5 12h15M12 4.5c2.6 2.4 2.6 12.6 0 15M12 4.5c-2.6 2.4-2.6 12.6 0 15" fill="none" stroke="currentColor" stroke-width="1.2"/>',
    docs: '<path d="M7 4h6.5L18 8.5V20H7z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M13.5 4v4.5H18" fill="none" stroke="currentColor" stroke-width="1.2"/>',
    news: '<rect x="4.5" y="6" width="15" height="12.5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M7.5 9.5h5M7.5 12.5h9M7.5 15.5h9" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/>',
    forums: '<path d="M5 6.8A1.8 1.8 0 0 1 6.8 5h10.4A1.8 1.8 0 0 1 19 6.8v6.4a1.8 1.8 0 0 1-1.8 1.8H10l-4.2 3.6V15A1.8 1.8 0 0 1 5 13.2z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/>',
    repos: '<rect x="5" y="5" width="14" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M5 10h14M10 10v9" stroke="currentColor" stroke-width="1.2"/>',
    models: '<rect x="7" y="7" width="10" height="10" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M10 4v3M14 4v3M10 17v3M14 17v3M4 10h3M4 14h3M17 10h3M17 14h3" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/>'
  };

  var TRAIL_BY_STAGE = {
    st1: 'Scoping · Extracting constraints',
    st2: 'Scanning · Shortlisting',
    st3: 'Fetching · Extracting claims',
    st4: 'Corroborating · Flagging',
    st5: 'Scoring · Weighing',
    st6: 'Assembling · Referencing'
  };

  var callbacks = null;
  var lastElapsedMs = 0;

  /* ================= helpers ================= */

  function byId(id) { return document.getElementById(id); }

  function setProgressVar(node, percent) {
    node.style.setProperty('--p', String(percent));
  }

  function firstActiveStage(state) {
    for (var i = 0; i < state.stages.length; i++) {
      if (state.stages[i].status === 'active') return state.stages[i];
    }
    return null;
  }

  function refIndexOf(state, sourceId) {
    var order = DEMO.orderRefs(state.findings);
    return order.indexOf(sourceId) + 1; // 0 when unreferenced
  }

  /* ================= region renderers ================= */

  function renderChrome(state) {
    el.app.setAttribute('data-phase', state.phase);

    el.liveStatus.textContent = state.liveStatus;
    var timingVisible = state.phase === 'running' || state.phase === 'awaiting';
    el.elapsed.hidden = !timingVisible;
    if (timingVisible) el.elapsed.textContent = D.formatElapsed(lastElapsedMs);

    var trail = '';
    if (state.phase === 'awaiting') {
      trail = 'Waiting for your decision';
    } else if (state.phase === 'running') {
      var active = firstActiveStage(state);
      trail = active ? (TRAIL_BY_STAGE[active.id] || 'Investigating') : 'Investigating';
    } else if (state.phase === 'completed') {
      trail = 'Report ready';
    }
    el.thinkingTrail.textContent = trail;

    // View tabs visibility + enablement
    var hasSession = state.phase !== 'idle';
    el.viewTabs.hidden = !hasSession;
    el.tabFindings.disabled = !(hasSession && findingsCount(state) > 0);
    el.tabReport.disabled = !(hasSession && !!state.report);
    setActiveView(state.view);
  }

  function findingsCount(state) {
    var f = state.findings, n = 0, k;
    for (k in f) { if (Object.prototype.hasOwnProperty.call(f, k)) n += f[k].length; }
    return n;
  }

  var VIEWS = { core: 'coreView', findings: 'findingsView', report: 'reportView' };
  var TABS = { core: 'tabCore', findings: 'tabFindings', report: 'tabReport' };

  function setActiveView(view) {
    Object.keys(VIEWS).forEach(function (key) {
      var pane = el[VIEWS[key]];
      var tab = el[TABS[key]];
      var on = key === view;
      pane.hidden = !on;
      tab.classList.toggle('is-active', on);
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
    });
  }

  function renderOrb(state) {
    var percent = D.computeProgress(state.stages);
    if (state.progressOverride !== null && state.progressOverride !== undefined) percent = state.progressOverride;
    setProgressVar(el.orb, percent);

    var caption = 'Deep Research';
    if (state.phase === 'running') caption = 'Investigating - ' + percent + '%';
    else if (state.phase === 'awaiting') caption = 'Awaiting decision';
    else if (state.phase === 'completed') caption = 'Complete';
    else if (state.phase === 'cancelled') caption = 'Stopped';
    else if (state.phase === 'error') caption = 'Fault';
    el.orbCaption.textContent = caption;

    var hint = '';
    if (state.phase === 'idle') hint = 'Ready for research. Enter a question below or pick a suggestion.';
    else if (state.phase === 'running') hint = 'JARVIS is investigating stage by stage. The ring tracks real pipeline state, not a fake timer.';
    else if (state.phase === 'awaiting') hint = 'Research is paused - a question requires your decision.';
    else if (state.phase === 'completed') hint = 'Research complete. The report is open in the Report view.';
    else if (state.phase === 'cancelled') hint = 'Session stopped. Partial results remain in the side panels.';
    else if (state.phase === 'error') hint = 'The session hit an error. Retry or return to standby.';
    el.orbHint.textContent = hint;

    el.errorCard.hidden = state.phase !== 'error';
    el.cancelCard.hidden = state.phase !== 'cancelled';
    if (state.error) el.errorMessage.textContent = state.error.message;
    if (state.phase === 'cancelled' && state.cancelReason) {
      el.cancelCard.querySelector('p').textContent = state.cancelReason + ' Partial results were kept for review.';
    }
  }

  function renderProgress(state) {
    var percent = D.computeProgress(state.stages);
    if (state.progressOverride !== null && state.progressOverride !== undefined) percent = state.progressOverride;

    el.progressDonut.classList.toggle('is-idle', state.phase === 'idle');
    setProgressVar(el.progressDonut, percent);
    el.progressPercent.textContent = state.phase === 'idle' ? '--' : percent + '%';
    el.progressDonut.setAttribute('aria-label',
      state.phase === 'idle' ? 'Research progress: no active session' : 'Research progress: ' + percent + ' percent');

    var phaseLabel = 'Standby';
    if (state.phase === 'running') phaseLabel = 'Investigating';
    else if (state.phase === 'awaiting') phaseLabel = 'Paused - decision needed';
    else if (state.phase === 'completed') phaseLabel = 'Complete';
    else if (state.phase === 'cancelled') phaseLabel = 'Cancelled';
    else if (state.phase === 'error') phaseLabel = 'Error';
    el.progressPhase.textContent = phaseLabel;
    el.progressSub.textContent = state.phase === 'idle'
      ? 'No active session'
      : (state.query.length > 64 ? state.query.slice(0, 64) + '...' : state.query);

    var html = '';
    for (var i = 0; i < state.stages.length; i++) {
      var s = state.stages[i];
      var cls = s.status === 'done' ? 'is-done' : s.status === 'active' ? 'is-active' : s.status === 'failed' ? 'is-failed' : '';
      html += '<li class="' + cls + '"><span class="ps-dot" aria-hidden="true"></span><span>' + D.esc(s.title) + '</span></li>';
    }
    el.progressStages.innerHTML = html;

    var showStop = state.phase === 'running' || state.phase === 'awaiting';
    var showRetry = !!state.failedTask;
    el.progressActions.hidden = !(showStop || showRetry);
    var note = byId('failedNote');
    if (showRetry) {
      if (!note) {
        note = document.createElement('p');
        note.id = 'failedNote';
        note.className = 'failed-note';
        el.progressActions.insertBefore(note, el.progressActions.firstChild);
      }
      note.textContent = state.failedTask.message;
    } else if (note) {
      note.remove();
    }
    if (!byId('btnRetryTask')) {
      var btn = document.createElement('button');
      btn.id = 'btnRetryTask';
      btn.type = 'button';
      btn.className = 'btn btn-ghost btn-sm';
      btn.textContent = 'Retry failed step';
      btn.addEventListener('click', function () { callbacks.onRetryTask(); });
      el.progressActions.appendChild(btn);
    }
    byId('btnRetryTask').hidden = !showRetry;
    el.btnStop2.hidden = !showStop;
  }

    function renderSources(state) {
    // Channels with live counts
    var counts = {};
    state.sources.forEach(function (s) { counts[s.type] = (counts[s.type] || 0) + 1; });
    var html = '';
    DEMO.CHANNELS.forEach(function (ch) {
      var active = state.sourcesFilter === ch.id ? ' is-active' : '';
      var count = counts[ch.id] || 0;
      html += '<li><button type="button" class="source-channel' + active + '" data-channel="' + ch.id + '"' +
        (state.sources.length ? '' : ' disabled') +
        ' aria-label="' + D.esc(ch.label) + ' - ' + count + (count === 1 ? ' source' : ' sources') + '">' +
        '<span class="ch-icon"><svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">' + CHANNEL_ICONS[ch.id] + '</svg></span>' +
        '<span>' + D.esc(ch.label) + '</span>' +
        '<span class="ch-count">' + count + '</span></button></li>';
    });
    el.sourceChannels.innerHTML = html;

    // Filtered entry list
    var list = state.sourcesFilter === 'all'
      ? state.sources
      : state.sources.filter(function (s) { return s.type === state.sourcesFilter; });

    el.sourcesCount.textContent = list.length + (list.length === 1 ? ' source' : ' sources');
    el.btnSourcesAll.hidden = state.sourcesFilter === 'all' || state.sources.length === 0;

    if (!state.sources.length) {
      el.sourceList.innerHTML = state.sourcesStreaming ? skeletonHtml(2) : '';
      el.sourcesEmpty.hidden = state.sourcesStreaming;
      return;
    }
    el.sourcesEmpty.hidden = true;

    var out = '';
    for (var i = 0; i < list.length; i++) {
      var s = list[i];
      var meta = VERIFY_META[s.verification] || VERIFY_META.unverified;
      var link = s.url
        ? '<a class="btn btn-sm btn-ghost source-open" href="' + D.esc(s.url) + '" target="_blank" rel="noopener noreferrer" data-source-id="' + D.esc(s.id) + '">Open</a>'
        : '<button type="button" class="btn btn-sm btn-ghost" disabled>No link</button>';
      out += '<li class="source-item" data-source="' + D.esc(s.id) + '">' +
        '<div class="source-top"><span class="source-type-chip">' + D.esc(s.type) + '</span>' +
        '<h3 class="source-title">' + D.esc(s.title) + '</h3></div>' +
        '<p class="source-domain">' + D.esc(s.domain) + '</p>' +
        '<p class="source-summary">' + D.esc(s.summary) + '</p>' +
        '<div class="source-foot">' +
        '<span class="vbadge ' + meta.cls + '">' + meta.label + '</span>' +
        '<span class="relevance"><span class="rel-bar"><span style="width:' + Number(s.relevance) + '%"></span></span>' +
        '<span class="rel-num mono">' + Number(s.relevance) + '%</span></span>' +
        link +
        '</div></li>';
    }
    if (state.sourcesStreaming) out += skeletonHtml(2);
    el.sourceList.innerHTML = out;
  }

  function skeletonHtml(n) {
    var out = '';
    for (var i = 0; i < n; i++) {
      out += '<li class="source-skeleton" aria-hidden="true">' +
        '<div class="sk-line w60"></div><div class="sk-line w85"></div></li>';
    }
    return out;
  }

  function renderOptions(state) {
    el.panelOptions.hidden = !state.options || !state.options.length;
    if (!state.options || !state.options.length) return;

    el.optionsIntro.textContent = state.optionsIntro || '';

    var out = '';
    for (var i = 0; i < state.options.length; i++) {
      var o = state.options[i];
      var isSelected = state.selectedOptionId === o.id;
      var isConfirmed = state.confirmedOptionId === o.id;
      var cardCls = 'option-card' + (isConfirmed ? ' is-confirmed' : isSelected ? ' is-selected' : '');
      // The Recommended badge always follows the live recommendation, so an
      // answer to a blocking question can re-rank options visually.
      var tag = o.id === state.recommendedId ? 'Recommended'
        : (o.tag === 'Recommended' ? 'Good' : o.tag);
      var tagCls = String(tag || '').toLowerCase();

      var scores = '';
      Object.keys(o.scores || {}).forEach(function (k) {
        var v = o.scores[k];
        scores += '<div class="score-row"><span class="sc-label">' + D.esc(k) + '</span>' +
          '<span class="sc-bar"><span style="width:' + (v * 10) + '%"></span></span>' +
          '<span class="sc-num">' + Number(v) + '</span></div>';
      });

      var pros = (o.pros || []).map(function (p) { return '<li>' + D.esc(p) + '</li>'; }).join('');
      var cons = (o.cons || []).map(function (c) { return '<li>' + D.esc(c) + '</li>'; }).join('');
      var evCls = String(o.evidence || '').toLowerCase();

      var foot;
      if (isConfirmed) {
        foot = '<div class="option-foot"><span class="option-confirm-note">Confirmed choice</span></div>';
      } else {
        foot = '<div class="option-foot">' +
          '<button type="button" class="btn btn-sm btn-ghost opt-select" role="radio" aria-checked="' + (isSelected ? 'true' : 'false') + '">' +
          (isSelected ? 'Selected' : 'Select') + '</button>' +
          (isSelected ? '<button type="button" class="btn btn-sm btn-primary opt-confirm">Confirm choice</button>' : '') +
          '</div>';
      }

      out += '<article class="' + cardCls + '" data-option="' + D.esc(o.id) + '">' +
        '<div class="option-head"><span class="option-key mono">' + D.esc(o.id) + '</span>' +
        '<h3 class="option-name">' + D.esc(o.name) + '</h3>' +
        '<span class="option-tag tag-' + tagCls + '">' + D.esc(tag) + '</span></div>' +
        '<p class="option-sub">' + D.esc(o.tagline) + '</p>' +
        '<div class="option-scores">' + scores + '</div>' +
        '<button type="button" class="option-more" aria-expanded="false">Details ' +
        '<svg viewBox="0 0 24 24" width="12" height="12" aria-hidden="true"><path d="m6 10 6 6 6-6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></button>' +
        '<div class="option-detail" hidden>' +
        '<div class="option-cols"><div class="option-col pros"><h4>Advantages</h4><ul>' + pros + '</ul></div>' +
        '<div class="option-col cons"><h4>Disadvantages</h4><ul>' + cons + '</ul></div></div>' +
        '<p class="option-evidence"><span class="ev-strength ev-' + evCls + '">' + D.esc(o.evidence) + ' evidence</span>' +
        '<span>Trade-off: ' + D.esc(o.tradeoff) + '</span></p>' +
        '</div>' + foot + '</article>';
    }
    el.optionsList.innerHTML = out;
  }

  function renderSummary(state) {
    el.panelSummary.hidden = !state.summary;
    if (!state.summary) return;
    var html = '';
    if (state.summary.choiceNote) {
      html += '<p class="summary-choice-note">' + D.esc(state.summary.choiceNote) + '</p>';
    }
    html += '<p>' + D.esc(state.summary.text) + '</p>';
    if (state.summary.advice) html += '<p class="summary-advice">' + D.esc(state.summary.advice) + '</p>';
    if (state.report) {
      html += '<div class="summary-actions"><button type="button" class="btn btn-primary btn-sm" data-action="view-report">View full report</button></div>';
    }
    el.summaryBody.innerHTML = html;
  }

  function renderFindings(state) {
    var cats = [
      { id: 'key', label: 'Key findings' },
      { id: 'supporting', label: 'Supporting evidence' },
      { id: 'conflicting', label: 'Conflicting evidence' },
      { id: 'uncertainties', label: 'Uncertainties' },
      { id: 'conclusions', label: 'Conclusions' },
      { id: 'open', label: 'Open questions' }
    ];
    var order = DEMO.orderRefs(state.findings);
    var tabs = '';
    cats.forEach(function (c) {
      var n = (state.findings[c.id] || []).length;
      tabs += '<button type="button" class="ftab' + (state.activeFindingCat === c.id ? ' is-active' : '') + '" role="tab" aria-selected="' +
        (state.activeFindingCat === c.id ? 'true' : 'false') + '" data-fcat="' + c.id + '">' + c.label +
        (n ? '<span class="ft-count">' + n + '</span>' : '') + '</button>';
    });
    el.findingsTablist.innerHTML = tabs;

    var items = state.findings[state.activeFindingCat] || [];
    if (!items.length) {
      el.findingsBody.innerHTML = '<p class="findings-empty">Nothing recorded in this category yet. Findings appear as the pipeline advances.</p>';
      return;
    }
    var out = '';
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      var chips = '';
      (it.refs || []).forEach(function (refId) {
        var n = order.indexOf(refId) + 1;
        if (n > 0) chips += '<button type="button" class="ref-chip" data-ref="' + D.esc(refId) + '" title="Show source in the Sources panel">[' + n + ']</button>';
      });
      out += '<div class="finding-item is-' + state.activeFindingCat + '"><p>' + D.esc(it.text) + '</p>' +
        (chips ? '<div class="finding-refs">' + chips + '</div>' : '') + '</div>';
    }
    el.findingsBody.innerHTML = out;
  }

  function renderReport(state) {
    var has = !!state.report;
    el.reportEmpty.hidden = has;
    el.reportWrap.hidden = !has;
    if (!has) return;
    el.reportBody.innerHTML = buildReportHtml(state.report);
  }

  function buildReportHtml(report) {
    var esc = D.esc;
    var html = '<h2 class="report-title">' + esc(report.title) + '</h2>';
    var when = report.generatedAt instanceof Date ? report.generatedAt.toLocaleString() : esc(report.generatedAt);
    html += '<p class="report-meta">Query: ' + esc(report.query) + ' &middot; Generated: ' + when +
      (report.durationLabel ? ' &middot; Duration: ' + esc(report.durationLabel) : '') + '</p>';
    if (report.demoNote) html += '<p class="report-demo-note">' + esc(report.demoNote) + '</p>';

    report.sections.forEach(function (s) {
      html += '<h3>' + esc(s.heading) + '</h3>';
      if (s.type === 'para') {
        html += '<p>' + esc(s.body) + '</p>';
      } else if (s.type === 'list') {
        html += '<ul>' + s.items.map(function (it) {
          var refs = (it.refs || []).map(function (n) { return '<span class="ref-inline">[' + n + ']</span>'; }).join('');
          return '<li>' + esc(it.text) + refs + '</li>';
        }).join('') + '</ul>';
      } else if (s.type === 'option') {
        html += '<div class="report-option-box"><p class="opt-name">Option ' + esc(s.option.id) + ': ' + esc(s.option.name) + '</p>' +
          '<p>' + esc(s.option.tagline) + '</p>' +
          '<p>Evidence strength: ' + esc(s.option.evidence) + '. ' + esc(s.option.note) + '</p></div>';
      }
    });

    if (report.references && report.references.length) {
      html += '<h3>Evidence references</h3><ol class="report-refs">';
      report.references.forEach(function (src, i) {
        var link = src.url
          ? '<a class="report-ref-link" href="' + esc(src.url) + '" target="_blank" rel="noopener noreferrer" data-source-id="' + esc(src.id) + '">' + esc(src.title) + '</a>'
          : esc(src.title);
        html += '<li>' + link + ' - ' + esc(src.domain) + (src.url ? '' : ' (no link)') + '</li>';
      });
      html += '</ol>';
    }
    return html;
  }

  function renderQuestion(state) {
    var q = state.question;
    el.questionLayer.hidden = !q;
    el.questionLayer.setAttribute('aria-hidden', q ? 'false' : 'true');
    if (!q) return;
    el.questionText.textContent = q.text;
    var out = '';
    (q.choices || []).forEach(function (c) {
      var isDefault = c.id === q.defaultChoiceId;
      out += '<button type="button" class="q-choice' + (isDefault ? ' q-default' : '') + '" data-choice="' + D.esc(c.id) + '">' +
        '<span class="qc-label">' + D.esc(c.label) + '</span>' +
        (c.detail ? '<span class="qc-detail">' + D.esc(c.detail) + '</span>' : '') + '</button>';
    });
    el.questionChoices.innerHTML = out;
    el.questionFreeWrap.hidden = !q.allowFreeText;
    var defChoice = (q.choices || []).filter(function (c) { return c.id === q.defaultChoiceId; })[0];
    if (defChoice) {
      el.questionDefault.hidden = false;
      el.questionDefault.textContent = 'Use "' + defChoice.label + '"';
    } else {
      el.questionDefault.hidden = true;
    }
  }

  function renderComposer(state) {
    var phase = state.phase;
    var running = phase === 'running' || phase === 'awaiting';
    el.researchInput.disabled = running;
    if (running) {
      el.researchInput.value = state.query;
    } else if (phase === 'completed') {
      el.researchInput.placeholder = 'Ask a follow-up - starts a new research session';
    } else if (phase === 'idle') {
      el.researchInput.placeholder = 'What do you suggest? Ask JARVIS to research something';
    }
    el.btnStart.hidden = running;
    el.btnStart.disabled = running;
    el.btnStop.hidden = !running;
    el.btnClear.hidden = running;

    // Contextual quick chips
    var html = '';
    var showDecision = phase === 'completed' && state.options && !state.confirmedOptionId;
    var showSamples = !showDecision && (phase === 'idle' || phase === 'completed' || phase === 'cancelled' || phase === 'error');
    if (showSamples) {
      Object.keys(DEMO.scenarios).forEach(function (id) {
        var sc = DEMO.scenarios[id];
        html += '<button type="button" class="chip" data-scenario="' + id + '">' + D.esc(sc.label) + '</button>';
      });
    } else if (showDecision) {
      state.options.forEach(function (o) {
        html += '<button type="button" class="chip chip-accent" data-pick-option="' + D.esc(o.id) + '">Go with Option ' + D.esc(o.id) + '</button>';
      });
    }
    el.sampleChips.innerHTML = html;
  }

  /* ================= top-level render ================= */

  function render(state) {
    renderChrome(state);
    renderOrb(state);
    renderProgress(state);
    renderSources(state);
    renderOptions(state);
    renderSummary(state);
    renderFindings(state);
    renderReport(state);
    renderQuestion(state);
    renderComposer(state);
  }

  function flashSource(sourceId) {
    var node = el.sourceList.querySelector('[data-source="' + sourceId + '"]');
    if (!node) return;
    node.scrollIntoView({ block: 'nearest', behavior: D.prefersReducedMotion() ? 'auto' : 'smooth' });
    node.classList.add('is-flash');
    window.setTimeout(function () { node.classList.remove('is-flash'); }, 1600);
  }

  function setElapsed(ms) {
    lastElapsedMs = ms;
    el.elapsed.textContent = D.formatElapsed(ms);
  }

  function setComposerError(message) {
    el.researchError.textContent = message || '';
    el.researchForm.classList.toggle('is-invalid', !!message);
    if (message) D.announce(message);
  }

  /* ================= DOM wiring ================= */

  function init(cbs) {
    callbacks = cbs;
    el = {
      app: byId('app'),
      liveStatus: byId('liveStatus'),
      thinkingTrail: byId('thinkingTrail'),
      elapsed: byId('elapsed'),
      viewTabs: byId('viewTabs'),
      tabCore: byId('tabCore'), tabFindings: byId('tabFindings'), tabReport: byId('tabReport'),
      coreView: byId('coreView'), findingsView: byId('findingsView'), reportView: byId('reportView'),
      orb: byId('orb'), orbArc: byId('orbArc'), orbCaption: byId('orbCaption'), orbHint: byId('orbHint'),
      errorCard: byId('errorCard'), errorMessage: byId('errorMessage'),
      cancelCard: byId('cancelCard'),
      progressDonut: byId('progressDonut'), progressPercent: byId('progressPercent'),
      progressPhase: byId('progressPhase'), progressSub: byId('progressSub'),
      progressStages: byId('progressStages'), progressActions: byId('progressActions'), btnStop2: byId('btnStop2'),
      sourceChannels: byId('sourceChannels'), sourcesCount: byId('sourcesCount'),
      btnSourcesAll: byId('btnSourcesAll'), sourceList: byId('sourceList'), sourcesEmpty: byId('sourcesEmpty'),
      panelOptions: byId('panel-options'), optionsIntro: byId('optionsIntro'), optionsList: byId('optionsList'),
      panelSummary: byId('panel-summary'), summaryBody: byId('summaryBody'),
      findingsTablist: byId('findingsTablist'), findingsBody: byId('findingsBody'),
      reportEmpty: byId('reportEmpty'), reportWrap: byId('reportWrap'), reportBody: byId('reportBody'),
      questionLayer: byId('questionLayer'), questionText: byId('questionText'),
      questionChoices: byId('questionChoices'), questionFreeWrap: byId('questionFreeWrap'),
      questionFree: byId('questionFree'), questionFreeSubmit: byId('questionFreeSubmit'),
      questionDefault: byId('questionDefault'),
      researchForm: byId('researchForm'), researchInput: byId('researchInput'),
      researchError: byId('researchError'),
      btnStart: byId('btnStart'), btnStop: byId('btnStop'), btnClear: byId('btnClear'),
      sampleChips: byId('sampleChips')
    };

    wirePanelToggles();
    wireViewTabs();
    wireComposer();
    wireChips();
    wireOptions();
    wireSources();
    wireFindings();
    wireQuestion();
    wireStateCards();
  }

  function wirePanelToggles() {
    document.querySelectorAll('.panel-toggle').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var panel = btn.closest('.panel');
        var collapsed = panel.classList.toggle('is-collapsed');
        btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
        var label = btn.getAttribute('aria-label') || '';
        btn.setAttribute('aria-label', collapsed ? label.replace('Collapse', 'Expand') : label.replace('Expand', 'Collapse'));
      });
    });
  }

  function wireViewTabs() {
    var tabs = [el.tabCore, el.tabFindings, el.tabReport];
    tabs.forEach(function (tab, idx) {
      tab.addEventListener('click', function () { callbacks.onSwitchView(tab.id.replace('tab', '').toLowerCase()); });
      tab.addEventListener('keydown', function (e) {
        var dir = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
        if (!dir) return;
        e.preventDefault();
        for (var step = 1; step <= tabs.length; step++) {
          var next = tabs[(idx + dir * step + tabs.length * 2) % tabs.length];
          if (!next.disabled) { next.focus(); next.click(); break; }
        }
      });
    });
  }

  function wireComposer() {
    el.researchForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var q = el.researchInput.value.trim();
      if (!q) { setComposerError('Enter a research question first.'); el.researchInput.focus(); return; }
      setComposerError('');
      callbacks.onStart(q, null);
    });
    el.btnClear.addEventListener('click', function () {
      el.researchInput.value = '';
      setComposerError('');
      el.researchInput.focus();
    });
    el.btnStop.addEventListener('click', function () { callbacks.onStop(); });
    el.btnStop2.addEventListener('click', function () { callbacks.onStop(); });
  }

  function wireChips() {
    el.sampleChips.addEventListener('click', function (e) {
      var chip = e.target.closest('.chip');
      if (!chip) return;
      if (chip.dataset.scenario) {
        el.researchInput.value = DEMO.scenarios[chip.dataset.scenario].query;
        setComposerError('');
        callbacks.onStart(DEMO.scenarios[chip.dataset.scenario].query, chip.dataset.scenario);
      } else if (chip.dataset.pickOption) {
        callbacks.onSelectOption(chip.dataset.pickOption);
      }
    });
  }

  function wireOptions() {
    el.optionsList.addEventListener('click', function (e) {
      var more = e.target.closest('.option-more');
      if (more) {
        var card = more.closest('.option-card');
        var detail = card.querySelector('.option-detail');
        var open = detail.hidden;
        detail.hidden = !open;
        more.setAttribute('aria-expanded', open ? 'true' : 'false');
        return;
      }
      var confirmBtn = e.target.closest('.opt-confirm');
      if (confirmBtn) {
        callbacks.onConfirmOption(confirmBtn.closest('.option-card').dataset.option);
        return;
      }
      var selectBtn = e.target.closest('.opt-select');
      if (selectBtn) {
        callbacks.onSelectOption(selectBtn.closest('.option-card').dataset.option);
      }
    });
  }

  function wireSources() {
    el.sourceChannels.addEventListener('click', function (e) {
      var btn = e.target.closest('.source-channel');
      if (!btn || btn.disabled) return;
      callbacks.onSourceFilter(btn.dataset.channel);
    });
    el.btnSourcesAll.addEventListener('click', function () { callbacks.onSourceFilter('all'); });
    el.sourceList.addEventListener('click', function (e) {
      var link = e.target.closest('.source-open');
      if (link) callbacks.onOpenSource(link.dataset.sourceId, link.href);
    });
  }

  function wireFindings() {
    el.findingsTablist.addEventListener('click', function (e) {
      var tab = e.target.closest('.ftab');
      if (tab) callbacks.onSwitchFindingCat(tab.dataset.fcat);
    });
    el.findingsTablist.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      e.preventDefault();
      var tabs = Array.prototype.slice.call(el.findingsTablist.querySelectorAll('.ftab'));
      var idx = tabs.indexOf(document.activeElement);
      if (idx === -1) return;
      var dir = e.key === 'ArrowRight' ? 1 : -1;
      var next = tabs[(idx + dir + tabs.length) % tabs.length];
      next.focus(); next.click();
    });
    el.findingsBody.addEventListener('click', function (e) {
      var chip = e.target.closest('.ref-chip');
      if (chip) callbacks.onFindingRefClick(chip.dataset.ref);
    });
  }

  function wireQuestion() {
    el.questionChoices.addEventListener('click', function (e) {
      var choice = e.target.closest('.q-choice');
      if (choice) callbacks.onAnswer({ choiceId: choice.dataset.choice, text: '' });
    });
    el.questionDefault.addEventListener('click', function () {
      var q = window.JDR_APP.getState().question;
      if (q) callbacks.onAnswer({ choiceId: q.defaultChoiceId, text: '' });
    });
    el.questionFreeSubmit.addEventListener('click', function () {
      var text = el.questionFree.value.trim();
      if (!text) { el.questionFree.focus(); return; }
      callbacks.onAnswer({ choiceId: null, text: text });
      el.questionFree.value = '';
    });
    el.questionFree.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); el.questionFreeSubmit.click(); }
    });
  }

  function wireStateCards() {
    byId('btnRetrySession').addEventListener('click', function () { callbacks.onRetrySession(); });
    byId('btnErrorCancel').addEventListener('click', function () { callbacks.onNewSession(); });
    byId('btnNewResearch2').addEventListener('click', function () { callbacks.onNewSession(); });
  }

  /* ================= export ================= */

  window.JDR_UI = {
    init: init,
    render: render,
    setElapsed: setElapsed,
    setComposerError: setComposerError,
        flashSource: flashSource
  };
})();