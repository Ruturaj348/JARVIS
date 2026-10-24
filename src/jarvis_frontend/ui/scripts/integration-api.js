/* JARVIS Sidebar — integration-api.js
   Public host contract: window.JARVIS_SIDEBAR
   - Buffers calls made BEFORE init() and replays them after.
   - Idempotent init() (no duplicate sidebars).
   Load last: state.js -> sidebar.js -> integration-api.js */
(function (global) {
  'use strict';

  var CORE = global.JARVIS_SIDEBAR_CORE;
  if (!CORE) {
    console.error('[JARVIS_SIDEBAR] integration-api.js requires sidebar.js to be loaded first.');
    return;
  }

  var core = null;          // set after init()
  var queue = [];           // buffered [methodName, args]

  var DEFERRED = [
    'open', 'close', 'toggle', 'minimize', 'restore', 'setActiveTab',
    'addMessage', 'updateMessage', 'setMessages', 'clearConversation',
    'beginAssistantTurn', 'endAssistantTurn',
    'setMicrophoneState', 'setMicrophoneVisible', 'setStatus',
    'setTasks', 'upsertTask', 'clearTasks',
    'setMemories', 'clearMemories', 'setQuickActions',
    'notify', 'dismissNotification', 'focusInput'
  ];

  var SUBSCRIPTIONS = [
    'onMessageSubmit', 'onCancelRequest', 'onMicrophoneToggle',
    'onQuickAction', 'onTabChange', 'onPinChange', 'onMinimizeChange',
    'onOpen', 'onClose'
  ];

  var api = { version: CORE.version };

  api.init = function (options) {
    if (core) {
      console.warn('[JARVIS_SIDEBAR] init(): already initialized — ignoring duplicate call.');
      return api;
    }
    CORE.init(options || {});
    core = CORE;
    while (queue.length) {
      var item = queue.shift();
      var token = item[2] || null;
      if (token && token.cancelled) continue;
      try {
        var result = CORE[item[0]].apply(CORE, item[1]);
        if (token) token.unsubscribe = result;
      } catch (e) {
        console.error('[JARVIS_SIDEBAR] buffered call failed (' + item[0] + '):', e);
      }
    }
    return api;
  };

  api.isReady = function () { return !!core; };

  api.destroy = function () {
    queue.length = 0;
    if (core) { var r = CORE.destroy(); core = null; return r; }
  };

  DEFERRED.forEach(function (name) {
    api[name] = function () {
      if (!core) { queue.push([name, Array.prototype.slice.call(arguments)]); return; }
      return CORE[name].apply(CORE, arguments);
    };
  });

  SUBSCRIPTIONS.forEach(function (name) {
    api[name] = function (fn) {
      if (typeof fn !== 'function') {
        throw new TypeError('[JARVIS_SIDEBAR] ' + name + ' expects a function');
      }
      if (!core) {
        var token = { cancelled: false, unsubscribe: null };
        var entry = [name, [fn], token];
        queue.push(entry);
        return function () {
          token.cancelled = true;
          var i = queue.indexOf(entry);
          if (i > -1) queue.splice(i, 1);
          if (typeof token.unsubscribe === 'function') {
            token.unsubscribe();
            token.unsubscribe = null;
          }
        };
      }
      return CORE[name].call(CORE, fn);
    };
  });

  /* immediate queries */
  api.isOpen = function () { return core ? CORE.isOpen() : false; };
  api.isMinimized = function () { return core ? CORE.isMinimized() : false; };
  api.isBusy = function () { return core ? CORE.isBusy() : false; };
  api.getActiveTab = function () { return core ? CORE.getActiveTab() : 'chat'; };

  global.JARVIS_SIDEBAR = api;
})(window);