/* ==========================================================================
   J.A.R.V.I.S. Normal Mode — news.js
   News & Insights panel. In standalone mode this panel shows clearly
   labelled SAMPLE content. Real headlines arrive from the JARVIS host via
   jarvis:news:update (documented in INTEGRATION.md). Empty, filtered,
   error and hidden states are all handled honestly — nothing pretends to
   be live or verified.
   ========================================================================== */
(function () {
  'use strict';

  var J = window.JARVIS;
  var U = J.utils;

  var listEl, badgeEl, sourceSel, refreshBtn, viewAllBtn;

  var DEMO_ITEMS = [
    {
      id: 'demo-1', tag: 'Tech', thumb: 't-tech', icon: 'i-spark',
      headline: 'New AI model achieves major breakthrough in scientific research',
      publisher: 'Tech News', time: '2 hours ago',
      summary: 'Sample content: a demonstration headline showing how research stories will appear once a news provider is connected. This text is fictional and is not a verified report.'
    },
    {
      id: 'demo-2', tag: 'Science', thumb: 't-science', icon: 'i-bolt',
      headline: "India's space mission enters next phase",
      publisher: 'Science Daily', time: '4 hours ago',
      summary: 'Sample content: a demonstration headline for space and science coverage. No live feed is connected in standalone mode.'
    },
    {
      id: 'demo-3', tag: 'Markets', thumb: 't-business', icon: 'i-activity',
      headline: 'Global markets show positive growth',
      publisher: 'Business Today', time: '6 hours ago',
      summary: 'Sample content: a demonstration headline for market coverage. Nothing here reflects real market data or advice.'
    },
    {
      id: 'demo-4', tag: 'AI', thumb: 't-ai', icon: 'i-brain',
      headline: 'Latest developments in AI and robotics',
      publisher: 'AI World', time: '8 hours ago',
      summary: 'Sample content: a demonstration headline for AI and robotics coverage. Replace it with a real provider via the integration bridge.'
    }
  ];

  var items = [];
  var source = 'sample'; /* 'sample' | 'live' */

  function normalizeItems(raw) {
    if (!Array.isArray(raw)) return [];
    return raw.map(function (it, i) {
      if (!it || typeof it !== 'object') return null;
      var h = String(it.headline || it.title || '').trim();
      if (!h) return null;
      var url = typeof it.url === 'string' ? it.url : '';
      var validUrl = null;
      if (url) {
        try {
          var parsed = new URL(url);
          if (parsed.protocol === 'http:' || parsed.protocol === 'https:') validUrl = parsed.href;
        } catch (e) { validUrl = null; }
      }
      return {
        id: String(it.id || 'host-' + i),
        headline: h.slice(0, 220),
        publisher: String(it.publisher || it.source || 'News').slice(0, 40),
        time: String(it.time || '').slice(0, 30),
        tag: String(it.tag || '').slice(0, 20),
        url: validUrl,
        summary: typeof it.summary === 'string' ? it.summary.slice(0, 1200) : ''
      };
    }).filter(Boolean);
  }

  function thumbClass(item) {
    var t = (item.tag || '').toLowerCase();
    if (t.indexOf('tech') !== -1) return 't-tech';
    if (t.indexOf('sci') !== -1) return 't-science';
    if (t.indexOf('bus') !== -1 || t.indexOf('market') !== -1) return 't-business';
    if (t.indexOf('ai') !== -1) return 't-ai';
    return 't-tech';
  }

  function thumbIcon(item) {
    var c = thumbClass(item);
    if (c === 't-science') return 'i-bolt';
    if (c === 't-business') return 'i-activity';
    if (c === 't-ai') return 'i-brain';
    return 'i-spark';
  }

  J.News = {
    init: function () {
      listEl = U.byId('newsList');
      badgeEl = U.byId('newsBadge');
      sourceSel = U.byId('newsSource');
      refreshBtn = U.byId('newsRefresh');
      viewAllBtn = U.byId('newsViewAll');

      items = DEMO_ITEMS.slice();

      var self = this;
      if (sourceSel) sourceSel.addEventListener('change', function () { self.render(); });
      if (refreshBtn) {
        refreshBtn.addEventListener('click', function () {
          /* No fake loading spinners: standalone re-render is instant. */
          self.render();
          J.Toast.show(source === 'live'
            ? 'News refreshed from the JARVIS host provider.'
            : 'Sample news re-rendered. Connect a provider for live headlines.', 'info');
        });
      }
      if (viewAllBtn) viewAllBtn.addEventListener('click', function () { self.viewAll(); });

      listEl.addEventListener('click', function (e) {
        var open = e.target.closest('[data-news-open]');
        if (open) {
          self.openItem(open.dataset.newsOpen);
          return;
        }
        var ext = e.target.closest('[data-news-url]');
        if (ext) {
          J.Bridge.send(J.Bridge.EVENTS.URL_OPEN, { url: ext.dataset.newsUrl, label: 'News source', source: 'news-panel' });
        }
      });

      J.Bridge.on(J.Bridge.EVENTS.NEWS_UPDATE, function (payload) {
        var incoming = payload && payload.items;
        var list = normalizeItems(incoming);
        if (!list.length) {
          console.warn('[jarvis news] rejected empty/invalid news payload');
          return;
        }
        items = list;
        source = 'live';
        if (sourceSel) {
          /* Rebuild filter options from live publishers. */
          sourceSel.innerHTML = '';
          sourceSel.appendChild(U.el('option', { value: 'all', text: 'All sources' }));
          var pubs = [];
          list.forEach(function (it) {
            if (pubs.indexOf(it.publisher) === -1) pubs.push(it.publisher);
          });
          pubs.slice(0, 8).forEach(function (p) {
            sourceSel.appendChild(U.el('option', { value: p, text: p }));
          });
        }
        self.render();
        J.Toast.show('Live headlines received from the JARVIS host.', 'success');
      });

      J.bus.on('settings:changed', function (e) {
        if (e.key === 'sampleNews' && source === 'sample') self.render();
      });

      this.render();
    },

    setProviderError: function (message) {
      /* Host adapters may report a failed provider fetch; render honestly. */
      source = 'error';
      if (badgeEl) {
        badgeEl.textContent = 'Provider error';
        badgeEl.className = 'badge badge-demo';
        badgeEl.title = 'The connected news provider failed. Showing no headlines.';
      }
      listEl.innerHTML = '';
      listEl.appendChild(U.el('p', {
        class: 'task-empty',
        text: 'News provider error: ' + (message || 'the provider could not be reached.') +
          ' Sample content is hidden until a refresh succeeds.'
      }));
    },

    render: function () {
      if (!listEl) return;

      if (source === 'sample' && !J.Settings.values.sampleNews) {
        badgeEl.textContent = 'Hidden';
        badgeEl.className = 'badge badge-standalone';
        badgeEl.title = 'Sample news is disabled in Settings.';
        listEl.innerHTML = '';
        listEl.appendChild(U.el('p', {
          class: 'task-empty',
          text: 'Sample news is turned off in Settings. Connect a live provider or re-enable it.'
        }));
        return;
      }

      if (badgeEl) {
        if (source === 'live') {
          badgeEl.textContent = 'Live';
          badgeEl.className = 'badge badge-live';
          badgeEl.title = 'Headlines delivered by the JARVIS host news provider.';
        } else {
          badgeEl.textContent = 'Sample';
          badgeEl.className = 'badge badge-sample';
          badgeEl.title = 'Demonstration content — these are not live or verified headlines.';
        }
      }

      var filter = sourceSel ? sourceSel.value : 'all';
      var rows = filter === 'all' ? items : items.filter(function (it) { return it.publisher === filter; });

      listEl.innerHTML = '';
      if (!rows.length) {
        listEl.appendChild(U.el('p', {
          class: 'task-empty',
          text: 'No headlines for this source. Try "All sources" or refresh.'
        }));
        return;
      }

      rows.slice(0, 6).forEach(function (it) {
        var main = U.el('div', { class: 'news-main' });
        var headlineBtn = U.el('button', {
          class: 'news-headline', type: 'button',
          'data-news-open': it.id, text: it.headline
        });
        main.appendChild(headlineBtn);
        main.appendChild(U.el('p', { class: 'news-meta' },
          U.el('b', { text: it.publisher }),
          document.createTextNode(it.time ? '  \u00B7  ' + it.time : '')
        ));

        var thumb = U.el('span', { class: 'news-thumb ' + thumbClass(it), 'aria-hidden': 'true' });
        thumb.innerHTML = '<svg class="icon"><use href="#' + thumbIcon(it) + '"></use></svg>';

        var li = U.el('div', { class: 'news-item' }, thumb, main);

        if (it.url) {
          li.appendChild(U.el('button', {
            class: 'icon-act news-ext', type: 'button', 'data-news-url': it.url,
            'aria-label': 'Open source article in a new tab', title: 'Open source',
            html: '<svg class="icon"><use href="#i-ext"></use></svg>'
          }));
        } else {
          li.appendChild(U.el('span', {
            class: 'icon-act news-ext', title: 'Demo item — no external link',
            html: '<svg class="icon"><use href="#i-ext"></use></svg>'
          }));
        }
        listEl.appendChild(li);
      });
    },

    openItem: function (id) {
      var it = items.find(function (x) { return x.id === id; });
      if (!it) return;
      var isSample = it.id.indexOf('demo-') === 0;
      var body = U.el('div');
      body.appendChild(U.el('p', {
        class: 'lead',
        text: it.headline
      }));
      body.appendChild(U.el('p', {
        class: 'fineprint',
        text: it.publisher + (it.time ? '  \u00B7  ' + it.time : '') + (it.tag ? '  \u00B7  ' + it.tag : '')
      }));
      body.appendChild(U.el('p', {
        style: 'margin-top:10px;font-size:12.5px;line-height:1.55;color:var(--text);',
        text: it.summary || 'No summary was provided for this headline.'
      }));
      body.appendChild(U.el('p', {
        class: 'fineprint',
        text: isSample
          ? 'This is labelled sample content for demonstration. It is not a live or verified report.'
          : 'Delivered by the JARVIS host news provider. Verify at the source before relying on it.'
      }));
      var actions = U.el('div', { class: 'modal-actions' });
      if (it.url) {
        actions.appendChild(U.el('button', {
          class: 'btn btn-primary', type: 'button', text: 'Open source',
          onclick: function () {
            J.Bridge.send(J.Bridge.EVENTS.URL_OPEN, { url: it.url, label: it.publisher || 'News source', source: 'news-panel' });
            J.Dialogs.close();
          }
        }));
      }
      actions.appendChild(U.el('button', {
        class: 'btn btn-ghost', type: 'button', text: 'Close',
        onclick: function () { J.Dialogs.close(); }
      }));
      body.appendChild(actions);
      J.Dialogs.open({ title: 'News', content: body });
    },

    viewAll: function () {
      var body = U.el('div');
      body.appendChild(U.el('p', {
        class: 'lead',
        text: source === 'live'
          ? 'All headlines currently held by the UI:'
          : 'All sample headlines. These are demonstration items, not live news.'
      }));
      var list = U.el('ul');
      items.forEach(function (it) {
        var btn = U.el('button', {
          class: 'news-headline', type: 'button', 'data-news-open': it.id, text: it.headline
        });
        list.appendChild(U.el('li', { style: 'margin-bottom:10px;' },
          btn,
          U.el('p', { class: 'news-meta' },
            U.el('b', { text: it.publisher }),
            document.createTextNode(it.time ? '  \u00B7  ' + it.time : ''))
        ));
      });
      body.appendChild(list);
      body.addEventListener('click', function (e) {
        var open = e.target.closest('[data-news-open]');
        if (open) {
          J.Dialogs.close();
          this.openItem(open.dataset.newsOpen);
        }
      }.bind(this));
      J.Dialogs.open({ title: 'News & Insights', content: body });
    }
  };

  /* exposed for the test harness */
  J.News._normalizeItems = normalizeItems;
})();
