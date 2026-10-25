/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — systemPanel.js
   CPU / RAM / Disk gauges + CPU history chart.

   HONESTY RULE: in standalone mode all numbers are SIMULATED and the panel
   is badged "Demo Data". Real telemetry arrives exclusively through
   jarvis:system:metrics from the JARVIS host, which switches the badge to
   "Live" and stops the simulator. Turning demo metrics off in Settings
   shows an empty "--" state instead of any invented values.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var CIRC = 2 * Math.PI * 34; /* gauge circle r=34 -> ~213.6 */

  var badgeEl, canvas, vals = {}, legs = {}, gaugeEls = {};
  var data = { cpu: null, ram: null, disk: null };
  var history = [];
  var timer = null;
  var source = 'demo'; /* 'demo' | 'live' */
  var HIST_MAX = 48;

  function setGauge(key, pct) {
    var circle = gaugeEls[key];
    var el = vals[key];
    var leg = legs[key];
    if (!circle) return;
    if (pct == null || !isFinite(pct)) {
      circle.style.strokeDashoffset = String(CIRC);
      if (el) el.textContent = '--%';
      if (leg) leg.textContent = '--%';
      return;
    }
    var p = U.clamp(pct, 0, 100);
    circle.style.strokeDashoffset = String(CIRC * (1 - p / 100));
    var txt = Math.round(p) + '%';
    if (el) el.textContent = txt;
    if (leg) leg.textContent = txt;
  }

  function drawChart() {
    if (!canvas) return;
    var dpr = window.devicePixelRatio || 1;
    var w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    var ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    if (source === 'demo' && !J.Settings.values.demoMetrics) return;
    if (!history.length) return;

    var step = w / (HIST_MAX - 1);
    var x0 = w - (history.length - 1) * step; /* right-aligned history */

    ctx.beginPath();
    history.forEach(function (v, i) {
      var x = x0 + i * step;
      var y = h - (v / 100) * (h - 8) - 4;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = 'rgba(34, 211, 238, 0.9)';
    ctx.lineWidth = 1.6;
    ctx.stroke();

    /* area fill */
    ctx.lineTo(x0 + (history.length - 1) * step, h);
    ctx.lineTo(x0, h);
    ctx.closePath();
    var grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, 'rgba(34, 211, 238, 0.28)');
    grad.addColorStop(1, 'rgba(34, 211, 238, 0)');
    ctx.fillStyle = grad;
    ctx.fill();

    /* endpoint dot */
    var lastV = history[history.length - 1];
    ctx.beginPath();
    ctx.arc(x0 + (history.length - 1) * step, h - (lastV / 100) * (h - 8) - 4, 2.6, 0, Math.PI * 2);
    ctx.fillStyle = '#a5f3fc';
    ctx.fill();
  }

  function render() {
    var showDemo = source === 'demo' && J.Settings.values.demoMetrics;
    if (source === 'live') {
      setGauge('cpu', data.cpu); setGauge('ram', data.ram); setGauge('disk', data.disk);
    } else if (showDemo) {
      setGauge('cpu', data.cpu); setGauge('ram', data.ram); setGauge('disk', data.disk);
    } else {
      setGauge('cpu', null); setGauge('ram', null); setGauge('disk', null);
    }
    drawChart();
  }

  function setBadge() {
    if (!badgeEl) return;
    if (source === 'live') {
      badgeEl.textContent = 'Live';
      badgeEl.className = 'badge badge-live';
      badgeEl.title = 'Real telemetry received from the JARVIS host.';
    } else if (J.Settings.values.demoMetrics) {
      badgeEl.textContent = 'Demo Data';
      badgeEl.className = 'badge badge-demo';
      badgeEl.title = 'Simulated values for demonstration. Connect the JARVIS host (jarvis:system:metrics) for real telemetry.';
    } else {
      badgeEl.textContent = 'No data';
      badgeEl.className = 'badge badge-standalone';
      badgeEl.title = 'Demo metrics are disabled in Settings. Waiting for the JARVIS host to provide real telemetry.';
    }
  }

  function startDemo() {
    stopTimer();
    timer = setInterval(function () {
      if (document.hidden) return; /* save cycles in background */
      ['cpu', 'ram', 'disk'].forEach(function (k) {
        var base = k === 'cpu' ? 32 : k === 'ram' ? 58 : 70;
        var cur = data[k] == null ? base + Math.random() * 10 : data[k];
        var next = U.clamp(cur + (Math.random() * 9 - 4.5), 5, 95);
        data[k] = next;
        if (k === 'cpu') {
          history.push(next);
          if (history.length > HIST_MAX) history.shift();
        }
      });
      render();
    }, 3000);
  }

  function stopTimer() {
    if (timer) { clearInterval(timer); timer = null; }
  }

  J.SystemPanel = {
    init: function () {
      badgeEl = U.byId('sysBadge');
      canvas = U.byId('sysCanvas');
      vals = { cpu: U.byId('cpuVal'), ram: U.byId('ramVal'), disk: U.byId('diskVal') };
      legs = { cpu: U.byId('legCpu'), ram: U.byId('legRam'), disk: U.byId('legDisk') };
      ['cpu', 'ram', 'disk'].forEach(function (k) {
        gaugeEls[k] = U.qs('.gauge-val.gauge-' + k);
        if (gaugeEls[k]) gaugeEls[k].style.strokeDasharray = String(CIRC);
      });

      /* Seed demo history so the chart is not empty on first paint. */
      var v = 30 + Math.random() * 8;
      for (var i = 0; i < HIST_MAX; i++) {
        v = U.clamp(v + (Math.random() * 8 - 4), 8, 90);
        history.push(v);
      }
      data.cpu = history[history.length - 1];
      data.ram = 55 + Math.random() * 10;
      data.disk = 68 + Math.random() * 8;

      var self = this;
      J.Bridge.on(J.Bridge.EVENTS.SYSTEM_METRICS, function (payload) {
        self.setLive(payload);
      });

      J.bus.on('settings:changed', function (e) {
        if (e.key === 'demoMetrics') { setBadge(); render(); }
      });

      if (typeof ResizeObserver !== 'undefined' && canvas) {
        new ResizeObserver(function () { drawChart(); }).observe(canvas);
      }

      setBadge();
      render();
      startDemo();
    },

    /** Host pushes real telemetry: {cpu, ram, disk} numbers 0..100. */
    setLive: function (payload) {
      if (!payload || typeof payload !== 'object') return;
      var next = {};
      var valid = true;
      ['cpu', 'ram', 'disk'].forEach(function (k) {
        var n = Number(payload[k]);
        if (isFinite(n) && n >= 0 && n <= 100) next[k] = n; else valid = false;
      });
      if (!valid || (!isFinite(next.cpu) && !isFinite(next.ram))) {
        console.warn('[jarvis system] rejected invalid metrics payload:', payload);
        return;
      }
      source = 'live';
      data = { cpu: next.cpu, ram: next.ram, disk: next.disk };
      history.push(next.cpu);
      if (history.length > HIST_MAX) history.shift();
      stopTimer();
      setBadge();
      render();
    }
  };
})();
