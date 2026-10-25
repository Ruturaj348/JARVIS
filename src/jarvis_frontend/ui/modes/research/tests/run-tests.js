/* ==========================================================================
   J.A.R.V.I.S. - Deep Research Mode UI
   tests/run-tests.js - automated smoke tests for the logic modules.

   Run by opening tests/test-suite.html in a browser (see README.md).
   Results are also exposed on window.__JDR_TEST_RESULTS so the run can be
   verified programmatically (e.g. from a headless browser or a host app).
   ========================================================================== */
(function () {
  'use strict';

  var results = [];
  var J = window.JDR;
  var DEMO = window.JDR_DEMO;

  function assert(cond, message) {
    if (!cond) throw new Error(message || 'assertion failed');
  }

  function assertEqual(actual, expected, message) {
    if (actual !== expected) {
      throw new Error((message || 'values differ') + ' - expected ' + JSON.stringify(expected) + ', got ' + JSON.stringify(actual));
    }
  }

  function waitUntil(fn, timeout, label) {
    return new Promise(function (resolve, reject) {
      var t0 = Date.now();
      (function check() {
        var v;
        try { v = fn(); } catch (err) { reject(err); return; }
        if (v) { resolve(v); return; }
        if (Date.now() - t0 > (timeout || 9000)) { reject(new Error('timeout waiting for ' + (label || 'condition'))); return; }
        window.setTimeout(check, 12);
      })();
    });
  }

  /** waitUntil that enriches timeouts with a diagnostic snapshot. */
  function waitUntilDiag(fn, timeout, label, diag) {
    return waitUntil(fn, timeout, label).catch(function (err) {
      if (err && err.message && err.message.indexOf('timeout') === 0 && diag) {
        try { err.message += ' [diag: ' + diag() + ']'; } catch (e) { /* keep original */ }
      }
      throw err;
    });
  }

  function makeRecorder() {
    var events = [];
    var transport = new window.JDR_DemoTransport(function (type, payload) {
      events.push({ type: type, payload: payload });
    });
    transport.speed = 0; // instant - testing pace
    return {
      transport: transport,
      events: events,
      types: function () { return events.map(function (e) { return e.type; }); },
      last: function (type) {
        for (var i = events.length - 1; i >= 0; i--) if (events[i].type === type) return events[i].payload;
        return null;
      },
      all: function (type) { return events.filter(function (e) { return e.type === type; }); },
      finished: function () {
        // Terminal events may be followed by trailing events (e.g. a final
        // live:status after report:ready), so check presence, not lastness.
        return events.some(function (e) {
          return e.type === 'report:ready' || e.type === 'session:cancelled' || e.type === 'session:error';
        });
      }
    };
  }

  /* ---------------- test definitions ---------------- */

  var tests = [

    function esc_escapesHtml() {
      var out = J.esc('<img src=x onerror=alert(1)>&"\'');
      assert(out.indexOf('<') === -1 && out.indexOf('>') === -1, 'raw angle brackets survived');
      assertEqual(out, '&lt;img src=x onerror=alert(1)&gt;&amp;&quot;&#39;', 'escape output mismatch');
      assertEqual(J.esc(null), '', 'null should become empty string');
    },

    function computeProgress_derivesFromStages() {
      assertEqual(J.computeProgress([]), 0, 'empty stages');
      assertEqual(J.computeProgress([{ id: 'a', weight: 100, status: 'done', tasks: [] }]), 100, 'all done');
      var mixed = [
        { id: 'a', weight: 50, status: 'done', tasks: [] },
        { id: 'b', weight: 50, status: 'active', tasks: [{ id: 'b1', status: 'done' }, { id: 'b2', status: 'pending' }] }
      ];
      assertEqual(J.computeProgress(mixed), 75, 'half of second stage');
      assertEqual(J.computeProgress([{ id: 'a', weight: 40, status: 'pending', tasks: [] }]), 0, 'pending only');
    },

    function validateStages_everyScenarioSumsTo100() {
      Object.keys(DEMO.scenarios).forEach(function (id) {
        var check = J.validateStages(DEMO.scenarios[id].stages);
        assert(check.ok, 'scenario ' + id + ': ' + check.reason);
        assertEqual(DEMO.scenarios[id].stages.length, 6, 'scenario ' + id + ' should have 6 stages');
      });
    },

    function demoData_findingsReferenceKnownSources() {
      Object.keys(DEMO.scenarios).forEach(function (id) {
        var sc = DEMO.scenarios[id];
        var ids = {};
        sc.sources.forEach(function (s) { ids[s.id] = true; });
        Object.keys(sc.findings).forEach(function (cat) {
          sc.findings[cat].forEach(function (item) {
            (item.refs || []).forEach(function (ref) {
              assert(ids[ref], 'scenario ' + id + ' finding ref "' + ref + '" has no matching source');
            });
          });
        });
        (sc.sources || []).forEach(function (s) {
          assert(s.title && s.domain && s.summary, 'scenario ' + id + ' source ' + s.id + ' missing fields');
          assert(s.relevance >= 0 && s.relevance <= 100, 'scenario ' + id + ' source ' + s.id + ' relevance out of range');
        });
      });
    },

    function demoData_llmOptionsAreWellFormed() {
      var sc = DEMO.scenarios.llm;
      assert(sc.options && sc.options.length === 3, 'llm scenario should present 3 options');
      var ids = {};
      sc.options.forEach(function (o) {
        ids[o.id] = true;
        assert(o.pros.length >= 1 && o.cons.length >= 1, 'option ' + o.id + ' needs pros and cons');
        assert(Object.keys(o.scores).length >= 3, 'option ' + o.id + ' needs score criteria');
        assert(['Strong', 'Moderate', 'Limited'].indexOf(o.evidence) !== -1, 'option ' + o.id + ' evidence label invalid');
      });
      Object.keys(sc.question.recommendMap).forEach(function (choice) {
        assert(ids[sc.question.recommendMap[choice]], 'recommendMap choice ' + choice + ' points to unknown option');
      });
      assert(DEMO.scenarios.memory.options === null, 'memory scenario must NOT force a comparison table');
      assert(DEMO.scenarios.generic.options === null, 'generic scenario must NOT force a comparison table');
    },

    function demoData_channelsComplete() {
      assertEqual(DEMO.CHANNELS.length, 6, 'six source channels expected');
      var ids = {};
      DEMO.CHANNELS.forEach(function (c) { ids[c.id] = true; });
      DEMO.scenarios.llm.sources.forEach(function (s) {
        assert(ids[s.type], 'source ' + s.id + ' has unknown channel type ' + s.type);
      });
    },

    function buildReport_producesConsistentDocument() {
      var sc = DEMO.scenarios.llm;
      var report = DEMO.buildReport({
        query: sc.query,
        completedAt: new Date(),
        durationLabel: '00:12',
        choiceId: 'balanced',
        choiceNote: sc.question.recommendReason.balanced,
        sources: sc.sources,
        findings: sc.findings,
        options: sc.options,
        summary: sc.summary,
        confirmedOptionId: null,
        recommendedId: 'A',
        demoNote: 'Demonstration content.'
      });
      assert(report.sections.length >= 6, 'report should contain at least 6 sections');
      assert(report.references.length >= 4, 'report should contain references');
      var maxRef = 0;
      report.sections.forEach(function (s) {
        if (s.type === 'list') s.items.forEach(function (it) {
          (it.refs || []).forEach(function (n) { if (n > maxRef) maxRef = n; });
        });
      });
      assert(maxRef <= report.references.length, 'a reference number exceeds the reference list');
      var hasOptionSection = report.sections.some(function (s) { return s.type === 'option'; });
      assert(hasOptionSection, 'report should include the recommended option section');
      var md = DEMO.reportToMarkdown(report);
      assert(md.indexOf('## Evidence references') !== -1, 'markdown export missing references');
      assert(md.indexOf('Demonstration content.') !== -1, 'markdown export missing demo note');
    },

    async function transport_llmPipelineCompletesWithQuestionGate() {
      var r = makeRecorder();
      var diag = function () {
        return 'running=' + r.transport.isRunning() + ' aborted=' + r.transport.aborted +
          ' lastEvents=' + r.types().slice(-8).join('|');
      };
      r.transport.start({ query: DEMO.scenarios.llm.query, scenarioId: 'llm' });
      await waitUntilDiag(function () { return r.last('question:raised'); }, 9000, 'question:raised', diag);
      r.transport.answer({ choiceId: 'speed' });
      await waitUntilDiag(function () { return r.finished(); }, 9000, 'pipeline completion', diag);
      var types = r.types();
      assertEqual(types[0], 'session:created', 'first event must be session:created');
      assert(r.last('report:ready'), 'report:ready must arrive');
      assert(['report:ready', 'live:status'].indexOf(types[types.length - 1]) !== -1,
        'session must end with the report (plus optional trailing status)');
      assertEqual(r.all('question:raised').length, 1, 'question raised exactly once');
      var rec = r.last('recommendation:update');
      assert(rec && rec.recommendedId === 'B', 'speed-first answer must recommend option B');
      var distinctSources = {};
      r.all('sources:upsert').forEach(function (e) { distinctSources[e.payload.source.id] = true; });
      assertEqual(Object.keys(distinctSources).length, 8, 'llm scenario must contain 8 distinct sources');
      var upgrades = r.all('sources:upsert').filter(function (e) {
        return (e.payload.source.id === 's3' || e.payload.source.id === 's7') &&
          e.payload.source.verification === 'cross-checked';
      });
      assertEqual(upgrades.length, 2, 'verification upgrades must re-emit s3 and s7');
      ['key', 'supporting', 'conflicting', 'uncertainties', 'conclusions', 'open'].forEach(function (cat) {
        assert(r.all('findings:upsert').some(function (e) { return e.payload.category === cat; }),
          'findings category "' + cat + '" must stream');
      });
      var stages = r.last('stages:sync').stages;
      assertEqual(J.computeProgress(stages), 100, 'derived progress must be 100 on completion');
      var report = r.last('report:ready').report;
      assert(report && report.sections.length, 'report payload must include sections');
      assert(report.demoNote && report.demoNote.length > 10, 'report must carry the demonstration note');
    },

    async function transport_cancelStopsWithoutReport() {
      var r = makeRecorder();
      r.transport.start({ query: 'x', scenarioId: 'memory' });
      await waitUntil(function () { return r.all('stages:sync').length > 2; }, 9000, 'a few stage ticks');
      r.transport.cancel('Cancelled by user.');
      await waitUntil(function () { return r.finished(); }, 9000, 'cancellation event');
      assertEqual(r.last('session:cancelled').reason, 'Cancelled by user.', 'cancel reason');
      assert(!r.last('report:ready'), 'no report may arrive after cancellation');
    },

    async function transport_connectionLossProducesErrorState() {
      var r = makeRecorder();
      r.transport.start({ query: 'x', scenarioId: 'generic' });
      await waitUntil(function () { return r.all('stages:sync').length > 1; }, 9000, 'pipeline start');
      r.transport.connFail();
      await waitUntil(function () { return r.last('session:error'); }, 9000, 'session:error');
      assert(!r.last('session:cancelled'), 'error state must not be reported as cancelled');
      assert(r.last('session:error').error.recoverable === true, 'simulated connection loss is recoverable');
    },

    async function transport_failedSourceCanBeRetried() {
      var r = makeRecorder();
      var diag = function () {
        return 'running=' + r.transport.isRunning() + ' aborted=' + r.transport.aborted +
          ' lastEvents=' + r.types().slice(-8).join('|');
      };
      r.transport.start({ query: 'x', scenarioId: 'generic' });
      r.transport.failSource();
      await waitUntilDiag(function () { return r.last('task:failed'); }, 9000, 'task:failed', diag);
      r.transport.retryTask();
      await waitUntilDiag(function () { return r.finished(); }, 9000, 'completion after retry', diag);
      assert(r.last('report:ready'), 'retry must let the pipeline finish');
    },

    function bridge_routesCommandsAndEvents() {
      var b = window.JarvisBridge; // the singleton
      var logLen = b.getLog().length;
      var received = [];
      b.setTransport({ handle: function (type, payload) { received.push({ type: type, payload: payload }); } });
      var ok = b.send('ui:option:select', { optionId: 'A' });
      assert(ok === true, 'send with transport should return true');
      assertEqual(received.length, 1, 'transport should receive exactly one command');
      assertEqual(received[0].type, 'ui:option:select', 'command type routing');

      var seen = [];
      var handler = function (p) { seen.push(p); };
      b.on('options:ready', handler);
      b.emit('options:ready', { options: [1, 2, 3] });
      b.off('options:ready', handler);
      b.emit('options:ready', { options: [] });
      assertEqual(seen.length, 1, 'subscriber must receive emitted events until unsubscribed');
      assert(b.getLog().length > logLen, 'event log must grow');
      // restore the demo transport for any later use
      b.setTransport(new window.JDR_DemoTransport(function () {}));
    },

    function store_subscriptionNotifiesOnMutation() {
      var store = J.createStore({ n: 1 });
      var calls = [];
      store.subscribe(function (s) { calls.push(s.n); });
      store.set(function (st) { var c = Object.assign({}, st); c.n = 5; return c; });
      store.set(function () { return undefined; }); // no change
      assertEqual(calls.length, 1, 'subscriber fires only on real mutation');
      assertEqual(store.get().n, 5, 'state updated');
    }
  ];

  /* ---------------- runner ---------------- */

  function render() {
    var list = document.getElementById('results');
    list.innerHTML = '';
    var passed = 0, failed = 0;
    results.forEach(function (r) {
      var li = document.createElement('li');
      li.className = r.ok ? 'pass' : 'fail';
      li.textContent = (r.ok ? 'PASS  ' : 'FAIL  ') + r.name + (r.ok ? '' : '  ->  ' + r.error);
      list.appendChild(li);
      if (r.ok) passed++; else failed++;
    });
    var summary = document.getElementById('summary');
    summary.innerHTML = passed + ' passed, ' + failed + ' failed, ' + results.length + ' total';
    summary.className = failed ? 'fail' : 'pass';
    window.__JDR_TEST_RESULTS = { total: results.length, passed: passed, failed: failed, failures: results.filter(function (r) { return !r.ok; }) };
  }

  async function runAll() {
    results = [];
    for (var i = 0; i < tests.length; i++) {
      var name = tests[i].name || ('test #' + (i + 1));
      try {
        await tests[i]();
        results.push({ name: name, ok: true });
      } catch (err) {
        results.push({ name: name, ok: false, error: err && err.message ? err.message : String(err) });
        if (window.console && console.error) console.error('[test]', name, err);
      }
    }
    render();
  }

  document.getElementById('rerun').addEventListener('click', runAll);
  runAll();
})();
