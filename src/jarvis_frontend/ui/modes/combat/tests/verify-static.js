#!/usr/bin/env node
/* ============================================================================
   J.A.R.V.I.S. COMBAT MODE — tests/verify-static.js
   Dependency-free static verification. Run:  node tests/verify-static.js
   Exit code 0 = pass, 1 = fail. Checks:
     - required files exist
     - every <script src> / <link href> target exists (no broken paths)
     - no external network references in shipped code (must run offline)
     - no obvious secrets / API keys
     - CSS braces balanced
     - documentation files non-trivial
   ========================================================================== */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
let failures = 0;
let checks = 0;

function ok(cond, label, detail) {
  checks++;
  if (cond) {
    console.log('  [ OK ] ' + label);
  } else {
    failures++;
    console.log('  [FAIL] ' + label + (detail ? '  -- ' + detail : ''));
  }
}

function read(p) { return fs.readFileSync(p, 'utf8'); }

console.log('J.A.R.V.I.S. Combat Mode — static verification');
console.log('Root: ' + ROOT);

/* 1. required files ------------------------------------------------------- */
console.log('\n[1] Required files');
const REQUIRED = [
  'index.html', 'styles.css', 'app.js',
  'js/state.js', 'js/scenarios.js', 'js/adapter.js', 'js/animation.js',
  'assets/favicon.svg',
  'tests/index.html', 'tests/tests.js', 'tests/verify-static.js', 'tests/MANUAL-QA.md',
  'README.md', 'INTEGRATION.md', 'LICENSES.md'
];
REQUIRED.forEach(f => {
  ok(fs.existsSync(path.join(ROOT, f)), 'exists: ' + f);
});

/* 2. asset references ----------------------------------------------------- */
console.log('\n[2] Asset references resolve');
['index.html', 'tests/index.html'].forEach(htmlFile => {
  const html = read(path.join(ROOT, htmlFile));
  const refs = [...html.matchAll(/(?:src|href)="([^"]+)"/g)].map(m => m[1])
    .filter(u => !u.startsWith('#') && !u.startsWith('data:') && !/^[a-z]+:/i.test(u));
  refs.forEach(ref => {
    const target = path.resolve(path.dirname(path.join(ROOT, htmlFile)), ref.split('?')[0]);
    ok(fs.existsSync(target), htmlFile + ' -> ' + ref);
  });
});

/* 3. offline-only (no external URLs in shipped code) ---------------------- */
console.log('\n[3] Offline integrity (no network references in code)');
const CODE_FILES = ['index.html', 'styles.css', 'app.js', 'js/state.js',
  'js/scenarios.js', 'js/adapter.js', 'js/animation.js',
  'tests/index.html', 'tests/tests.js'];
CODE_FILES.forEach(f => {
  const content = read(path.join(ROOT, f));
  const urls = [...content.matchAll(/https?:\/\/[^\s"'<>)\]]+/g)].map(m => m[0]);
  ok(urls.length === 0, 'no external URLs in ' + f, urls.slice(0, 3).join(', '));
});

/* 4. secrets scan ---------------------------------------------------------- */
console.log('\n[4] No secrets / credentials');
const SECRET_RE = /(sk-[A-Za-z0-9]{16,}|api[_-]?key\s*[:=]\s*['"][^'"]{8,}|Bearer\s+[A-Za-z0-9._-]{20,}|password\s*[:=]\s*['"][^'"]{6,})/i;
[...CODE_FILES, 'README.md', 'INTEGRATION.md'].forEach(f => {
  const content = read(path.join(ROOT, f));
  ok(!SECRET_RE.test(content), 'no secret patterns in ' + f);
});

/* 5. CSS sanity ------------------------------------------------------------ */
console.log('\n[5] CSS sanity');
{
  const css = read(path.join(ROOT, 'styles.css')).replace(/\/\*[\s\S]*?\*\//g, '');
  const open = (css.match(/\{/g) || []).length;
  const close = (css.match(/\}/g) || []).length;
  ok(open === close && open > 50, 'CSS braces balanced', open + ' open / ' + close + ' close');
  ok(!/backdrop-filter/.test(css), 'no backdrop-filter (performance)');
  ok(/prefers-reduced-motion/.test(css), 'reduced-motion support present');
}

/* 6. JS sanity -------------------------------------------------------------- */
console.log('\n[6] JS sanity');
['js/state.js', 'js/scenarios.js', 'js/adapter.js', 'js/animation.js', 'app.js'].forEach(f => {
  const js = read(path.join(ROOT, f));
  const open = (js.match(/\{/g) || []).length;
  const close = (js.match(/\}/g) || []).length;
  ok(open === close, f + ': braces balanced', open + '/' + close);
  ok(!/\beval\s*\(/.test(js), f + ': no eval()');
  ok(!/document\.write/.test(js), f + ': no document.write');
});
{
  const html = read(path.join(ROOT, 'index.html'));
  const order = ['js/state.js', 'js/scenarios.js', 'js/adapter.js', 'js/animation.js', 'app.js'];
  let lastIdx = -1, ordered = true;
  order.forEach(s => {
    const i = html.indexOf(s);
    if (i < 0 || i < lastIdx) { ordered = false; }
    lastIdx = i;
  });
  ok(ordered, 'script load order preserved (state -> scenarios -> adapter -> animation -> app)');
}

/* 7. documentation ---------------------------------------------------------- */
console.log('\n[7] Documentation');
{
  const readme = read(path.join(ROOT, 'README.md'));
  ok(readme.length > 3000, 'README.md substantial', readme.length + ' chars');
  ok(/WebView2/i.test(readme), 'README covers WebView2 hosting');
  const integ = read(path.join(ROOT, 'INTEGRATION.md'));
  ok(integ.length > 3000, 'INTEGRATION.md substantial', integ.length + ' chars');
  ok(integ.includes('combat:task-start') && integ.includes('combat:decision-submit'),
    'INTEGRATION.md documents event names');
  const lic = read(path.join(ROOT, 'LICENSES.md'));
  ok(lic.length > 400, 'LICENSES.md present', lic.length + ' chars');
  const qa = read(path.join(ROOT, 'tests/MANUAL-QA.md'));
  ok(qa.length > 1500, 'MANUAL-QA.md present', qa.length + ' chars');
}

/* result --------------------------------------------------------------------*/
console.log('\n----------------------------------------');
console.log((failures === 0 ? 'ALL CHECKS PASSED' : failures + ' CHECK(S) FAILED') +
  '  (' + checks + ' checks)');
process.exit(failures === 0 ? 0 : 1);
