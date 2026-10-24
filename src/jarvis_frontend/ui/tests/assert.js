/* Minimal test helper for the browser test runner (mirrors the sidebar
   package's assert.js so both suites can run in the same folder). */
(function (global) {
  'use strict';
  var results = [];
  var listEl = null;

  function bind(el) {
    listEl = el;
    if (listEl) {
      results.forEach(function (r) {
        var li = document.createElement('li');
        li.className = r.ok ? 'pass' : 'fail';
        li.textContent = (r.ok ? 'PASS  ' : 'FAIL  ') + r.name + (r.ok ? '' : '  —  ' + r.msg);
        listEl.appendChild(li);
      });
    }
  }

  function render(name, ok, msg) {
    results.push({ name: name, ok: ok, msg: msg || '' });
    if (listEl) {
      var li = document.createElement('li');
      li.className = ok ? 'pass' : 'fail';
      li.textContent = (ok ? 'PASS  ' : 'FAIL  ') + name + (ok ? '' : '  —  ' + msg);
      listEl.appendChild(li);
    }
    global.console[ok ? 'log' : 'error']((ok ? 'PASS' : 'FAIL') + ' — ' + name + (ok ? '' : ' :: ' + msg));
  }

  function test(name, fn) {
    return Promise.resolve().then(fn).then(
      function () { render(name, true); },
      function (e) { render(name, false, e && e.message ? e.message : String(e)); }
    );
  }

  function assert(cond, msg) { if (!cond) throw new Error(msg || 'Assertion failed'); }
  function assertEqual(actual, expected, msg) {
    if (actual !== expected) {
      throw new Error((msg || 'assertEqual failed') +
        ' (expected ' + JSON.stringify(expected) + ', got ' + JSON.stringify(actual) + ')');
    }
  }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function summary() {
    var pass = results.filter(function (r) { return r.ok; }).length;
    return { total: results.length, pass: pass, fail: results.length - pass, results: results };
  }

  global.TestKit = { test: test, assert: assert, assertEqual: assertEqual, sleep: sleep, bind: bind, summary: summary };
})(window);