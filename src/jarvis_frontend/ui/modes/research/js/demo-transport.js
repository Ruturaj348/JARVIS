/* ==========================================================================
   J.A.R.V.I.S. - Deep Research Mode UI
   demo-transport.js - LOCAL DEMONSTRATION TRANSPORT.

   Simulates a research backend by emitting the same event contract a real
   JARVIS runtime would use (see INTEGRATION.md). It runs a scripted
   pipeline with:
     - state-driven progress (stage/task status events; the UI derives %),
     - a cancellable runner (timers are cleared on cancel),
     - a pause gate when a blocking question requires the user's decision,
     - an injectable failure for one source fetch (with retry),
     - an injectable connection-loss error state.

   No real research, verification, or AI reasoning is performed. This file
   is the ONLY place demo behavior lives; the UI never touches demo data
   directly - everything flows through JarvisBridge events.
   ========================================================================== */
(function () {
  'use strict';

  var SCENARIOS = window.JDR_DEMO.scenarios;

  function clone(obj) { return JSON.parse(JSON.stringify(obj)); }

  function DemoTransport(emit) {
    this.emit = emit;          // emit(type, payload) - wired to JarvisBridge
    this.speed = 1;            // 1 = normal, 4 = fast, 0 = instant (testing)
    this.session = null;       // working session record
    this.aborted = false;
    this.errored = false;
    this.failNextTask = false; // set by the "simulate failed source fetch" control
    this._timer = null;
    this._pendingDelayResolve = null;
    this._answerResolve = null;
    this._retryResolve = null;
    this._running = false;
  }

  /* ---------- Public command surface (called via JarvisBridge.send) ---------- */

  DemoTransport.prototype.handle = function (type, payload) {
    switch (type) {
      case 'ui:research:start':    this.start(payload || {}); break;
      case 'ui:research:cancel':   this.cancel(payload && payload.reason); break;
      case 'ui:question:answer':   this.answer(payload || {}); break;
      case 'ui:option:select':     /* UI-local concern; host would log it */ break;
      case 'ui:option:confirm':    /* UI-local concern; host would log it */ break;
      case 'ui:retry':             this.retryTask(); break;
      case 'ui:session:new':       /* nothing to reset - start() creates fresh state */ break;
      default: break;
    }
  };

  /** Start a scripted research session. payload: { query, scenarioId }. */
  DemoTransport.prototype.start = function (payload) {
    if (this._running) return;
    var scenarioId = SCENARIOS[payload.scenarioId] ? payload.scenarioId : 'generic';
    var scenario = SCENARIOS[scenarioId];
    var query = (payload.query || '').trim() || scenario.query || 'Demonstration research question';

    this.aborted = false;
    this.errored = false;
    this.failNextTask = false;
    this._running = true;
    this.session = {
      id: 'demo-' + (window.JDR ? window.JDR.uid('s') : String(Date.now())),
      scenarioId: scenarioId,
      query: query,
      startedAt: new Date(),
      stages: clone(scenario.stages),
      sources: clone(scenario.sources).sort(function (a, b) { return a.appearAt - b.appearAt; }),
      streamedSources: 0,
      choiceId: null,
      choiceNote: '',
      recommendedId: scenario.initialRecommendedId || null,
      confirmedOptionId: null
    };

    this.emit('session:created', {
      sessionId: this.session.id,
      query: query,
      scenarioId: scenarioId,
      demo: true,
      startedAt: this.session.startedAt
    });

    this._run(scenario);
  };

  DemoTransport.prototype.cancel = function (reason) {
    if (!this._running) return;
    this.aborted = true;
    this.cancelReason = reason || 'Cancelled by user.';
    this._releaseGates();
  };

  DemoTransport.prototype.answer = function (payload) {
    if (!this._answerResolve) return;
    var session = this.session;
    var scenario = SCENARIOS[session.scenarioId];
    var choiceId = payload.choiceId || null;
    var text = (payload.text || '').trim();

    if (choiceId && scenario.question && scenario.question.recommendMap) {
      var mapped = scenario.question.recommendMap[choiceId];
      if (mapped) {
        session.recommendedId = mapped;
        this.emit('recommendation:update', {
          sessionId: session.id,
          recommendedId: mapped,
          reason: scenario.question.recommendReason[choiceId] || ''
        });
      }
      session.choiceId = choiceId;
      session.choiceNote = (scenario.question.recommendReason && scenario.question.recommendReason[choiceId]) || '';
    } else if (text) {
      session.choiceId = 'custom';
      session.choiceNote = 'You provided a custom answer: "' + (text.length > 140 ? text.slice(0, 140) + '...' : text) + '"';
    }
    var resolve = this._answerResolve;
    this._answerResolve = null;
    resolve();
  };

  DemoTransport.prototype.retryTask = function () {
    if (!this._retryResolve) return;
    var resolve = this._retryResolve;
    this._retryResolve = null;
    resolve();
  };

  /** Demo control: fail the next source-fetch task with a recoverable error. */
  DemoTransport.prototype.failSource = function () {
    if (this._running && this.session) {
      this.failNextTask = true;
      return true;
    }
    return false;
  };

  /** Demo control: simulate losing the connection to the research service. */
  DemoTransport.prototype.connFail = function () {
    if (!this._running || this.errored) return false;
    this.errored = true;
    this.aborted = true;
    this._releaseGates();
    var self = this;
    // Let the runner unwind first, then report the error state.
    window.setTimeout(function () {
      self.emit('session:error', {
        sessionId: self.session ? self.session.id : null,
        error: {
          message: 'Connection to the research service was lost (simulated).',
          recoverable: true
        }
      });
    }, 40);
    return true;
  };

  DemoTransport.prototype.isRunning = function () { return this._running; };

  /* ---------- Internals ---------- */

  DemoTransport.prototype._releaseGates = function () {
    if (this._answerResolve) { var a = this._answerResolve; this._answerResolve = null; a(); }
    if (this._retryResolve) { var r = this._retryResolve; this._retryResolve = null; r(); }
    if (this._pendingDelayResolve) {
      // Resolve (do not just clear) so the async runner can unwind and
      // observe the abort flag instead of stalling forever.
      var d = this._pendingDelayResolve;
      this._pendingDelayResolve = null;
      if (this._timer) { window.clearTimeout(this._timer); this._timer = null; }
      d();
    }
  };

  DemoTransport.prototype._delay = function (ms) {
    var self = this;
    var scaled = this.speed === 0 ? 24 : Math.max(16, Math.round(ms / this.speed));
    return new Promise(function (resolve) {
      self._pendingDelayResolve = function () { self._pendingDelayResolve = null; resolve(); };
      self._timer = window.setTimeout(function () {
        var r = self._pendingDelayResolve;
        self._pendingDelayResolve = null;
        if (r) r();
      }, scaled);
    });
  };

  DemoTransport.prototype._stopIfAborted = function () {
    if (!this.aborted) return false;
    this._running = false;
    if (!this.errored) {
      this.emit('session:cancelled', {
        sessionId: this.session ? this.session.id : null,
        reason: this.cancelReason || 'Cancelled by user.'
      });
    }
    return true;
  };

  DemoTransport.prototype._emitStages = function () {
    this.emit('stages:sync', {
      sessionId: this.session.id,
      stages: clone(this.session.stages)
    });
  };

  DemoTransport.prototype._run = function (scenario) {
    var self = this;
    var session = this.session;

    function tick() { self._emitStages(); }

    function findStage(id) {
      for (var i = 0; i < session.stages.length; i++) if (session.stages[i].id === id) return session.stages[i];
      return null;
    }

    async function runPipeline() {
      // Stage 1..6
      for (var si = 0; si < session.stages.length; si++) {
        if (self.aborted) return self._stopIfAborted();
        var stage = session.stages[si];

        self.emit('live:status', { sessionId: session.id, text: stage.statusLine || '' });
        stage.status = 'active';
        tick();

        for (var ti = 0; ti < stage.tasks.length; ti++) {
          var task = stage.tasks[ti];
          task.status = 'active';
          tick();
          await self._delay(560);

          if (self.aborted) return self._stopIfAborted();

          // Injectable failure: one source-fetch task in stage 3 fails.
          if (self.failNextTask && stage.id === 'st3' && task.id === 't31') {
            self.failNextTask = false;
            task.status = 'failed';
            tick();
            self.emit('task:failed', {
              sessionId: session.id, stageId: stage.id, taskId: task.id,
              message: 'Simulated fetch error for one source (demo).'
            });
            await new Promise(function (resolve) { self._retryResolve = resolve; });
            if (self.aborted) return self._stopIfAborted();
            task.status = 'active';
            tick();
            await self._delay(340);
            if (self.aborted) return self._stopIfAborted();
          }

          task.status = 'done';
          tick();

          // Evidence collection: stream sources while stage 3 completes.
          if (stage.id === 'st3' && task.id === 't32') {
            await self._streamSources();
            if (self.aborted) return self._stopIfAborted();
          }
          // Verification updates while stage 4 runs.
          if (stage.id === 'st4' && task.id === 't41') {
            await self._applyVerification();
            if (self.aborted) return self._stopIfAborted();
          }
        }

        // Guarantee evidence even for single-task stage layouts.
        if (stage.id === 'st3' && session.streamedSources === 0) {
          await self._streamSources();
          if (self.aborted) return self._stopIfAborted();
        }

        // Findings stream per stage
        await self._streamFindingsFor(stage.id, scenario);
        if (self.aborted) return self._stopIfAborted();

        // Blocking question after evidence collection completes
        if (stage.id === 'st3' && scenario.hasQuestion && scenario.question) {
          self.emit('question:raised', { sessionId: session.id, question: clone(scenario.question) });
          await new Promise(function (resolve) { self._answerResolve = resolve; });
          if (self.aborted) return self._stopIfAborted();
          self.emit('question:resolved', { sessionId: session.id });
        }

        // Options + summary materialize during stage 5
        if (stage.id === 'st5') {
          if (scenario.options && scenario.options.length) {
            self.emit('options:ready', {
              sessionId: session.id,
              options: clone(scenario.options),
              recommendedId: session.recommendedId,
              intro: scenario.optionsIntro
            });
            await self._delay(420);
            if (self.aborted) return self._stopIfAborted();
          }
          var s = scenario.summary;
          self.emit('summary:ready', {
            sessionId: session.id,
            text: s.base,
            choiceNote: session.choiceNote || '',
            advice: s.advice
          });
        }

        stage.status = 'done';
        tick();
        await self._delay(200);
        if (self.aborted) return self._stopIfAborted();
      }

      // Final report
      var report = window.JDR_DEMO.buildReport({
        query: session.query,
        scenarioId: session.scenarioId,
        startedAt: session.startedAt,
        completedAt: new Date(),
        durationLabel: null,
        choiceId: session.choiceId,
        choiceNote: session.choiceNote,
        sources: session.sources,
        findings: scenario.findings,
        options: scenario.options,
        summary: scenario.summary,
        confirmedOptionId: session.confirmedOptionId,
        recommendedId: session.recommendedId,
        demoNote: 'Demonstration content generated locally by the prototype. No real research, verification, or AI reasoning was performed.'
      });
      report.durationLabel = window.JDR.formatElapsed(Date.now() - session.startedAt.getTime());
      self.emit('report:ready', { sessionId: session.id, report: report });
      self.emit('live:status', { sessionId: session.id, text: 'Research complete - report ready.' });
      self._running = false;
    }

    runPipeline().catch(function (err) {
      self._running = false;
      self.errored = true;
      self.emit('session:error', {
        sessionId: session ? session.id : null,
        error: { message: 'Demo pipeline error: ' + (err && err.message ? err.message : String(err)), recoverable: false }
      });
      if (window.console && console.error) console.error('[JDR demo-transport]', err);
    });
  };

  DemoTransport.prototype._streamSources = async function () {
    var self = this;
    var session = this.session;
    // A couple of skeleton beats before entries appear (loading state).
    await self._delay(500);
    if (self.aborted) return;
    for (var i = 0; i < session.sources.length; i++) {
      session.streamedSources += 1;
      self.emit('sources:upsert', { sessionId: session.id, source: clone(session.sources[i]) });
      await self._delay(240);
      if (self.aborted) return;
    }
  };

  DemoTransport.prototype._applyVerification = async function () {
    var self = this;
    var session = this.session;
    await self._delay(300);
    for (var i = 0; i < session.sources.length; i++) {
      var src = session.sources[i];
      if (src.verifyTo && src.verifyTo !== src.verification) {
        src.verification = src.verifyTo;
        self.emit('sources:upsert', { sessionId: session.id, source: clone(src) });
        await self._delay(220);
        if (self.aborted) return;
      }
    }
  };

  DemoTransport.prototype._streamFindingsFor = async function (stageId, scenario) {
    var self = this;
    var map = { st3: 'key', st4: 'supporting', st5: 'conclusions' };
    var extra = {
      st4: [{ cat: 'conflicting', after: 1 }],
      st5: [{ cat: 'open', after: 0 }]
    };
    var cat = map[stageId];
    if (!cat) {
      if (stageId === 'st6') {
        // uncertainties stream right before the report
        var unc = scenario.findings.uncertainties || [];
        for (var u = 0; u < unc.length; u++) {
          self.emit('findings:upsert', { sessionId: self.session.id, category: 'uncertainties', item: clone(unc[u]) });
          await self._delay(180);
          if (self.aborted) return;
        }
      }
      return;
    }
    var items = scenario.findings[cat] || [];
    for (var i = 0; i < items.length; i++) {
      self.emit('findings:upsert', { sessionId: self.session.id, category: cat, item: clone(items[i]) });
      await self._delay(200);
      if (self.aborted) return;
    }
    if (extra[stageId]) {
      for (var e = 0; e < extra[stageId].length; e++) {
        var spec = extra[stageId][e];
        var list = scenario.findings[spec.cat] || [];
        for (var j = 0; j < list.length; j++) {
          self.emit('findings:upsert', { sessionId: self.session.id, category: spec.cat, item: clone(list[j]) });
          await self._delay(200);
          if (self.aborted) return;
        }
      }
    }
  };

  window.JDR_DemoTransport = DemoTransport;
})();
