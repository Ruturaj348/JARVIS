/* ============================================================================
   J.A.R.V.I.S. COMBAT MODE — app.js
   Main controller. Wires the store, adapter, animation and DOM together and
   runs the local demonstration scenarios.

   IMPORTANT: every visible control performs a real UI action. Nothing here
   touches the operating system, executes commands, or fakes backend activity.
   In standalone mode all task progress is clearly labelled as a demonstration.
   ========================================================================== */
(function (global) {
  'use strict';

  var store = CombatState.createStore('READY');
  var adapter = global.JARVISCombatAdapter;
  var animation = null;

  /* ------------------------------ elements ------------------------------ */
  function el(id) { return document.getElementById(id); }

  var els = {
    body: document.body,
    coreStateLabel: el('coreStateLabel'),
    statusCaption: el('statusCaption'),
    captionTimer: el('captionTimer'),
    statusDot: el('statusDot'),
    systemsLine: el('systemsLine'),
    modeLine: el('modeLine'),
    feedList: el('feedList'),
    taskPanel: el('taskPanel'),
    taskBody: el('taskBody'),
    taskEmpty: el('taskEmpty'),
    taskContent: el('taskContent'),
    taskTitle: el('taskTitle'),
    taskProgressBar: el('taskProgressBar'),
    taskPct: el('taskPct'),
    taskSteps: el('taskSteps'),
    stepDetail: el('stepDetail'),
    taskLog: el('taskLog'),
    taskSummary: el('taskSummary'),
    taskSummaryText: el('taskSummaryText'),
    taskError: el('taskError'),
    taskErrorCode: el('taskErrorCode'),
    taskErrorMessage: el('taskErrorMessage'),
    btnToggleTask: el('btnToggleTask'),
    btnToggleLog: el('btnToggleLog'),
    btnReturnReady: el('btnReturnReady'),
    btnRetry: el('btnRetry'),
    btnErrorReset: el('btnErrorReset'),
    commandBar: el('commandBar'),
    commandInput: el('commandInput'),
    btnSend: el('btnSend'),
    btnAbort: el('btnAbort'),
    btnMic: el('btnMic'),
    btnReset: el('btnReset'),
    decisionOverlay: el('decisionOverlay'),
    decisionTag: el('decisionTag'),
    decisionTitle: el('decisionTitle'),
    decisionMessage: el('decisionMessage'),
    decisionConsequence: el('decisionConsequence'),
    btnApprove: el('btnApprove'),
    btnReject: el('btnReject'),
    helpOverlay: el('helpOverlay'),
    btnHelp: el('btnHelp'),
    btnHelpClose: el('btnHelpClose'),
    toast: el('toast'),
    progressRing: el('progressRing')
  };

  var MODE_LINES = {
    READY: 'COMBAT MODE ACTIVATED',
    LISTENING: 'RECEIVING INPUT',
    ANALYZING: 'ANALYZING REQUEST',
    EXECUTING: 'EXECUTING TASK',
    AWAITING_INPUT: 'DECISION REQUIRED',
    COMPLETED: 'TASK COMPLETED',
    ERROR: 'SYSTEM FAULT DETECTED'
  };

  var SYSTEMS_LINES = {
    READY: 'SYSTEMS ONLINE',
    LISTENING: 'SYSTEMS ONLINE',
    ANALYZING: 'SYSTEMS ONLINE',
    EXECUTING: 'SYSTEMS ONLINE',
    AWAITING_INPUT: 'SYSTEMS HOLDING',
    COMPLETED: 'SYSTEMS NOMINAL',
    ERROR: 'SYSTEMS DEGRADED'
  };

  var TASK_ALLOWED_FROM = ['READY', 'COMPLETED', 'ERROR'];
  var ACTION_BLOCKED_MSG = 'Unavailable while a task is active — abort first (Esc).';

  /* ------------------------------ helpers ------------------------------ */

  var toastTimer = 0;
  function toast(text) {
    els.toast.textContent = text;
    els.toast.hidden = false;
    global.clearTimeout(toastTimer);
    toastTimer = global.setTimeout(function () { els.toast.hidden = true; }, 3200);
  }

  function fmtClock(ts) {
    var d = new Date(ts);
    function p(n) { return (n < 10 ? '0' : '') + n; }
    return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  }

  function trimFeed() {
    while (els.feedList.children.length > 4) {
      els.feedList.removeChild(els.feedList.firstChild);
    }
  }

  /* ------------------------------ rendering ---------------------------- */

  function renderState(ev) {
    var s = store.get();
    els.body.dataset.state = s;
    els.coreStateLabel.textContent = s === 'AWAITING_INPUT' ? 'AWAITING INPUT' : s;
    els.modeLine.textContent = MODE_LINES[s] || s;
    els.systemsLine.textContent = SYSTEMS_LINES[s] || 'SYSTEMS ONLINE';
    updateAbortAvailability();

    if (s !== 'EXECUTING' && s !== 'AWAITING_INPUT' && els.progressRing) {
      // leave the drawn arc visible only while a task is active
      els.progressRing.setAttribute('stroke-dasharray', '0 100');
    }
    if (ev && ev.to && ev.from) {
      // outbound notification of every UI state change
      adapter.sendOut('combat:state-change', { from: ev.from, to: ev.to });
    }
  }

  function renderStatus(ev) {
    els.statusCaption.textContent = ev.text;
  }

  function renderLog(ev) {
    // event feed (recent-event indicator)
    var li = document.createElement('li');
    li.className = 'f-' + (ev.level || 'info');
    li.innerHTML = '<span class="feed-ts">' + fmtClock(ev.ts) + '</span>';
    li.appendChild(document.createTextNode(ev.text));
    els.feedList.appendChild(li);
    trimFeed();

    // full activity log inside the task panel
    var line = document.createElement('div');
    line.className = 'l-' + (ev.level || 'info');
    line.innerHTML = '<span class="log-ts">' + fmtClock(ev.ts) + '</span>';
    line.appendChild(document.createTextNode(ev.text));
    els.taskLog.appendChild(line);
    while (els.taskLog.children.length > 80) {
      els.taskLog.removeChild(els.taskLog.firstChild);
    }
    els.taskLog.scrollTop = els.taskLog.scrollHeight;
  }

  function renderTask(ev) {
    var t = store.getTask();

    if (!t) {
      els.taskEmpty.hidden = false;
      els.taskContent.hidden = true;
      els.captionTimer.hidden = true;
      return;
    }

    els.taskEmpty.hidden = true;
    els.taskContent.hidden = false;
    els.taskTitle.textContent = t.title;
    els.taskPct.textContent = t.progress + '%';
    els.taskProgressBar.style.width = t.progress + '%';

    if (els.progressRing) {
      var p = t.progress;
      els.progressRing.setAttribute('stroke-dasharray', p + ' ' + (100 - p));
    }

    // steps
    els.taskSteps.innerHTML = '';
    t.steps.forEach(function (step) {
      var li = document.createElement('li');
      li.className = step.status;
      var dot = document.createElement('span');
      dot.className = 'step-dot';
      var label = document.createElement('span');
      label.textContent = step.label;
      var tag = document.createElement('span');
      tag.className = 'step-tag';
      tag.textContent = step.status.toUpperCase();
      li.appendChild(dot); li.appendChild(label); li.appendChild(tag);
      els.taskSteps.appendChild(li);
    });

    // current step detail
    var running = store.currentStep();
    if (running) {
      els.stepDetail.textContent = running.detail || running.label;
    } else if (t.outcome === 'failed') {
      els.stepDetail.textContent = 'Task stopped: ' + (t.errorMessage || 'stage failure.');
    } else if (t.outcome === 'completed') {
      els.stepDetail.textContent = 'All stages complete.';
    } else if (t.outcome === 'cancelled') {
      els.stepDetail.textContent = 'Task cancelled by user.';
    }

    // timer visibility
    var showTimer = !!t.startedAt;
    els.captionTimer.hidden = !showTimer;
  }

  function renderTaskEnd(ev) {
    var t = store.getTask();
    if (!t) { return; }
    if (t.outcome === 'completed') {
      var secs = Math.max(1, Math.round((t.endedAt - t.startedAt) / 1000));
      els.taskSummaryText.textContent = (t.summary || 'Task completed.') +
        ' Finished in ' + secs + 's across ' + t.steps.length + ' stages (demonstration).';
      els.taskSummary.hidden = false;
      els.taskError.hidden = true;
      els.statusCaption.textContent = 'Task completed. ' + (t.summary || '');
      animation.stopElapsed();
    } else if (t.outcome === 'failed') {
      els.taskErrorCode.textContent = 'ERROR ' + (t.errorCode || 'UNKNOWN');
      els.taskErrorMessage.textContent = t.errorMessage || 'The operation failed.';
      els.taskError.hidden = false;
      els.taskSummary.hidden = true;
      els.btnRetry.hidden = !t.recoverable;
      animation.stopElapsed();
    } else if (t.outcome === 'cancelled') {
      els.taskSummary.hidden = true;
      els.taskError.hidden = true;
      animation.stopElapsed();
    }
    renderTask(ev);
  }

  /* ------------------------- confirmation flow ------------------------- */

  var pendingDecision = null;   // { requestId, resolve, mode }

  function showDecision(cfg, mode) {
    els.decisionTitle.textContent = cfg.title || 'Decision required';
    els.decisionMessage.textContent = cfg.message || '';
    if (cfg.consequence) {
      els.decisionConsequence.textContent = cfg.consequence;
      els.decisionConsequence.hidden = false;
    } else {
      els.decisionConsequence.hidden = true;
    }
    els.decisionOverlay.hidden = false;
    els.btnApprove.focus();

    return new Promise(function (resolve) {
      pendingDecision = { requestId: cfg.requestId || null, resolve: resolve, mode: mode };
    });
  }

  function closeDecision() {
    els.decisionOverlay.hidden = true;
    var d = pendingDecision;
    pendingDecision = null;
    return d;
  }

  function submitDecision(decision) {
    var d = pendingDecision;
    if (!d) { return; }
    closeDecision();
    adapter.sendOut('combat:decision-submit', {
      requestId: d.requestId,
      decision: decision
    });
    if (d.mode === 'runtime') {
      // The runtime owns the outcome; keep the user informed meanwhile.
      store.log('Decision ' + decision + ' submitted to runtime.', 'ok');
      store.setStatus(decision === 'approve'
        ? 'Approval submitted. Waiting for the runtime to continue.'
        : 'Rejected. Nothing will run unless the runtime resumes the task.');
    }
    if (d.resolve) { d.resolve(decision); }
  }

  /* --------------------------- demo task runner ------------------------ */

  var currentRun = null;   // cancellation token for the active demo run
  var lastScenarioId = null;

  function delay(ms, token) {
    return new Promise(function (resolve, reject) {
      if (token && token.cancelled) { reject({ aborted: true }); return; }
      var done = false;
      var timer = global.setTimeout(function () {
        done = true;
        if (token && token.pending) {
          var i = token.pending.indexOf(cancel);
          if (i >= 0) { token.pending.splice(i, 1); }
        }
        resolve();
      }, ms);
      // Abort must feel instant: cancelCurrentRun() fires this immediately
      // instead of waiting out the remaining step timer.
      function cancel() {
        if (done) { return; }
        done = true;
        global.clearTimeout(timer);
        reject({ aborted: true });
      }
      if (token && !token.pending) { token.pending = []; }
      if (token) { token.pending.push(cancel); }
    });
  }

  function cancelCurrentRun(reason) {
    if (!currentRun) { return false; }
    currentRun.cancelled = true;
    // fire all pending timers now so the state change is immediate
    var pend = currentRun.pending || [];
    while (pend.length) { pend.shift()(); }
    var d = pendingDecision;
    if (d && d.resolve) {
      pendingDecision = null;
      els.decisionOverlay.hidden = true;
      d.resolve('cancel');
    }
    store.log(reason || 'Cancellation requested.', 'warn');
    return true;
  }

  function commandAllowed() {
    return TASK_ALLOWED_FROM.indexOf(store.get()) >= 0;
  }

  function setBusyButtons(busy) {
    var guard = busy ? 'true' : 'false';
    els.btnSend.setAttribute('aria-disabled', guard);
    els.btnMic.setAttribute('aria-disabled', guard);
    var demoBtns = document.querySelectorAll('.btn-demo[data-scenario]');
    for (var i = 0; i < demoBtns.length; i++) {
      demoBtns[i].setAttribute('aria-disabled', guard);
    }
    els.commandInput.disabled = busy;
  }

  function updateAbortAvailability() {
    var s = store.get();
    var active = (s === 'LISTENING' || s === 'ANALYZING' || s === 'EXECUTING' || s === 'AWAITING_INPUT');
    els.btnAbort.setAttribute('aria-disabled', active ? 'false' : 'true');
    setBusyButtons(active);
  }

  /**
   * Runs a demonstration scenario end-to-end. Every wait is cancellable.
   * Nothing performed here has any effect outside this UI.
   */
  async function runScenario(scenarioId, opts) {
    opts = opts || {};
    var scenario = CombatScenarios.get(scenarioId);
    if (!scenario) { store.log('Unknown scenario: ' + scenarioId, 'error'); return; }

    var commandText = opts.commandText || scenario.command || scenario.title;
    var token = { cancelled: false, pending: [] };
    currentRun = token;
    lastScenarioId = scenarioId;

    try {
      // 0. Normalise to READY so a run can start from COMPLETED or ERROR too
      //    (COMPLETED -> READY and ERROR -> READY are both valid transitions).
      if (store.get() !== 'READY') {
        if (!store.set('READY')) {
          store.log('Cannot start a task from ' + store.get() + ' state.', 'warn');
          currentRun = null;
          return;
        }
      }

      // 1. LISTENING — echo the received command
      if (!store.set('LISTENING')) { throw { aborted: true }; }
      adapter.sendOut('combat:command-submit', { text: commandText, source: opts.source || 'text' });
      store.setStatus('Receiving command: "' + commandText + '"');
      store.log('Command received: ' + commandText);
      await delay(1000, token);

      // 2. ANALYZING
      if (!store.set('ANALYZING')) { throw { aborted: true }; }
      store.setStatus(scenario.intro || 'Interpreting the request.');
      store.log('Analysing request, planning stages.');
      await delay(1500, token);

      // 3. EXECUTING — stage by stage
      store.startTask({
        id: scenario.id + '-' + Date.now(),
        title: opts.titleOverride || scenario.title,
        intro: scenario.intro,
        steps: scenario.steps
      });
      if (!store.set('EXECUTING')) { throw { aborted: true }; }
      animation.startElapsed([function () {
        var t = store.getTask();
        if (!t || !t.startedAt) { return null; }
        return (t.endedAt || Date.now()) - t.startedAt;
      }]);

      for (var i = 0; i < scenario.steps.length; i++) {
        var step = scenario.steps[i];
        if (token.cancelled) { throw { aborted: true }; }

        store.setStep(step.id, 'running', step.detail);
        store.setStatus('Stage ' + (i + 1) + '/' + scenario.steps.length + ': ' + step.label);
        store.log('Stage started: ' + step.label);
        await delay(step.ms || 1800, token);

        if (scenario.failAtStep === i) {
          store.setStep(step.id, 'failed');
          store.log('Stage failed: ' + step.label, 'error');
          store.failTask(scenario.failure.code, scenario.failure.message, scenario.failure.recoverable);
          store.endTask('failed');
          if (!store.set('ERROR')) { throw { aborted: true }; }
          adapter.sendOut('combat:task-fail', {
            taskId: store.getTask() ? store.getTask().id : null,
            code: scenario.failure.code,
            message: scenario.failure.message,
            recoverable: scenario.failure.recoverable,
            demo: true
          });
          store.setStatus('Task failed: ' + scenario.failure.message);
          currentRun = null;
          return; // stays in ERROR until user retries or resets
        }

        store.setStep(step.id, 'completed');
        store.log('Stage complete: ' + step.label, 'ok');

        // consequential decision?
        if (scenario.confirmAfterStep === i && scenario.confirm) {
          if (!store.set('AWAITING_INPUT')) { throw { aborted: true }; }
          store.setStatus('J.A.R.V.I.S. needs your decision before continuing.');
          store.log('Awaiting user decision: ' + scenario.confirm.title, 'warn');
          var decision = await showDecision(scenario.confirm, 'demo');
          if (decision === 'cancel') { throw { aborted: true }; }
          if (decision === 'reject') {
            store.log('Decision rejected by user.', 'warn');
            store.endTask('cancelled');
            store.set('READY');
            store.setStatus('Operation rejected. No changes were made.');
            currentRun = null;
            return;
          }
          store.log('Decision approved by user.', 'ok');
          store.set('EXECUTING');
          store.setStatus('Authorisation received. Continuing task.');
        }
      }

      // 4. COMPLETED
      store.endTask('completed', scenario.summary || 'Task completed.');
      store.set('COMPLETED');
      adapter.sendOut('combat:task-complete', { demo: true, summary: scenario.summary || '' });
      currentRun = null;

    } catch (err) {
      currentRun = null;
      if (err && err.aborted) {
        if (store.hasTask() && !store.getTask().outcome) {
          store.endTask('cancelled');
        }
        if (store.get() !== 'READY') { store.set('READY'); }
        store.setStatus('Task stopped by user. Systems reset.');
        return;
      }
      // unexpected bug — surface honestly, land in ERROR
      store.log('Unexpected UI error: ' + (err && err.message ? err.message : err), 'error');
      if (store.hasTask() && !store.getTask().outcome) { store.endTask('failed'); }
      store.set('ERROR');
    }
  }

  /* --------------------------- runtime events -------------------------- */
  /* Handlers for the real JARVIS runtime (see INTEGRATION.md). In standalone
     demo mode nothing calls these — they exist purely for integration.      */

  function wireRuntimeEvents() {

    adapter.on('combat:mode-enter', function () {
      store.log('Combat mode entered (runtime).', 'ok');
    });

    adapter.on('combat:mode-exit', function () {
      store.log('Runtime requested mode exit.', 'warn');
      toast('Handing control back to the J.A.R.V.I.S. shell…');
      adapter.sendOut('combat:mode-exit-request', {});
    });

    adapter.on('combat:listening-start', function (p) {
      if (store.get() === 'READY') {
        store.set('LISTENING');
        store.setStatus('Receiving input' + (p && p.source === 'voice' ? ' (voice)' : '') + '…');
      }
    });

    adapter.on('combat:listening-stop', function () {
      if (store.get() === 'LISTENING') {
        store.set('READY');
        store.setStatus('Input window closed. Awaiting command.');
      }
    });

    adapter.on('combat:task-start', function (p) {
      if (!p || !p.title || !Array.isArray(p.steps) || !p.steps.length) {
        store.log('combat:task-start rejected: invalid payload.', 'error');
        return;
      }
      if (currentRun) { cancelCurrentRun('New runtime task replaced the demo run.'); }
      store.set('READY'); // normalise; FSM validates the next hop
      store.set('ANALYZING');
      store.setStatus(p.intro || 'Task received from runtime.');
      store.startTask({
        id: p.taskId || ('runtime-' + Date.now()),
        title: p.title,
        intro: p.intro || '',
        steps: p.steps.map(function (s, i) {
          return { id: String(s.id || 'st' + i), label: s.label || s.id || ('Stage ' + (i + 1)), detail: s.detail || '' };
        })
      });
      store.set('EXECUTING');
      animation.startElapsed([function () {
        var t = store.getTask();
        if (!t || !t.startedAt) { return null; }
        return (t.endedAt || Date.now()) - t.startedAt;
      }]);
    });

    adapter.on('combat:task-progress', function (p) {
      if (!p || !p.stepId) { return; }
      if (!store.hasTask()) { return; }
      if (store.get() === 'AWAITING_INPUT' && p.status === 'running') {
        store.set('EXECUTING');
      }
      store.setStep(String(p.stepId), p.status || 'running', p.detail);
      if (p.statusMessage) { store.setStatus(p.statusMessage); }
    });

    adapter.on('combat:task-await-input', function (p) {
      if (!p || !p.title || !p.message) {
        store.log('combat:task-await-input rejected: invalid payload.', 'error');
        return;
      }
      store.set('AWAITING_INPUT');
      store.setStatus('J.A.R.V.I.S. needs your decision before continuing.');
      showDecision({
        requestId: p.requestId || null,
        title: p.title,
        message: p.message,
        consequence: p.consequence || ''
      }, 'runtime');
      // Decision buttons emit combat:decision-submit; the runtime then sends
      // combat:task-resume / progress / complete to continue.
    });

    adapter.on('combat:task-resume', function () {
      if (store.get() === 'AWAITING_INPUT') {
        store.set('EXECUTING');
        store.setStatus('Resuming task.');
      }
    });

    adapter.on('combat:task-complete', function (p) {
      if (!store.hasTask()) { return; }
      store.endTask('completed', (p && p.summary) || 'Task completed.');
      store.set('COMPLETED');
      store.setStatus('Task completed. ' + ((p && p.summary) || ''));
      animation.stopElapsed();
    });

    adapter.on('combat:task-fail', function (p) {
      if (!store.hasTask()) { return; }
      store.failTask(p && p.code, p && p.message, p && p.recoverable);
      store.endTask('failed');
      store.set('ERROR');
      store.setStatus('Task failed: ' + ((p && p.message) || 'the operation failed.'));
      animation.stopElapsed();
    });

    adapter.on('combat:status', function (p) {
      if (p && p.message) { store.setStatus(p.message); }
    });

    adapter.on('combat:reset', function () {
      resetToReady('Runtime requested a reset.');
    });
  }

  /* ------------------------------ actions ------------------------------ */

  function submitCommand(source) {
    if (!commandAllowed()) {
      toast(ACTION_BLOCKED_MSG);
      return;
    }
    var text = els.commandInput.value.trim();
    if (!text) {
      toast('Enter a command first, or use the microphone for real JARVIS voice input.');
      els.commandInput.focus();
      return;
    }
    els.commandInput.value = '';
    var scenarioId = pickScenarioForText(text);
    runScenario(scenarioId, { commandText: text, source: source || 'text', titleOverride: capitalise(text) });
  }

  function pickScenarioForText(text) {
    var t = (text || '').toLowerCase();
    if (/(calibrat|overwrite|replace|delete|remove|install|authoris|authoriz|integrat)/.test(t)) {
      return 'approval';
    }
    return 'custom';
  }

  function capitalise(s) {
    if (!s) { return s; }
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  function requestVoiceToggle() {
    if (els.btnMic.getAttribute('aria-disabled') === 'true') {
      toast(ACTION_BLOCKED_MSG);
      return;
    }
    if (global.parent === global) {
      toast('Combat Mode voice is available when opened inside the JARVIS dashboard.');
      return;
    }
    try {
      global.parent.postMessage({
        source: 'jarvis-combat-ui',
        type: 'jarvis:voice-toggle',
        payload: { mode: 'combat' }
      }, global.location.origin);
      store.log('Requested the shared JARVIS microphone session.', 'ok');
    } catch (err) {
      toast('Could not reach the JARVIS voice controller: ' + (err.message || err));
    }
  }

  function onHostVoiceMessage(event) {
    if (event.origin !== global.location.origin || event.source !== global.parent) return;
    var message = event.data;
    if (!message || message.source !== 'jarvis-runtime' || message.type !== 'jarvis:voice-state') return;
    var payload = message.payload || {};
    if (payload.error) {
      store.setStatus('Voice unavailable: ' + payload.error);
      return;
    }
    if (payload.active) {
      store.setStatus('Microphone listening — say “Hey Jarvis”.');
    } else if (payload.state === 'IDLE') {
      store.setStatus('Microphone standby.');
    }
    if (payload.transcript) {
      els.commandInput.value = String(payload.command || payload.transcript).slice(0, 2000);
      els.commandInput.focus();
      store.log('Voice transcript received. Review the command and press Execute to continue.', 'ok');
      toast('Voice command received. Review before execution.');
    }
  }

  function abortTask() {
    var s = store.get();
    var active = (s === 'LISTENING' || s === 'ANALYZING' || s === 'EXECUTING' || s === 'AWAITING_INPUT');
    if (!active) {
      toast('No active task to stop.');
      return;
    }
    adapter.sendOut('combat:cancel-request', { state: s });
    var stoppedDemo = cancelCurrentRun('User requested stop.');
    if (!stoppedDemo) {
      // Runtime-driven task: close any open decision dialog, stop locally so
      // the UI stays responsive. The runtime receives combat:cancel-request
      // and confirms in its own time (task-fail / task-complete / reset).
      if (pendingDecision) {
        var d = pendingDecision;
        pendingDecision = null;
        els.decisionOverlay.hidden = true;
        if (d.resolve) { d.resolve('cancel'); }
      }
      if (store.hasTask() && !store.getTask().outcome) { store.endTask('cancelled'); }
      animation.stopElapsed();
      store.set('READY');
      store.setStatus('Task stopped by user. Awaiting runtime confirmation.');
    }
  }

  function resetToReady(reason) {
    cancelCurrentRun(reason || 'UI reset requested.');
    if (store.hasTask()) { store.endTask('cancelled'); }
    store.clearTask();
    animation.stopElapsed();
    if (store.get() !== 'READY') { store.set('READY'); }
    els.taskSummary.hidden = true;
    els.taskError.hidden = true;
    els.statusCaption.textContent = 'Systems reset. Awaiting command.';
    store.setStatus('Systems reset. Awaiting command.');
  }

  /* ------------------------------ keyboard ----------------------------- */

  function onKeydown(e) {
    var inInput = (e.target === els.commandInput);

    if (e.key === 'Escape') {
      if (!els.decisionOverlay.hidden) { submitDecision('reject'); return; }
      if (!els.helpOverlay.hidden) { els.helpOverlay.hidden = true; return; }
      if (inInput) { els.commandInput.blur(); return; }
      abortTask();
      return;
    }

    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      if (!els.decisionOverlay.hidden) { e.preventDefault(); submitDecision('approve'); }
      return;
    }

    if (inInput || e.ctrlKey || e.metaKey || e.altKey) { return; }

    switch (e.key) {
      case '?': case 'h': case 'H':
        els.helpOverlay.hidden = !els.helpOverlay.hidden;
        break;
      case 't': case 'T': toggleTaskPanel(); break;
      case 'd': case 'D': toggleDemoBar(); break;
      case 'm': case 'M': requestVoiceToggle(); break;
      case 'l': case 'L':
        e.preventDefault(); // do not leak the keystroke into the focused input
        if (commandAllowed()) { els.commandInput.focus(); }
        else { toast(ACTION_BLOCKED_MSG); }
        break;
      case 'r': case 'R':
        if (commandAllowed()) { resetToReady('Reset requested via keyboard.'); }
        else { toast(ACTION_BLOCKED_MSG); }
        break;
      default: break;
    }
  }

  function toggleTaskPanel() {
    var collapsed = els.taskPanel.getAttribute('data-collapsed') === 'true';
    els.taskPanel.setAttribute('data-collapsed', collapsed ? 'false' : 'true');
    els.btnToggleTask.setAttribute('aria-expanded', collapsed ? 'true' : 'false');
  }

  var demoBarVisible = true;
  function toggleDemoBar() {
    demoBarVisible = !demoBarVisible;
    el('demoBar').style.display = demoBarVisible ? '' : 'none';
  }

  /* ------------------------------ boot --------------------------------- */

  function boot() {
    // 0. validate demo data
    var problems = CombatScenarios.validate();
    if (problems.length) {
      problems.forEach(function (p) { console.warn('[combat-demo] ' + p); });
      store.log(problems.length + ' demo data problem(s) — see console.', 'warn');
    }

    // 1. store subscriptions
    store.on('state', renderState);
    store.on('status', renderStatus);
    store.on('log', renderLog);
    store.on('task', renderTask);
    // task end needs the dedicated summary/error rendering:
    store.on('task', function (ev) {
      if (ev.kind === 'end') { renderTaskEnd(ev); }
    });

    // 2. animation
    animation = CombatAnimation.create({
      canvas: el('particleCanvas'),
      timerEls: [els.captionTimer, el('taskElapsed')]
    });
    animation.start();

    // 3. runtime event handlers (safe in standalone: never called there)
    wireRuntimeEvents();

    // 4. DOM events -------------------------------------------------------
    els.commandBar.addEventListener('submit', function (e) {
      e.preventDefault();
      if (els.btnSend.getAttribute('aria-disabled') === 'true') {
        toast(ACTION_BLOCKED_MSG);
        return;
      }
      submitCommand('text');
    });

    els.btnMic.addEventListener('click', requestVoiceToggle);
    global.addEventListener('message', onHostVoiceMessage);

    els.btnAbort.addEventListener('click', abortTask);

    els.btnReset.addEventListener('click', function () {
      resetToReady('Reset requested from demo bar.');
    });

    var demoBtns = document.querySelectorAll('.btn-demo[data-scenario]');
    Array.prototype.forEach.call(demoBtns, function (btn) {
      btn.addEventListener('click', function () {
        if (btn.getAttribute('aria-disabled') === 'true') { toast(ACTION_BLOCKED_MSG); return; }
        els.commandInput.value = CombatScenarios.get(btn.dataset.scenario).command;
        runScenario(btn.dataset.scenario, { source: 'demo-bar' });
      });
    });

    els.btnToggleTask.addEventListener('click', toggleTaskPanel);

    els.btnToggleLog.addEventListener('click', function () {
      var expanded = els.btnToggleLog.getAttribute('aria-expanded') === 'true';
      els.btnToggleLog.setAttribute('aria-expanded', expanded ? 'false' : 'true');
      els.taskLog.hidden = expanded;
      els.btnToggleLog.innerHTML = (expanded ? 'FULL ACTIVITY &#9662;' : 'FULL ACTIVITY &#9652;');
    });

    els.btnReturnReady.addEventListener('click', function () {
      store.clearTask();
      els.taskSummary.hidden = true;
      store.set('READY');
      store.setStatus('Systems nominal. Awaiting command.');
    });

    els.btnRetry.addEventListener('click', function () {
      if (!lastScenarioId) { resetToReady('Nothing to retry.'); return; }
      store.clearTask();
      els.taskError.hidden = true;
      els.taskSummary.hidden = true;
      store.log('Retrying last task (demonstration restart).', 'warn');
      runScenario(lastScenarioId, { source: 'retry' });
    });

    els.btnErrorReset.addEventListener('click', function () {
      resetToReady('Reset from error state.');
    });

    els.btnApprove.addEventListener('click', function () { submitDecision('approve'); });
    els.btnReject.addEventListener('click', function () { submitDecision('reject'); });

    els.btnHelp.addEventListener('click', function () { els.helpOverlay.hidden = false; });
    els.btnHelpClose.addEventListener('click', function () { els.helpOverlay.hidden = true; });

    document.addEventListener('keydown', onKeydown);

    // click on overlay backdrop closes help (decision requires explicit choice)
    els.helpOverlay.addEventListener('click', function (e) {
      if (e.target === els.helpOverlay) { els.helpOverlay.hidden = true; }
    });

    // 5. collapse task panel on narrow windows
    if (global.innerWidth < 940) { toggleTaskPanel(); }

    // 6. global error surface (honest feedback instead of silent breakage)
    global.addEventListener('error', function (e) {
      store.log('UI error: ' + (e.message || 'unknown'), 'error');
    });
    global.addEventListener('unhandledrejection', function () {
      store.log('Unhandled promise rejection captured.', 'error');
    });

    // 7. announce readiness
    renderState(null);
    store.setStatus('Systems online. Awaiting command.');
    store.log('Combat Mode UI ready — mode: ' + adapter.transport + '.', 'ok');
    adapter.sendOut('combat:ui-ready', {
      transport: adapter.transport,
      version: adapter.VERSION,
      states: store.STATES
    });

    // When opened by the integrated JARVIS mode host, prefill (but never
    // automatically execute) a command provided with the activation phrase.
    try {
      var urlParams = new URLSearchParams(global.location.search);
      var initialCommand = (urlParams.get('q') || '').trim();
      if (initialCommand && els.commandInput) {
        els.commandInput.value = initialCommand;
        store.setStatus('Command received for review. This build only simulates task execution.');
      }
    } catch (_) { /* standalone UI remains usable */ }

    // 8. visual-QA / automated-test hook (documented in README §Testing)
    global.__COMBAT_TEST__ = Object.freeze({
      store: store,
      adapter: adapter,
      runScenario: runScenario,
      cancelCurrentRun: cancelCurrentRun,
      resetToReady: resetToReady,
      submitDecision: submitDecision,
      showDecision: showDecision,
      toggleTaskPanel: toggleTaskPanel,
      animation: function () { return animation; },
      forceState: function (s) {
        // VISUAL DEBUG ONLY — bypasses FSM validation, logs loudly.
        store.log('FORCED state change to ' + s + ' (visual debug hook).', 'warn');
        els.body.dataset.state = s;
        els.coreStateLabel.textContent = s === 'AWAITING_INPUT' ? 'AWAITING INPUT' : s;
        els.modeLine.textContent = MODE_LINES[s] || s;
        els.systemsLine.textContent = SYSTEMS_LINES[s] || 'SYSTEMS ONLINE';
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

})(window);
