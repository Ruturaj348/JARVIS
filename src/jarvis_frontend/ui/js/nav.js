/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — nav.js
   Top navigation: live local clock, weather placeholder (host can push real
   data), nav item routing, Tools dropdown, Screen Share / Backup adapters.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var clockTime, clockDate, weatherText, weatherSub, weatherPill, toolsBtn, toolsMenu;

  function tickClock() {
    var now = new Date();
    if (clockTime) clockTime.textContent = U.fmtTime12(now);
    if (clockDate) clockDate.textContent = U.fmtDateNav(now);
  }

  function setActiveNav(name) {
    U.qsa('.topnav .nav-item').forEach(function (b) {
      b.classList.toggle('is-active', b.dataset.nav === name);
    });
  }

  function flashPanel(panelId) {
    var p = U.byId(panelId);
    if (!p) return;
    p.scrollIntoView({ block: 'nearest', behavior: U.reducedMotion() ? 'auto' : 'smooth' });
    p.classList.remove('is-flash');
    /* restart the animation */
    void p.offsetWidth;
    p.classList.add('is-flash');
    p.classList.remove('is-collapsed');
  }

  function buildToolsMenu() {
    if (toolsMenu) return;
    toolsMenu = U.el('div', { class: 'menu', id: 'toolsMenu', hidden: 'hidden', role: 'menu' });
    var items = [
      { icon: 'i-calc', label: 'Calculator', fn: function () { J.QuickActions.run('calculator'); } },
      { icon: 'i-note', label: 'Create Note', fn: function () { J.QuickActions.run('create-note'); } },
      { icon: 'i-search', label: 'Web Search', fn: function () { J.QuickActions.run('search'); } },
      { icon: 'i-info', label: 'System Info', fn: function () { J.QuickActions.run('system-info'); } },
      { icon: 'i-plus', label: 'Add Website', fn: function () { J.QuickActions.run('add-website'); } }
    ];
    items.forEach(function (it) {
      toolsMenu.appendChild(U.el('button', {
        type: 'button', role: 'menuitem',
        onclick: function () { hideMenu(); it.fn(); }
      },
        U.el('span', { class: 'icon-wrap', html: '<svg class="icon"><use href="#' + it.icon + '"></use></svg>' }),
        document.createTextNode(it.label)
      ));
    });
    toolsMenu.appendChild(U.el('div', {
      class: 'menu-note',
      text: 'Desktop-level tools arrive with the JARVIS host integration.'
    }));
    document.body.appendChild(toolsMenu);
  }

  function positionMenu() {
    if (!toolsMenu || !toolsBtn) return;
    var r = toolsBtn.getBoundingClientRect();
    toolsMenu.style.top = (r.bottom + 8) + 'px';
    toolsMenu.style.left = Math.max(8, Math.min(r.left, window.innerWidth - 220)) + 'px';
  }

  function hideMenu() {
    if (toolsMenu) toolsMenu.hidden = true;
    if (toolsBtn) toolsBtn.setAttribute('aria-expanded', 'false');
    document.removeEventListener('mousedown', onDocDown, true);
  }

  function onDocDown(e) {
    if (toolsMenu && !toolsMenu.hidden && !toolsMenu.contains(e.target) && e.target !== toolsBtn) {
      hideMenu();
    }
  }

  function hostNoticeDialog(title, bodyText, eventName, payload) {
    var lead = U.el('p', { class: 'lead', text: bodyText });
    var schema = U.el('pre', { class: 'event-schema', text: 'event: ' + eventName + '\npayload: ' + JSON.stringify(payload, null, 2) });
    var fine = U.el('p', {
      class: 'fineprint',
      text: 'In standalone demo mode nothing is executed on your computer. The request is only dispatched to the documented integration adapter.'
    });
    var actions = U.el('div', { class: 'modal-actions' },
      U.el('button', {
        class: 'btn btn-ghost', type: 'button', text: 'Close',
        onclick: function () { J.Dialogs.close(); }
      }),
      U.el('button', {
        class: 'btn btn-primary', type: 'button', text: 'Dispatch request',
        onclick: function () {
          J.Bridge.send(eventName, payload);
          J.Toast.show('Request dispatched: ' + eventName, 'info');
          J.Dialogs.close();
        }
      })
    );
    J.Dialogs.open({ title: title, content: U.el('div', null, lead, schema, fine, actions) });
  }

  J.Nav = {
    init: function () {
      clockTime = U.byId('clockTime');
      clockDate = U.byId('clockDate');
      weatherText = U.byId('weatherText');
      weatherSub = U.byId('weatherSub');
      weatherPill = U.byId('weatherPill');
      toolsBtn = U.qs('.topnav [data-nav="tools"]');

      tickClock();
      setInterval(tickClock, 1000);

      /* ---- nav routing ---- */
      U.qsa('.topnav .nav-item').forEach(function (btn) {
        btn.addEventListener('click', function () {
          var nav = btn.dataset.nav;
          setActiveNav(nav);
          J.Bridge.send(J.Bridge.EVENTS.NAV_CHANGE, { id: nav, source: 'normal-ui' });
          if (nav === 'home') {
            ['col-left', 'col-center', 'col-right'].forEach(function (cls) {
              var col = U.qs('.' + cls);
              if (col) col.scrollTo({ top: 0 });
            });
            J.State.set('ready');
          } else if (nav === 'apps') {
            flashPanel('panelQuick');
          } else if (nav === 'files') {
            hostNoticeDialog(
              'Files — host integration required',
              'Browsing and opening files on this PC is performed by the JARVIS host runtime. Standalone browser pages are not allowed to touch the file system.',
              J.Bridge.EVENTS.FILE_OPEN,
              { path: '', source: 'ui' }
            );
          } else if (nav === 'tools') {
            buildToolsMenu();
            positionMenu();
            toolsMenu.hidden = !toolsMenu.hidden;
            toolsBtn.setAttribute('aria-expanded', toolsMenu.hidden ? 'false' : 'true');
            if (!toolsMenu.hidden) {
              document.addEventListener('mousedown', onDocDown, true);
              var firstBtn = toolsMenu.querySelector('button');
              if (firstBtn) firstBtn.focus();
            }
          } else if (nav === 'settings') {
            J.Settings.open();
          }
        });
      });

      /* ---- aux buttons ---- */
      var shareBtn = U.byId('navScreenShare');
      if (shareBtn) {
        shareBtn.addEventListener('click', function () {
          J.Bridge.send(J.Bridge.EVENTS.SCREEN_SHARE, { requested: true, source: 'ui' });
          J.Toast.show('Choose a screen or window in the browser permission dialog. Capture is local; no vision engine is connected in this build.', 'warn');
        });
      }
      var backupBtn = U.byId('navBackup');
      if (backupBtn) {
        backupBtn.addEventListener('click', function () {
          hostNoticeDialog(
            'Backup — host integration required',
            'Download a local backup of your JARVIS UI tasks, website shortcuts, notes, and preferences. This does not back up the entire application or Git repository.',
            J.Bridge.EVENTS.BACKUP_REQUEST,
            { scope: 'ui-data', source: 'ui' }
          );
        });
      }

      /* ---- weather: honest placeholder, live when host pushes data ---- */
      J.Bridge.on(J.Bridge.EVENTS.WEATHER_UPDATE, function (p) {
        if (!p || typeof p !== 'object') return;
        var temp = (typeof p.tempC === 'number' && isFinite(p.tempC)) ? Math.round(p.tempC) : null;
        if (temp === null) return;
        if (weatherText) weatherText.textContent = temp + '\u00B0C';
        if (weatherSub) weatherSub.textContent = String(p.condition || 'Updated').slice(0, 24);
        if (weatherPill) {
          weatherPill.title = 'Live weather via JARVIS host' +
            (p.location ? ' — ' + p.location : '') + '.';
        }
      });
    }
  };
})();
