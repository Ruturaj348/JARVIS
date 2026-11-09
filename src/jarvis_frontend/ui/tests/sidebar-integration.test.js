/* ============================================================
   JARVIS Sidebar integration tests (browser).

   Verifies that the sidebar works with the JARVIS_BRIDGE when
   the real runtime is available, and that honest behavior is
   preserved when it is not:
   - microphone stays unavailable (no STT subsystem)
   - tasks render from real runtime state
   - messages are XSS-safe
   - the sidebar never fabricates an assistant answer
   - toggle/open/close works

   Run: open tests/index.html
   ============================================================ */
(function (global) {
  'use strict';
  var T = global.TestKit;
  var bed = document.getElementById('testbed');

  /* ---------- harness: mount a real sidebar ---------- */
  var SB = global.JARVIS_SIDEBAR;
  var mount;

  function freshMount() { var d = document.createElement('div'); bed.appendChild(d); return d; }
  function reset() {
    if (global.JARVIS_SIDEBAR_BRIDGE && global.JARVIS_SIDEBAR_BRIDGE.teardown) {
      global.JARVIS_SIDEBAR_BRIDGE.teardown();
    }
    if (global.JARVIS_BRIDGE) delete global.JARVIS_BRIDGE;
    if (SB && SB.isReady && SB.isReady()) SB.destroy();
    bed.innerHTML = '';
    return T.sleep(0);
  }
  function init(opts) {
    mount = freshMount();
    SB.init(Object.assign({ mount: mount }, opts || {}));
    return SB;
  }
  function panel() { return bed.querySelector('.jvs'); }
  function logEl() { return bed.querySelector('.jvs__log'); }
  function inputEl() { return bed.querySelector('.jvs__input'); }
  function micBtn() { return bed.querySelector('.jvs__mic'); }

  /* ---- fake JARVIS_BRIDGE matching the real contract ---- */
  var stub = null;
  function installStubRuntime(state, noBridge) {
    stub = state || {};
    stub.calls = [];
    if (!noBridge) {
      global.JARVIS_BRIDGE = {
        isOnline: function () { return stub.online !== false; },
        lastState: stub.state || {},
        sync: function () { return Promise.resolve(); },
        post: function (action, payload) { stub.calls.push(['post', action, payload]); return Promise.resolve({ ok: true }); },
        command: function (action, payload) {
          stub.calls.push(['command', action, payload]);
          if (stub.failCommand) return Promise.reject(new Error(stub.failCommand));
          return Promise.resolve(stub.commandResult || { ok: true, text: 'stub' });
        },
        launchApp: function (id) { stub.calls.push(['launchApp', id]); return Promise.resolve({ ok: true }); },
        openYouTube: function () { stub.calls.push(['openYouTube']); return Promise.resolve({ ok: true }); }
      };
    }
    global.JARVIS_SIDEBAR_BRIDGE.init({ mount: freshMount() });
    return global.JARVIS_SIDEBAR;
  }
  function removeStubRuntime() {
    if (global.JARVIS_SIDEBAR_BRIDGE && global.JARVIS_SIDEBAR_BRIDGE.teardown) {
      global.JARVIS_SIDEBAR_BRIDGE.teardown();
    }
    if (global.JARVIS_BRIDGE) delete global.JARVIS_BRIDGE;
  }

  /* ---------- tests ---------- */

  var chain = Promise.resolve();
  function addTest(name, fn) {
    chain = chain.then(function () {
      return reset().then(function () { return T.test(name, fn); });
    });
  }

  addTest('integration-api.js exposes the documented public API', function () {
    var api = SB;
    ['init', 'open', 'close', 'toggle', 'isOpen', 'minimize', 'restore', 'isOpen', 'setActiveTab',
     'addMessage', 'updateMessage', 'setMessages', 'clearConversation',
     'beginAssistantTurn', 'endAssistantTurn', 'onMessageSubmit', 'onCancelRequest',
     'setMicrophoneState', 'setMicrophoneVisible', 'onMicrophoneToggle', 'setStatus',
     'setTasks', 'upsertTask', 'setMemories', 'setQuickActions', 'onQuickAction',
     'onTabChange', 'onOpen', 'onClose', 'notify', 'dismissNotification', 'focusInput', 'destroy'
    ].forEach(function (k) {
      T.assertEqual(typeof api[k], 'function', 'API missing: ' + k);
    });
  });

  addTest('init() starts closed and inert', function () {
    var api = init();
    T.assertEqual(api.isOpen(), false, 'closed initially');
    T.assert(panel().hasAttribute('inert'), 'inert while closed');
    T.assertEqual(panel().getAttribute('data-state'), 'closed', 'closed data-state');
  });

  addTest('sidebar mounts without a demo badge in production mode', function () {
    init({ demo: false });
    T.assertEqual(bed.querySelector('.jvs__demochip').hidden, true, 'demo chip hidden');
  });

  addTest('open → focused input; close → focus restored', async () => {
    var api = init();
    T.assertEqual(api.open(), true, 'open');
    await T.sleep(300);
    T.assert(document.activeElement === inputEl(), 'input focused');
    T.assertEqual(api.close(), true, 'closed');
    T.assertEqual(api.isOpen(), false, 'not open');
  });

  addTest('toggle() opens then closes', function () {
    var api = init();
    api.toggle();
    T.assert(api.isOpen(), 'opened');
    api.toggle();
    T.assertEqual(api.isOpen(), false, 'closed');
  });

  addTest('user text is XSS-safe (textContent only)', function () {
    var api = init();
    api.addMessage({ role: 'user', text: '<img src=x onerror="window.__sx=1">' });
    T.assert(logEl().querySelector('img') === null, 'no element injected');
    T.assert(global.window.__sx === undefined, 'no script executed');
    T.assert(logEl().textContent.indexOf('<img') !== -1, 'literal text');
  });

  addTest('no handler → honest backend-not-connected notice, no fake assistant reply', function () {
    var api = init();
    inputEl().value = 'hello';
    inputEl().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    T.assert(logEl().textContent.indexOf('backend not connected') !== -1, 'honest notice shown');
    T.assertEqual(bed.querySelectorAll('.jvs-msg--assistant').length, 0, 'no fabricated answer');
  });

  addTest('mic state is rendered truthfully and disabled when unavailable', function () {
    var api = init();
    T.assertEqual(api.setMicrophoneState('unavailable', 'no STT'), true, 'unavailable accepted');
    T.assertEqual(micBtn().getAttribute('data-mic'), 'unavailable', 'attr');
    T.assertEqual(micBtn().disabled, true, 'button disabled');
    T.assertEqual(api.setMicrophoneState('bogus'), false, 'invalid rejected');
    T.assertEqual(micBtn().getAttribute('data-mic'), 'unavailable', 'state unchanged');
  });

  addTest('setStatus reflects real runtime state', function () {
    var api = init();
    T.assertEqual(api.setStatus({ connection: 'online', label: 'Core RUNNING', session: 'abc123' }), true, 'accepted');
    var status = bed.querySelector('.jvs__status');
    T.assertEqual(status.getAttribute('data-connection'), 'online', 'attr');
    T.assertEqual(bed.querySelector('.jvs__statuslabel').textContent, 'Core RUNNING', 'label');
    T.assert(status.title.indexOf('abc123') !== -1, 'session tooltip');
  });

  addTest('tasks render from real runtime task data', function () {
    var api = init();
    api.setTasks([
      { id: 't1', title: 'Standup', status: 'done' },
      { id: 't2', title: 'Deploy', status: 'running' }
    ]);
    var rows = bed.querySelectorAll('.jvs-task');
    T.assertEqual(rows.length, 2, 'two tasks');
    T.assertEqual(rows[0].querySelector('.jvs-chip').textContent, 'done', 'chip status');
    api.clearTasks();
    T.assert(bed.querySelector('[data-body="tasks"] .jvs-empty'), 'empty state');
  });

  addTest('quick actions render and fire with payload', function () {
    var api = init();
    var got = null;
    api.onQuickAction(function (a) { got = a; });
    api.setQuickActions([{ id: 'notepad', label: 'Notepad', icon: 'file' }]);
    var btn = bed.querySelector('.jvs-action');
    T.assert(btn, 'action rendered');
    btn.click();
    T.assert(got && got.id === 'notepad', 'event payload');
  });

  addTest('tabs switch panels and fire events', function () {
    var api = init();
    var got = null;
    api.onTabChange(function (p) { got = p; });
    bed.querySelector('[data-tab="tasks"]').click();
    T.assertEqual(api.getActiveTab(), 'tasks', 'tab switched');
    T.assertEqual(bed.querySelector('[data-view="tasks"]').hidden, false, 'panel visible');
    T.assertEqual(bed.querySelector('[data-view="chat"]').hidden, true, 'chat hidden');
    T.assert(got && got.tab === 'tasks', 'event');
  });

  addTest('busy/cancel: send becomes stop; cancel fires once', function () {
    var api = init();
    var cancels = 0;
    api.onCancelRequest(function () { cancels++; });
    api.beginAssistantTurn({ label: 'Working…' });
    T.assert(api.isBusy(), 'busy');
    T.assert(bed.querySelector('.jvs-msg--typing'), 'typing indicator');
    T.assertEqual(bed.querySelector('.jvs__send').getAttribute('aria-label'), 'Cancel response', 'stop icon');
    bed.querySelector('.jvs__send').click();
    T.assertEqual(cancels, 1, 'cancel delivered once');
    api.endAssistantTurn();
    T.assertEqual(api.isBusy(), false, 'busy ended');
  });

  addTest('Escape closes the sidebar', function () {
    var api = init();
    api.open();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    T.assertEqual(api.isOpen(), false, 'closed by Escape');
  });

  addTest('destroy() removes DOM; re-init works; no duplicate sidebars', function () {
    var api = init();
    api.open();
    api.destroy();
    T.assert(bed.querySelector('.jvs') === null, 'DOM removed');
    api.init({ mount: freshMount() });
    T.assertEqual(bed.querySelectorAll('.jvs').length, 1, 'single sidebar after re-init');
    api.init({ mount: freshMount() });
    T.assertEqual(bed.querySelectorAll('.jvs').length, 1, 'duplicate init ignored');
  });

  addTest('minimize collapses to header; restore returns full panel', function () {
    var api = init();
    api.open();
    api.minimize();
    T.assert(panel().classList.contains('jvs--minimized'), 'minimized');
    api.restore();
    T.assertEqual(panel().classList.contains('jvs--minimized'), false, 'restored');
  });

  addTest('clicking the minimized header bar restores the sidebar', function () {
    var api = init();
    api.open();
    api.minimize();
    T.assert(panel().classList.contains('jvs--minimized'), 'minimized');
    bed.querySelector('.jvs__header').click();
    T.assertEqual(panel().classList.contains('jvs--minimized'), false,
                  'header click restored');
    T.assert(api.isOpen(), 'still open');
  });

  addTest('pre-init calls are buffered and applied after init', function () {
    SB.destroy();
    bed.innerHTML = '';
    SB.open();
    SB.addMessage({ role: 'system', text: 'buffered before init' });
    SB.init({ mount: freshMount() });
    T.assert(SB.isOpen(), 'buffered open applied');
    T.assert(bed.querySelector('.jvs__log').textContent.indexOf('buffered before init') !== -1, 'buffered message applied');
  });

  /* ---------- with a stubbed real runtime ---------- */

  addTest('with runtime: chat submit is forwarded to the runtime', function () {
    var api = installStubRuntime({
      state: { lifecycle: 'RUNNING', capabilities: { thinking: false }, apps: [], tasks: {} },
      commandResult: { ok: false, text: 'JARVIS cannot answer yet.' }
    });
    api.open();
    inputEl().value = 'hello jarvis';
    inputEl().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    var commands = stub.calls.filter(function (c) { return c[0] === 'command' && c[1] === 'send_message'; });
    T.assertEqual(commands.length, 1, 'exactly one send_message command');
    T.assertEqual(commands[0][2].text, 'hello jarvis', 'payload forwarded verbatim');
    removeStubRuntime();
  });

  addTest('with runtime: mic click does not claim listening without a voice subsystem', function () {
    var api = installStubRuntime({ state: { lifecycle: 'RUNNING' } });
    api.open();
    micBtn().click();
    T.assertEqual(micBtn().getAttribute('data-mic'), 'unavailable', 'still unavailable');
    T.assertEqual(micBtn().disabled, true, 'still disabled');
    removeStubRuntime();
  });

  addTest('with runtime: quick action launches the real app', function () {
    var api = installStubRuntime({
      state: { lifecycle: 'RUNNING', apps: [{ id: 'notepad', label: 'Notepad', available: true }] }
    });
    api.open();
    api.setQuickActions([{ id: 'notepad', label: 'Notepad', icon: 'file' }]);
    bed.querySelector('.jvs-action').click();
    var launches = stub.calls.filter(function (c) { return c[0] === 'launchApp'; });
    T.assertEqual(launches.length, 1, 'launch forwarded');
    T.assertEqual(launches[0][1], 'notepad', 'correct app');
    removeStubRuntime();
  });

  addTest('with runtime: tasks are populated from real runtime state', function () {
    var api = installStubRuntime({
      state: {
        lifecycle: 'RUNNING',
        tasks: { '2026-10-11': [{ id: 'rt1', title: 'Real task', time: '09:00', done: false }] }
      }
    });
    api.open();
    var rows = bed.querySelectorAll('.jvs-task');
    T.assertEqual(rows.length, 1, 'real task rendered');
    T.assert(rows[0].textContent.indexOf('Real task') !== -1, 'task title from runtime');
    removeStubRuntime();
  });

  addTest('with runtime: offline runtime shows offline status', function () {
    var api = installStubRuntime({ state: { lifecycle: 'RUNNING' }, online: false });
    api.open();
    var status = bed.querySelector('.jvs__status');
    T.assertEqual(status.getAttribute('data-connection'), 'offline', 'offline status is truthful');
    removeStubRuntime();
  });

  addTest('without runtime: chat shows honest unreachable error', function () {
    installStubRuntime({ state: {} }, true);
    var api = global.JARVIS_SIDEBAR;
    api.open();
    inputEl().value = 'hello';
    inputEl().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    T.assert(logEl().textContent.indexOf('not reachable') !== -1, 'honest unreachable error');
    removeStubRuntime();
  });

  /* ----------------------------------------------------------------------
     The × button path: closing must reach the runtime's AUTHORITATIVE
     hide (which hides the native overlay and restores the captured
     application window), not merely hide the HTML panel.
     ---------------------------------------------------------------------- */

  addTest('× close() forwards hide_sidebar to the runtime', function () {
    var commands = [];
    installStubRuntime({ state: { lifecycle: 'RUNNING', apps: [], tasks: {} } }, false);
    global.JARVIS_BRIDGE.command = function (action, payload) {
      commands.push([action, payload]);
      return Promise.resolve({ ok: true, forwarded: true, open: false });
    };
    /* sidebar-bridge.js defines its own JARVIS_SIDEBAR_BRIDGE, so the
       runtime stub var is read fresh on every call. */
    var api = global.JARVIS_SIDEBAR;
    api.open();
    api.close();
    var hides = commands.filter(function (c) { return c[0] === 'hide_sidebar'; });
    T.assertEqual(hides.length, 1, 'exactly one hide_sidebar command');
    T.assertEqual(api.isOpen(), false, 'panel also hidden locally');
    removeStubRuntime();
  });

  addTest('open() forwards show_sidebar to the runtime', function () {
    var commands = [];
    installStubRuntime({ state: { lifecycle: 'RUNNING', apps: [], tasks: {} } }, false);
    global.JARVIS_BRIDGE.command = function (action, payload) {
      commands.push([action, payload]);
      return Promise.resolve({ ok: true, forwarded: true, open: true });
    };
    var api = global.JARVIS_SIDEBAR;
    api.ensureBridgeReady ? api.ensureBridgeReady() : null;
    api.open();
    var shows = commands.filter(function (c) { return c[0] === 'show_sidebar'; });
    T.assertEqual(shows.length, 1, 'exactly one show_sidebar command');
    removeStubRuntime();
  });

  addTest('× close twice does not send a second hide_sidebar', function () {
    var commands = [];
    installStubRuntime({ state: { lifecycle: 'RUNNING', apps: [], tasks: {} } }, false);
    global.JARVIS_BRIDGE.command = function (action, payload) {
      commands.push([action, payload]);
      return Promise.resolve({ ok: true, forwarded: true, open: false });
    };
    var api = global.JARVIS_SIDEBAR;
    api.open();
    api.close();
    api.close();
    var hides = commands.filter(function (c) { return c[0] === 'hide_sidebar'; });
    T.assertEqual(hides.length, 1, 'closing twice must not re-send hide');
    removeStubRuntime();
  });

  addTest('× close hides the window even when the runtime bridge is down', function () {
    var hides = 0;
    if (global.JARVIS_BRIDGE) delete global.JARVIS_BRIDGE;
    installStubRuntime({ state: { lifecycle: 'RUNNING', apps: [], tasks: {} } }, true);
    global.JARVIS_HOST = {
      hide: function () { hides += 1; return Promise.resolve(true); }
    };
    var api = global.JARVIS_SIDEBAR;
    api.open();
    api.close();
    return Promise.resolve().then(function () { return null; }).then(function () {
      T.assertEqual(hides, 1, 'host hide fallback used exactly once');
      T.assertEqual(api.isOpen(), false, 'panel hidden locally');
      delete global.JARVIS_HOST;
      removeStubRuntime();
    });
  });

  /* ---------- run ---------- */
  window.addEventListener('DOMContentLoaded', function () {
    T.bind(document.getElementById('results'));
    chain.then(function () {
      var s = T.summary();
      var el = document.getElementById('summary');
      el.textContent = s.pass + ' / ' + s.total + ' tests passed' + (s.fail ? ' — ' + s.fail + ' FAILED' : '');
      el.style.color = s.fail ? '#ff9d9d' : '#7fe0a2';
      global.__JARVIS_SIDEBAR_BRIDGE_TEST_SUMMARY__ = s;
    });
  });
})(window);