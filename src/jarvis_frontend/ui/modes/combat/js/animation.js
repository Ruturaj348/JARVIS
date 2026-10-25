/* ============================================================================
   J.A.R.V.I.S. COMBAT MODE — js/animation.js
   Centralised animation control. Owns the only requestAnimationFrame loop in
   the app (background particles) plus the elapsed-time clock.

   Performance contract:
   - Particle count is tiny (<= 42) and scaled to viewport area.
   - The rAF loop is fully stopped while document.hidden.
   - Reduced motion (user setting or forced override) disables the canvas
     entirely; CSS transitions still communicate state.
   - devicePixelRatio is capped at 1.5 to protect low-end GPUs.
   Exposes: window.CombatAnimation.create(options)
   ========================================================================== */
(function (global) {
  'use strict';

  function create(options) {
    var canvas = options.canvas || null;
    var reducedQuery = (typeof global.matchMedia === 'function')
      ? global.matchMedia('(prefers-reduced-motion: reduce)')
      : null;

    var forcedReduced = false;      // test hook override
    var loopRunning = false;
    var rafId = 0;
    var particles = [];
    var ctx = canvas ? canvas.getContext('2d') : null;
    var dpr = 1;

    /* ---------- Elapsed clock ---------- */
    var elapsedTimer = null;
    var elapsedGetters = [];

    function fmt(ms) {
      var s = Math.max(0, Math.floor(ms / 1000));
      var h = Math.floor(s / 3600);
      var m = Math.floor((s % 3600) / 60);
      var sec = s % 60;
      function p(n) { return (n < 10 ? '0' : '') + n; }
      return h > 0
        ? 'T+' + h + ':' + p(m) + ':' + p(sec)
        : 'T+' + p(m) + ':' + p(sec);
    }

    function tickElapsed() {
      if (!elapsedGetters.length) { return; }
      var text = null;
      for (var i = 0; i < elapsedGetters.length; i++) {
        var ms = elapsedGetters[i]();
        if (ms === null || typeof ms !== 'number') { text = null; break; }
        var f = fmt(ms);
        if (text === null) { text = f; }
      }
      var els = options.timerEls || [];
      for (var j = 0; j < els.length; j++) {
        if (!els[j]) { continue; }
        if (text === null) {
          if (els[j].textContent !== 'T+00:00') { els[j].textContent = 'T+00:00'; }
        } else if (els[j].textContent !== text) {
          els[j].textContent = text;
        }
      }
    }

    function startElapsed(getterFns) {
      elapsedGetters = getterFns || [];
      if (elapsedTimer) { global.clearInterval(elapsedTimer); }
      tickElapsed();
      elapsedTimer = global.setInterval(tickElapsed, 500);
    }

    function stopElapsed() {
      elapsedGetters = [];
      if (elapsedTimer) { global.clearInterval(elapsedTimer); elapsedTimer = null; }
      var els = options.timerEls || [];
      for (var j = 0; j < els.length; j++) {
        if (els[j]) { els[j].textContent = 'T+00:00'; }
      }
    }

    /* ---------- Particles ---------- */
    var MAX_PARTICLES = 42;

    function resizeCanvas() {
      if (!canvas || !ctx) { return; }
      dpr = Math.min(global.devicePixelRatio || 1, 1.5);
      canvas.width = Math.floor(canvas.clientWidth * dpr);
      canvas.height = Math.floor(canvas.clientHeight * dpr);
      seedParticles();
    }

    function seedParticles() {
      var w = canvas.width, h = canvas.height;
      var area = (w / dpr) * (h / dpr);
      var count = Math.min(MAX_PARTICLES, Math.max(16, Math.round(area / 34000)));
      particles = [];
      for (var i = 0; i < count; i++) {
        particles.push({
          x: Math.random() * w,
          y: Math.random() * h,
          r: (0.6 + Math.random() * 1.4) * dpr,
          vy: -(6 + Math.random() * 14) * dpr,     // px per second, upward
          vx: (Math.random() - 0.5) * 5 * dpr,
          a: 0.06 + Math.random() * 0.22
        });
      }
    }

    function drawFrame(dtSec) {
      if (!ctx || !canvas) { return; }
      var w = canvas.width, h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      for (var i = 0; i < particles.length; i++) {
        var p = particles[i];
        p.y += p.vy * dtSec;
        p.x += p.vx * dtSec;
        if (p.y < -4) { p.y = h + 4; p.x = Math.random() * w; }
        if (p.x < -4) { p.x = w + 4; }
        if (p.x > w + 4) { p.x = -4; }
        ctx.globalAlpha = p.a;
        ctx.fillStyle = '#ff4b45';
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, 6.2831853);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }

    var lastTs = 0;

    function loop(ts) {
      if (!loopRunning) { return; }
      var dt = lastTs ? Math.min(0.05, (ts - lastTs) / 1000) : 0.016;
      lastTs = ts;
      drawFrame(dt);
      rafId = global.requestAnimationFrame(loop);
    }

    function startLoop() {
      if (loopRunning || !canvas || isReducedMotion()) { return; }
      loopRunning = true;
      lastTs = 0;
      rafId = global.requestAnimationFrame(loop);
    }

    function stopLoop() {
      loopRunning = false;
      if (rafId) { global.cancelAnimationFrame(rafId); rafId = 0; }
      if (ctx && canvas) { ctx.clearRect(0, 0, canvas.width, canvas.height); }
    }

    /* ---------- Reduced motion ---------- */
    function isReducedMotion() {
      if (forcedReduced) { return true; }
      return !!(reducedQuery && reducedQuery.matches);
    }

    function applyMotionSetting() {
      document.body.classList.toggle('reduced-motion', isReducedMotion());
      if (isReducedMotion()) { stopLoop(); } else { startLoop(); }
    }

    function setReducedMotion(forced) {
      forcedReduced = !!forced;
      applyMotionSetting();
    }

    /* ---------- Wiring ---------- */
    function onVisibility() {
      if (document.hidden) { stopLoop(); } else { startLoop(); }
    }

    function start() {
      resizeCanvas();
      applyMotionSetting();

      if (reducedQuery && typeof reducedQuery.addEventListener === 'function') {
        reducedQuery.addEventListener('change', applyMotionSetting);
      } else if (reducedQuery && typeof reducedQuery.addListener === 'function') {
        reducedQuery.addListener(applyMotionSetting); // legacy
      }
      document.addEventListener('visibilitychange', onVisibility);

      var resizeDebounce = 0;
      global.addEventListener('resize', function () {
        global.clearTimeout(resizeDebounce);
        resizeDebounce = global.setTimeout(resizeCanvas, 150);
      });

      // In reduced motion the canvas stays dark; that is intended.
      if (!isReducedMotion()) { startLoop(); }
    }

    function destroy() {
      stopLoop();
      stopElapsed();
      document.removeEventListener('visibilitychange', onVisibility);
    }

    return Object.freeze({
      start: start,
      destroy: destroy,
      startElapsed: startElapsed,
      stopElapsed: stopElapsed,
      isReducedMotion: isReducedMotion,
      setReducedMotion: setReducedMotion,
      particleCount: function () { return particles.length; }
    });
  }

  global.CombatAnimation = Object.freeze({ create: create });

})(typeof window !== 'undefined' ? window : globalThis);
