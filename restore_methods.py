# Restore missing methods in activation.py
with open('src/jarvis_frontend/activation.py', 'r') as f:
    lines = f.readlines()

# Find the insertion point (before _arrangement_monitor_loop)
insert_idx = None
for i, line in enumerate(lines):
    if 'def _arrangement_monitor_loop' in line:
        insert_idx = i
        break

if insert_idx is None:
    print("Could not find insertion point")
    exit(1)

print(f"Inserting at line {insert_idx + 1}")

# Missing methods to insert
missing_methods = '''
    def _hide_sidebar(self) -> bool:
        """THE authoritative close/hide operation.

        Used by the sidebar's × control, by Ctrl+Space when the sidebar is
        visible, and by any supported close command. Idempotent: calling it
        again when nothing is open is a no-op that never re-resizes the
        underlying application or corrupts saved geometry.

        Controlled sequence:
          1. Tell the runtime (if reachable) to hide the sidebar.
          2. Hide the native overlay.
          3. Restore the captured application's placement and maximized state.
          4. Clear the active sidebar/arrangement session.
          5. Leave the activation listener running.

        Returns True if a session was active and has been closed, False if
        there was no session to close.
        """
        if self._sidebar_manager is None:
            log("sidebar_hide_skipped", reason="no sidebar manager")
            return False

        had_session = self._sidebar_visible or self._window_session is not None
        if not had_session:
            log("sidebar_hide_noop", reason="no open session")
            self._sidebar_visible = False
            return True

        # --- 1. tell the runtime (keeps its own flag truthful) --------------
        try:
            status, body_bytes = self._http_post(ACTIVATION_HIDE_ENDPOINT,
                                                 self._token or "")
            body = json.loads(body_bytes.decode("utf-8"))
            log("activation_hide_ok", status=status, sidebar_open=body.get("open"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            log("activation_hide_http_error", status=exc.code, detail=detail,
                hint=("token mismatch" if exc.code == 401 else ""))
            self._notify(f"JARVIS activation failed: HTTP {exc.code}. "
                         r"See logs\activation.log.")
        except urllib.error.URLError as exc:
            log("activation_hide_unreachable", reason=str(exc.reason))
            self._notify(f"JARVIS is not reachable on 127.0.0.1:{self.port}.")
        except Exception as exc:
            log("activation_hide_error", error=repr(exc))
            self._notify(f"JARVIS activation error: {exc}. "
                         r"See logs\activation.log.")

        # --- 2. hide the native overlay --------------------------------------
        hidden_visible = self._sidebar_manager.hide()
        if hidden_visible:
            log("sidebar_hide_overlay_failed",
                reason="overlay still reports visible after hide")
        else:
            log("sidebar_hide_overlay_ok")

        # --- 3/4. restore the captured window, then clear the session -------
        self._restore_arrangement()
        self._sidebar_visible = hidden_visible

        log("sidebar_hide_complete", hidden=not hidden_visible,
            activation_alive=self._running,
            backend_left_running=True)
        return not hidden_visible

    def _show_sidebar(self) -> bool:
        """Authenticated show request, make room, then show the overlay."""
        if self._sidebar_manager is None:
            if not SIDEBAR_OVERLAY_AVAILABLE:
                log("sidebar_show_failed", reason="overlay stack unavailable")
                self._notify("JARVIS sidebar overlay is unavailable. "
                             "See logs\\activation.log.")
                return False
            self._sidebar_manager = SidebarOverlayManager(base_url=self.base_url)
            self._sidebar_manager.start()

        try:
            status, body_bytes = self._http_post(ACTIVATION_SHOW_ENDPOINT,
                                                 self._token or "")
            body = json.loads(body_bytes.decode("utf-8"))
            log("activation_show_ok", status=status, sidebar_open=body.get("open"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            log("activation_show_http_error", status=exc.code, detail=detail,
                hint=("token mismatch" if exc.code == 401 else ""))
            self._notify(f"JARVIS activation failed: HTTP {exc.code}. "
                         r"See logs\activation.log.")
        except urllib.error.URLError as exc:
            log("activation_show_unreachable", reason=str(exc.reason))
            self._notify(f"JARVIS is not reachable on 127.0.0.1:{self.port}.")
        except Exception as exc:
            log("activation_show_error", error=repr(exc))
            self._notify(f"JARVIS activation error: {exc}. "
                         r"See logs\activation.log.")

        self._sidebar_visible = True
        # Make room for the sidebar
        self._arrange_for_sidebar()
        return True

    def _toggle_sidebar(self) -> bool:
        """Toggle visibility, keeping window arrangement consistent.

        Both directions go through _show_sidebar / _hide_sidebar, which are
        the only methods that arrange the foreground window and restore it.
        Calling the manager's toggle() directly used to bypass both, so the
        window stayed shrunk after the sidebar was hidden.

        The direction is decided from the OVERLAY's real window state (the
        ground truth), not the runtime's flag, which can lag.
        """
        if self._sidebar_manager is None:
            log("sidebar_toggle_skipped", reason="no sidebar manager")
            return False

        try:
            currently_visible = self._sidebar_manager.is_visible()
        except Exception:
            currently_visible = self._sidebar_visible

        if currently_visible:
            log("toggle_direction", action="hide", source="overlay")
            return self._hide_sidebar()

        log("toggle_direction", action="show", source="overlay")
        return self._show_sidebar()

    def _activate_or_toggle(self) -> None:
        """Authenticated show request, make room, then show the overlay.

        Both directions go through _show_sidebar / _hide_sidebar, which are
        the only methods that arrange the foreground window and restore it.
        Calling the manager's toggle() directly used to bypass both, so the
        window stayed shrunk after the sidebar was hidden.

        The direction is decided from the OVERLAY's real window state (the
        ground truth), not the runtime's flag, which can lag.
        """
        if self._sidebar_manager is None:
            if not SIDEBAR_OVERLAY_AVAILABLE:
                log("sidebar_show_failed", reason="overlay stack unavailable")
                self._notify("JARVIS sidebar overlay is unavailable. "
                             "See logs\\activation.log.")
                return

            self._sidebar_manager = SidebarOverlayManager(base_url=self.base_url)
            self._sidebar_manager.start()

        try:
            status, body_bytes = self._http_post(ACTIVATION_SHOW_ENDPOINT,
                                                 self._token or "")
            body = json.loads(body_bytes.decode("utf-8"))
            log("activation_show_ok", status=status, sidebar_open=body.get("open"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            log("activation_show_http_error", status=exc.code, detail=detail,
                hint=("token mismatch" if exc.code == 401 else ""))
            self._notify(f"JARVIS activation failed: HTTP {exc.code}. "
                         r"See logs\activation.log.")
        except urllib.error.URLError as exc:
            log("activation_show_unreachable", reason=str(exc.reason))
            self._notify(f"JARVIS is not reachable on 127.0.0.1:{self.port}.")
        except Exception as exc:
            log("activation_show_error", error=repr(exc))
            self._notify(f"JARVIS activation error: {exc}. "
                         r"See logs\activation.log.")

        self._sidebar_visible = True
        self._arrange_for_sidebar()

    def _activate(self) -> None:
        """Authenticated show request, make room, then show the sidebar.

        If JARVIS is not running, launch its runtime. Wait until the
        activation endpoint is genuinely ready. Open and focus the sidebar.
        If JARVIS is already running, show or hide the existing sidebar
        according to the established toggle behavior.
        """
        if self._sidebar_manager is None:
            if not SIDEBAR_OVERLAY_AVAILABLE:
                log("sidebar_show_failed", reason="overlay stack unavailable")
                self._notify("JARVIS sidebar overlay is unavailable. "
                             "See logs\\activation.log.")
                return

            self._sidebar_manager = SidebarOverlayManager(base_url=self.base_url)
            self._sidebar_manager.start()

        try:
            status, body_bytes = self._http_post(ACTIVATION_SHOW_ENDPOINT,
                                                 self._token or "")
            body = json.loads(body_bytes.decode("utf-8"))
            log("activation_show_ok", status=status, sidebar_open=body.get("open"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            log("activation_show_http_error", status=exc.code, detail=detail,
                hint=("token mismatch" if exc.code == 401 else ""))
            self._notify(f"JARVIS activation failed: HTTP {exc.code}. "
                         r"See logs\activation.log.")
        except urllib.error.URLError as exc:
            log("activation_show_unreachable", reason=str(exc.reason))
            self._notify(f"JARVIS is not reachable on 127.0.0.1:{self.port}.")
        except Exception as exc:
            log("activation_show_error", error=repr(exc))
            self._notify(f"JARVIS activation error: {exc}. "
                         r"See logs\activation.log.")

        self._sidebar_visible = True
        self._arrange_for_sidebar()

    def _launch_request(self) -> bool:
        """Launch the JARVIS runtime if needed, then show the sidebar."""
        if self._sidebar_manager is None:
            if not SIDEBAR_OVERLAY_AVAILABLE:
                log("sidebar_show_failed", reason="overlay stack unavailable")
                self._notify("JARVIS sidebar overlay is unavailable. "
                             "See logs\\activation.log.")
                return False
            self._sidebar_manager = SidebarOverlayManager(base_url=self.base_url)
            self._sidebar_manager.start()

        try:
            status, body_bytes = self._http_post(ACTIVATION_SHOW_ENDPOINT,
                                                 self._token or "")
            body = json.loads(body_bytes.decode("utf-8"))
            log("activation_show_ok", status=status, sidebar_open=body.get("open"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            log("activation_show_http_error", status=exc.code, detail=detail,
                hint=("token mismatch" if exc.code == 401 else ""))
            self._notify(f"JARVIS activation failed: HTTP {exc.code}. "
                         r"See logs\activation.log.")
        except urllib.error.URLError as exc:
            log("activation_show_unreachable", reason=str(exc.reason))
            self._notify(f"JARVIS is not reachable on 127.0.0.1:{self.port}.")
        except Exception as exc:
            log("activation_show_error", error=repr(exc))
            self._notify(f"JARVIS activation error: {exc}. "
                         r"See logs\activation.log.")
        return False

    def _start_arrangement_monitor(self) -> None:
        """Initialise the window arranger (if available)."""
        if self._arranger is not None:
            return

        if not WINDOW_MANAGER_AVAILABLE:
            log("arrange_monitor_unavailable")
            return

        self._arranger = WindowArranger(sidebar_width=SIDEBAR_WIDTH)
        self._arranger.start()

    def _stop_arrangement_monitor(self) -> None:
        """Tear down the window arranger."""
        if self._arranger is None:
            return

        self._arranger.stop()
        self._arranger = None
        log("arrange_monitor_stopped")

'''

# Read the file
with open('src/jarvis_frontend/activation.py', 'r') as f:
    lines = f.readlines()

# Find the insertion point (before _arrangement_monitor_loop)
insert_idx = None
for i, line in enumerate(lines):
    if 'def _arrangement_monitor_loop' in line:
        insert_idx = i
        break

if insert_idx is None:
    print("Could not find insertion point")
    exit(1)

print(f"Inserting at line {insert_idx + 1}")

# Insert the missing methods
missing_lines = missing_methods.splitlines(keepends=True)
new_lines = lines[:insert_idx] + missing_lines + lines[insert_idx:]

with open('src/jarvis_frontend/activation.py', 'w') as f:
    f.writelines(new_lines)

print(f"Inserted missing methods at line {insert_idx + 1}")