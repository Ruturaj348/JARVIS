/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — calendar.js
   Monthly calendar grid (Sunday-first, matching the reference image).
   Pure date math is separated (calcMonth / prevMonth / nextMonth) so the
   test harness can exercise it without a DOM.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var daysEl, monthLabel, prevBtn, nextBtn, quickWrap;

  /** Pure: build the 6-week cell matrix for a month. Sunday-first. */
  function calcMonth(y, m) {
    var firstDow = new Date(y, m, 1).getDay();      /* 0 = Sunday */
    var daysThis = new Date(y, m + 1, 0).getDate();
    var daysPrev = new Date(y, m, 0).getDate();
    var cells = [];
    for (var i = 0; i < 42; i++) {
      var dayNum, inMonth, cellY, cellM;
      if (i < firstDow) {
        dayNum = daysPrev - firstDow + 1 + i;
        inMonth = false;
        cellM = m - 1; cellY = y;
        if (cellM < 0) { cellM = 11; cellY -= 1; }
      } else if (i < firstDow + daysThis) {
        dayNum = i - firstDow + 1;
        inMonth = true;
        cellM = m; cellY = y;
      } else {
        dayNum = i - (firstDow + daysThis) + 1;
        inMonth = false;
        cellM = m + 1; cellY = y;
        if (cellM > 11) { cellM = 0; cellY += 1; }
      }
      cells.push({
        day: dayNum,
        inMonth: inMonth,
        iso: cellY + '-' + U.pad2(cellM + 1) + '-' + U.pad2(dayNum),
        dow: i % 7
      });
    }
    return { y: y, m: m, cells: cells };
  }

  /** Pure: month arithmetic with year wrap. */
  function shiftMonth(y, m, delta) {
    var t = y * 12 + m + delta;
    return { y: Math.floor(t / 12), m: ((t % 12) + 12) % 12 };
  }

  J.Calendar = {
    viewY: 0, viewM: 0, selectedIso: '',

    /* expose pure helpers for tests */
    calcMonth: calcMonth,
    nextMonth: function (y, m) { return shiftMonth(y, m, 1); },
    prevMonth: function (y, m) { return shiftMonth(y, m, -1); },

    init: function () {
      daysEl = U.byId('calDays');
      monthLabel = U.byId('calMonthLabel');
      prevBtn = U.byId('calPrev');
      nextBtn = U.byId('calNext');
      quickWrap = U.qs('.cal-quick');

      var today = new Date();
      this.viewY = today.getFullYear();
      this.viewM = today.getMonth();
      this.selectedIso = U.isoDate(today);

      var self = this;

      if (prevBtn) prevBtn.addEventListener('click', function () { self.nav(-1); });
      if (nextBtn) nextBtn.addEventListener('click', function () { self.nav(1); });

      if (quickWrap) {
        quickWrap.addEventListener('click', function (e) {
          var btn = e.target.closest('[data-dayoffset]');
          if (!btn) return;
          var d = new Date();
          d.setDate(d.getDate() + parseInt(btn.dataset.dayoffset, 10));
          self.select(U.isoDate(d), { navigate: true });
        });
      }

      if (daysEl) {
        daysEl.addEventListener('click', function (e) {
          var btn = e.target.closest('.cal-day');
          if (!btn || !btn.dataset.iso) return;
          self.select(btn.dataset.iso, { navigate: true });
        });
        daysEl.addEventListener('keydown', function (e) {
          self._onGridKey(e);
        });
      }

      J.bus.on('tasks:changed', function () { self.render(); });

      this.render();
      this._syncQuickChips();
      J.bus.emit('date:selected', { iso: this.selectedIso });
    },

    nav: function (delta) {
      var t = shiftMonth(this.viewY, this.viewM, delta);
      this.viewY = t.y; this.viewM = t.m;
      this.render();
    },

    select: function (iso, opts) {
      opts = opts || {};
      this.selectedIso = iso;
      if (opts.navigate) {
        var parts = iso.split('-');
        this.viewY = parseInt(parts[0], 10);
        this.viewM = parseInt(parts[1], 10) - 1;
      }
      this.render();
      this._syncQuickChips();
      J.bus.emit('date:selected', { iso: iso });
    },

    render: function () {
      if (!daysEl) return;
      var self = this;
      var data = calcMonth(this.viewY, this.viewM);
      var todayIso = U.isoDate(new Date());
      var tasksMap = J.Tasks ? J.Tasks.datesWithTasks() : {};

      monthLabel.textContent = U.MONTHS[data.m] + ' ' + data.y;
      daysEl.innerHTML = '';

      data.cells.forEach(function (c, idx) {
        var cls = 'cal-day' +
          (c.inMonth ? '' : ' out') +
          (c.iso === todayIso ? ' is-today' : '') +
          (c.iso === self.selectedIso ? ' is-selected' : '') +
          (tasksMap[c.iso] ? ' has-tasks' : '');
        var label = c.iso + (c.iso === todayIso ? ' (today)' : '') +
          (tasksMap[c.iso] ? ' — ' + tasksMap[c.iso] + ' task(s)' : '');
        var b = U.el('button', {
          class: cls,
          type: 'button',
          'data-iso': c.iso,
          'data-idx': String(idx),
          'aria-label': label,
          text: String(c.day)
        });
        if (c.iso === self.selectedIso) b.setAttribute('aria-pressed', 'true');
        daysEl.appendChild(b);
      });
    },

    _syncQuickChips: function () {
      if (!quickWrap) return;
      var today = new Date();
      U.qsa('[data-dayoffset]', quickWrap).forEach(function (btn) {
        var d = new Date();
        d.setDate(d.getDate() + parseInt(btn.dataset.dayoffset, 10));
        btn.classList.toggle('is-active', U.isoDate(d) === J.Calendar.selectedIso);
      });
      void today;
    },

    /* Roving focus with arrow keys inside the day grid. */
    _onGridKey: function (e) {
      var moves = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
      if (!(e.key in moves)) return;
      var target = e.target.closest('.cal-day');
      if (!target) return;
      e.preventDefault();
      var idx = parseInt(target.dataset.idx, 10) + moves[e.key];
      if (idx < 0 || idx > 41) return;
      var next = daysEl.querySelector('[data-idx="' + idx + '"]');
      if (next) next.focus();
    }
  };
})();
