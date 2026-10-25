/* ============================================================================
   J.A.R.V.I.S. COMBAT MODE — tests/tests.js
   Browser test harness assertions. Open tests/index.html to run.
   Covers: state machine, task model, scenario integrity, adapter contract.
   No dependencies. Writes results into #results and window.TEST_SUMMARY.
   ========================================================================== */
(function (global) {
  'use strict';

  var results = [];
  var currentGroup = '';

  function group(name) { currentGroup = name; }

  function assert(name, cond, detail) {
    results.push({
      group: currentGroup,
      name: name,
      pass: !!cond,
      detail: detail || ''
    });
  }

  function assertEqual(name, actual, expected) {
    var ok = actual === expected;
    assert(name, ok, ok ? '' : 'expected ' + JSON.stringify(expected) + ', got ' + JSON.stringify(actual));
  }

  function assertDeepEqual(name, actual, expected) {
    var a = JSON.stringify(actual);
    var b = JSON.stringify(expected);
    assert(name, a === b, a === b ? '' : 'expected ' + b + ', got ' + a);
  }

  /* ================= 1. STATE MACHINE ================= */
  group('State machine');

  var CS = global.CombatState;
  assert('CombatState is exposed', !!CS);
  assertEqual('Seven operating states', CS.STATES.length, 7);
  ['READY', 'LISTENING', 'ANALYZING', 'EXECUTING', 'AWAITING_INPUT', 'COMPLETED', 'ERROR']
    .forEach(function (s) {
      assert('State defined: ' + s, CS.STATES.indexOf(s) >= 0);
    });

  var store = CS.createStore('READY');

  assertEqual('Initial state is READY', store.get(), 'READY');
  assert('READY -> LISTENING allowed', store.can('LISTENING'));
  assert('READY -> COMPLETED rejected by table', !store.can('COMPLETED'));
  assertEqual('Illegal set() returns false', store.set('COMPLETED'), false);
  assertEqual('State unchanged after rejection', store.get(), 'READY');

  assertEqual('set(LISTENING) returns true', store.set('LISTENING'), true);
  assertEqual('set(ANALYZING) returns true', store.set('ANALYZING'), true);
  assertEqual('set(EXECUTING) returns true', store.set('EXECUTING'), true);

  var caught = null;
  var sawTransition = null;
  store.on('state', function (ev) { sawTransition = ev; });
  assertEqual('EXECUTING -> AWAITING_INPUT allowed', store.set('AWAITING_INPUT'), true);
  assert('state event carries from/to', !!sawTransition && sawTransition.from === 'EXECUTING' && sawTransition.to === 'AWAITING_INPUT');

  assertEqual('AWAITING_INPUT -> EXECUTING allowed (resume)', store.can('EXECUTING'), true);
  assertEqual('AWAITING_INPUT -> EXECUTING set', store.set('EXECUTING'), true);
  assertEqual('EXECUTING -> COMPLETED allowed', store.set('COMPLETED'), true);
  assertEqual('COMPLETED -> EXECUTING illegal', store.can('EXECUTING'), false);
  assertEqual('COMPLETED -> READY allowed', store.set('READY'), true);
  assertEqual('READY -> ERROR allowed (runtime fault)', store.set('ERROR'), true);
  assertEqual('ERROR -> READY allowed (recovery)', store.set('READY'), true);

  // cancel path from every active state
  ['LISTENING', 'ANALYZING', 'EXECUTING', 'AWAITING_INPUT'].forEach(function (s) {
    var st = CS.createStore('READY');
    st.set(s === 'LISTENING' ? 'LISTENING' : 'ANALYZING');
    if (s === 'EXECUTING' || s === 'AWAITING_INPUT') { st.set('EXECUTING'); }
    if (s === 'AWAITING_INPUT') { st.set('AWAITING_INPUT'); }
    assert('Cancel path valid from ' + s, st.can('READY'));
  });

  /* ================= 2. TASK MODEL ================= */
  group('Task model');

  var store2 = CS.createStore('READY');
  assertEqual('getTask() null before task', store2.getTask(), null);
  assertEqual('startTask rejects empty def', store2.startTask({}), false);

  var stepsSeen = [];
  store2.on('task', function (ev) { stepsSeen.push(ev.kind); });

  assertEqual('startTask accepts valid def',
    store2.startTask({
      id: 't1', title: 'Test Task',
      steps: [{ id: 'a', label: 'A' }, { id: 'b', label: 'B' }, { id: 'c', label: 'C' }]
    }), true);

  assert('task start event emitted', stepsSeen.indexOf('start') >= 0);
  assertEqual('setStep unknown id rejected', store2.setStep('zz', 'running'), false);
  assertEqual('setStep invalid status rejected', store2.setStep('a', 'bananas'), false);

  store2.setStep('a', 'running');
  assert('currentStep() tracks running step', store2.currentStep() && store2.currentStep().id === 'a');
  assertEqual('progress 0% with nothing done', store2.progress(), 0);
  store2.setStep('a', 'completed');
  assertEqual('progress 33% after 1/3', store2.progress(), 33);
  store2.setStep('b', 'completed');
  store2.setStep('c', 'running');
  assertEqual('progress rounds 2/3 to 67%', store2.progress(), 67);

  store2.endTask('completed', 'All good.');
  assertEqual('outcome recorded', store2.getTask().outcome, 'completed');
  assertEqual('running step frozen to completed on success', store2.getTask().steps[2].status, 'completed');
  assertEqual('progress 100% at end', store2.progress(), 100);
  assert('task end event emitted', stepsSeen.indexOf('end') >= 0);

  // failure freeze
  var store3 = CS.createStore('READY');
  store3.startTask({ id: 't2', title: 'T2', steps: [{ id: 'a', label: 'A' }, { id: 'b', label: 'B' }] });
  store3.setStep('a', 'completed');
  store3.setStep('b', 'running');
  store3.failTask('E_TEST', 'It broke.', true);
  store3.endTask('failed');
  var t3 = store3.getTask();
  assertEqual('failure captured', t3.errorCode, 'E_TEST');
  assertEqual('running step frozen to failed on failure', t3.steps[1].status, 'failed');
  assertEqual('recoverable flag kept', t3.recoverable, true);

  store3.clearTask();
  assertEqual('clearTask empties model', store3.getTask(), null);

  /* ================= 3. SCENARIO DATA ================= */
  group('Demo scenarios');

  var SC = global.CombatScenarios;
  assert('CombatScenarios exposed', !!SC);
  var problems = SC.validate();
  assertEqual('Scenario validation clean', problems.length, 0);
  if (problems.length) { assert('validation detail', false, problems.join('; ')); }

  assert('standard scenario exists', !!SC.get('standard'));
  assert('approval scenario raises a decision', SC.get('approval').confirmAfterStep !== null);
  assert('failure scenario has recoverable failure', SC.get('failure').failure.recoverable === true);

  var ids = {};
  SC.order.forEach(function (k) { ids[SC.get(k).id] = true; });
  assert('all scenario ids unique', Object.keys(ids).length === SC.order.length);

  /* ================= 4. ADAPTER CONTRACT ================= */
  group('Adapter contract');

  var AD = global.JARVISCombatAdapter;
  assert('Adapter exposed', !!AD);
  assert('Adapter aliased as JARVIS_COMBAT', global.JARVIS_COMBAT === AD);
  assertEqual('Transport is standalone in harness', AD.transport, 'standalone');

  var inTypes = ['combat:task-start', 'combat:task-progress', 'combat:task-await-input',
    'combat:task-complete', 'combat:task-fail', 'combat:reset', 'combat:status',
    'combat:listening-start', 'combat:listening-stop', 'combat:task-resume',
    'combat:mode-enter', 'combat:mode-exit'];
  inTypes.forEach(function (t) {
    assert('INBOUND declares ' + t, AD.INBOUND.indexOf(t) >= 0);
  });

  var outTypes = ['combat:ui-ready', 'combat:state-change', 'combat:command-submit',
    'combat:cancel-request', 'combat:decision-submit', 'combat:mode-exit-request'];
  outTypes.forEach(function (t) {
    assert('OUTBOUND declares ' + t, AD.OUTBOUND.indexOf(t) >= 0);
  });

  var got = null;
  var off1 = AD.on('combat:task-start', function (p) { got = p; });
  assertEqual('receive() unknown type returns false', AD.receive('combat:never', {}), false);
  assertEqual('receive() known type returns true', AD.receive('combat:task-start', { title: 'X' }), true);
  assert('handler received payload', !!got && got.title === 'X');
  off1();
  got = null;
  AD.receive('combat:task-start', { title: 'Y' });
  assert('off() detaches handler', got === null);

  var sent = AD.sendOut('combat:decision-submit', { requestId: 'r1', decision: 'approve' });
  assertEqual('envelope source', sent.source, 'jarvis-combat-ui');
  assert('envelope has ISO timestamp', !isNaN(Date.parse(sent.ts)));
  assert('outbound recorded in standalone log', AD.getOutLog().some(function (m) {
    return m.type === 'combat:decision-submit' && m.payload.decision === 'approve';
  }));

  // DOM event bridge
  var bridgeGot = null;
  AD.on('combat:status', function (p) { bridgeGot = p; });
  global.dispatchEvent(new CustomEvent('jarvis-combat-event', {
    detail: { type: 'combat:status', payload: { message: 'hello' } }
  }));
  assert('CustomEvent bridge delivers inbound events', !!bridgeGot && bridgeGot.message === 'hello');

  /* ================= RESULT REPORTING ================= */
  var passed = results.filter(function (r) { return r.pass; }).length;
  var failed = results.length - passed;

  var list = document.getElementById('results');
  var currentGroup2 = '';
  results.forEach(function (r) {
    if (r.group !== currentGroup2) {
      currentGroup2 = r.group;
      var h = document.createElement('h2');
      h.textContent = r.group;
      list.appendChild(h);
    }
    var div = document.createElement('div');
    div.className = 'case ' + (r.pass ? 'pass' : 'fail');
    div.textContent = (r.pass ? 'PASS  ' : 'FAIL  ') + r.name + (r.detail ? '  [' + r.detail + ']' : '');
    list.appendChild(div);
  });

  var summary = { passed: passed, failed: failed, total: results.length };
  document.getElementById('summary').textContent =
    passed + ' passed, ' + failed + ' failed, ' + results.length + ' total';
  document.getElementById('summary').className = failed ? 'fail' : 'ok';

  global.TEST_SUMMARY = summary;
  global.TESTS_DONE = true;

})(window);
