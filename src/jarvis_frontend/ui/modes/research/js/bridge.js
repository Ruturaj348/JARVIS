/* ==========================================================================
   J.A.R.V.I.S. - Deep Research Mode UI
   bridge.js - INTEGRATION LAYER.

   JarvisBridge is the single seam between this UI and whatever research
   runtime hosts it (demo transport today, the real JARVIS runtime later).

     UI actions  ->  JarvisBridge.send(type, payload)   ->  transport
     Runtime     ->  JarvisBridge.emit(type, payload)   ->  UI state

   The transport is pluggable:
     - Default: JDR_DemoTransport (scripted local demonstration).
     - Real:    set a custom transport with a handle(type, payload) method
                and push runtime events via window.JarvisBridge.emit(...).

   Full event contract, payload schemas and WebView2/HTTP examples are in
   INTEGRATION.md. A rolling event log (window.JarvisBridge.getLog()) is
   kept for debugging.
   ========================================================================== */
(function () {
  'use strict';

  var LOG_LIMIT = 400;

  function JarvisBridge() {
    this.transport = null;
    this._emitter = new (window.JDR.Emitter)();
    this._log = [];
  }

  /** Register a transport. Must expose handle(type, payload). */
  JarvisBridge.prototype.setTransport = function (transport) {
    this.transport = transport;
    if (transport && typeof transport.attach === 'function') {
      transport.attach(this);
    }
    this._pushLog('bridge:transport', { name: transport && transport.constructor ? transport.constructor.name : String(transport) });
  };

  /**
   * UI -> runtime command. Types are the "ui:*" events documented in
   * INTEGRATION.md. Returns false when no transport is attached.
   */
  JarvisBridge.prototype.send = function (type, payload) {
    this._pushLog(type, payload, 'out');
    if (!this.transport || typeof this.transport.handle !== 'function') {
      if (window.console && console.warn) console.warn('[JarvisBridge] no transport attached; dropping', type);
      return false;
    }
    try {
      this.transport.handle(type, payload || {});
      return true;
    } catch (err) {
      if (window.console && console.error) console.error('[JarvisBridge] transport.handle failed for ' + type, err);
      return false;
    }
  };

  /**
   * runtime -> UI event. The host (or demo transport) calls this on the
   * singleton: window.JarvisBridge.emit('stage:update', {...}).
   */
  JarvisBridge.prototype.emit = function (type, payload) {
    this._pushLog(type, payload, 'in');
    this._emitter.emit(type, payload);
    this._emitter.emit('*', { type: type, payload: payload });
  };

  /** Subscribe to runtime events. Use type '*' to observe everything. */
  JarvisBridge.prototype.on = function (type, fn) { this._emitter.on(type, fn); };
  JarvisBridge.prototype.off = function (type, fn) { this._emitter.off(type, fn); };

  JarvisBridge.prototype.getLog = function () { return this._log.slice(); };
  JarvisBridge.prototype.clearLog = function () { this._log = []; };

  JarvisBridge.prototype._pushLog = function (type, payload, dir) {
    this._log.push({ t: Date.now(), dir: dir || '-', type: type, payload: payload });
    if (this._log.length > LOG_LIMIT) this._log.splice(0, this._log.length - LOG_LIMIT);
  };

  window.JarvisBridge = new JarvisBridge();
})();
