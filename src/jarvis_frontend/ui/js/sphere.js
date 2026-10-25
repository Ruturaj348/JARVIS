/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — sphere.js
   The central holographic sphere. SVG rings/ticks/plexus + DOM particles.
   Appearance is driven entirely by [data-state] / [data-mode] attributes —
   no fake activity loops. Respects reduced-motion (no particles, no spin).
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var NS = 'http://www.w3.org/2000/svg';
  var CX = 240, CY = 240;

  var root, stateEl, modeEl, hintEl;

  var HINTS = {
    ready: 'Ready — type a message below or press the microphone.',
    listening: 'Listening... speak now.',
    processing: 'Processing your request...',
    executing: 'Executing task...',
    waiting: 'Waiting for the JARVIS host to respond...',
    completed: 'Task complete.',
    error: 'Something went wrong — see details in the status bar.'
  };

  /* Deterministic PRNG so the plexus looks identical on every load. */
  function mulberry32(seed) {
    return function () {
      seed |= 0; seed = (seed + 0x6D2B79F5) | 0;
      var t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function svgEl(tag, attrs) {
    var node = document.createElementNS(NS, tag);
    if (attrs) Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }

  function buildTicks() {
    var g = U.byId('sphereTicks');
    if (!g) return;
    for (var i = 0; i < 72; i++) {
      var a = (i / 72) * Math.PI * 2;
      var long = i % 6 === 0;
      var r1 = long ? 166 : 171;
      var r2 = 177;
      g.appendChild(svgEl('line', {
        x1: (CX + Math.cos(a) * r1).toFixed(2),
        y1: (CY + Math.sin(a) * r1).toFixed(2),
        x2: (CX + Math.cos(a) * r2).toFixed(2),
        y2: (CY + Math.sin(a) * r2).toFixed(2),
        'class': long ? 'tick tick-long' : 'tick'
      }));
    }
  }

  /* Network "plexus" — the mesh of dots and faint links inside the core,
     similar to the reference image. Static geometry (cheap), subtle drift
     is provided by the parent rotating group. */
  function buildPlexus() {
    var g = U.byId('spherePlexus');
    if (!g) return;
    var rand = mulberry32(20261022);
    var pts = [];
    var COUNT = 46;
    for (var i = 0; i < COUNT; i++) {
      var ang = rand() * Math.PI * 2;
      /* bias radius toward the middle band for a fuller mesh */
      var rad = 150 * Math.sqrt(rand()) * (0.55 + 0.45 * rand());
      var x = CX + Math.cos(ang) * rad;
      var y = CY + Math.sin(ang) * rad * 0.96;
      pts.push({ x: x, y: y, r: 0.9 + rand() * 1.7, o: 0.35 + rand() * 0.5 });
    }
    /* connect nearest neighbours below a distance threshold */
    var TH = 46;
    for (var a = 0; a < pts.length; a++) {
      for (var b = a + 1; b < pts.length; b++) {
        var dx = pts[a].x - pts[b].x, dy = pts[a].y - pts[b].y;
        var d2 = dx * dx + dy * dy;
        if (d2 < TH * TH) {
          g.appendChild(svgEl('line', {
            x1: pts[a].x.toFixed(1), y1: pts[a].y.toFixed(1),
            x2: pts[b].x.toFixed(1), y2: pts[b].y.toFixed(1),
            'class': 'plexus-line'
          }));
        }
      }
    }
    pts.forEach(function (p) {
      g.appendChild(svgEl('circle', {
        cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: p.r.toFixed(2),
        'class': 'plexus-dot', opacity: p.o.toFixed(2)
      }));
    });
  }

  function buildParticles() {
    var box = U.byId('sphereParticles');
    if (!box) return;
    if (U.reducedMotion()) return; /* reduced motion: skip particles entirely */
    var colors = ['p-cyan', 'p-blue', 'p-violet'];
    var rand = mulberry32(777);
    for (var i = 0; i < 12; i++) {
      var s = document.createElement('span');
      s.className = 'particle ' + colors[i % 3];
      var ang = (i / 12) * Math.PI * 2 + rand() * 0.5;
      var rad = (0.42 + rand() * 0.34) * 100 / 2;
      s.style.left = (50 + Math.cos(ang) * rad) + '%';
      s.style.top = (50 + Math.sin(ang) * rad) + '%';
      s.style.animationDelay = (i * 0.9) + 's';
      s.style.animationDuration = (9 + (i % 5) * 2.4) + 's';
      box.appendChild(s);
    }
  }

  J.Sphere = {
    init: function () {
      root = U.byId('sphere');
      stateEl = U.byId('sphereState');
      modeEl = U.byId('sphereMode');
      hintEl = U.byId('sphereHint');

      buildTicks();
      buildPlexus();
      buildParticles();

      var self = this;
      J.bus.on('state:changed', function (e) { self.setState(e.state, e.detail); });
      J.bus.on('mode:changed', function (e) { self.setMode(e.mode); });

      this.setState(J.State.state);
      this.setMode(J.State.mode);
    },

    setState: function (state, detail) {
      if (!root || !J.State.isValidState(state)) return;
      root.dataset.state = state;
      root.setAttribute('aria-label', 'JARVIS core status: ' + state);
      if (stateEl) stateEl.textContent = state.toUpperCase();
      if (hintEl) {
        var base = HINTS[state] || '';
        hintEl.textContent = detail ? base + ' (' + detail + ')' : base;
      }
    },

    setMode: function (mode) {
      if (!root || !J.State.isValidMode(mode)) return;
      root.dataset.mode = mode;
      if (modeEl) {
        modeEl.textContent = (J.State.MODE_LABEL[mode] || mode).toUpperCase();
      }
    }
  };
})();
