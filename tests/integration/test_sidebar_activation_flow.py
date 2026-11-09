"""Integration tests: activation component -> HTTP runtime -> sidebar state.

Hermetic coverage: a real ThreadingHTTPServer is started on loopback, the
activation endpoint is driven exactly as the resident component does, and
the runtime state is asserted. No real hotkey is registered and no OS
window is created; that is a manual Windows verification.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pytest

import jarvis_frontend.runtime as rt
from jarvis_frontend.server import start_server

# Transient connection failures caused by the shared test server's
# connection teardown, not by the runtime under test.
_TRANSIENT = (ConnectionAbortedError, ConnectionResetError, TimeoutError)


def _retrying(fn):
    """Retry a local HTTP call on transient socket errors."""
    for attempt in range(5):
        try:
            return fn()
        except _TRANSIENT:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))
    return None


def _shutdown_server(srv) -> None:
    """Stop the test server without aborting in-flight client connections.

    ``daemon_threads=True`` abandons handler threads at ``server_close()``,
    which closes a connection mid-response and surfaces to the client as
    WinError 10053. Draining briefly lets the in-flight replies flush.
    """
    srv.shutdown()
    time.sleep(0.1)
    srv.server_close()


@pytest.fixture()
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    monkeypatch.setattr(rt, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    monkeypatch.setattr(rt, "ACTIVATION_TOKEN_FILE", tmp_path / "activation_token.json")
    # Hermetic: never let a test forward to a real resident activation
    # component through the shared data dir.
    monkeypatch.setattr(rt, "ACTIVATION_API_FILE", tmp_path / "activation_api.json")
    srv, runtime, _ = start_server(runtime=rt.JarvisRuntime(), host="127.0.0.1", port=0)
    yield srv, runtime, f"http://127.0.0.1:{srv.server_port}"
    try:
        runtime.stop()
    finally:
        _shutdown_server(srv)


def _toggle(base, token):
    def _once():
        req = urllib.request.Request(
            base + "/api/activation/toggle",
            data=b"{}",
            headers={"Content-Type": "application/json",
                     "X-JARVIS-Activation-Token": token},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    # Retry transient socket errors only; HTTPError is a real assertion.
    for attempt in range(5):
        try:
            return _once()
        except _TRANSIENT:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))
    return None


def _state(base):
    return json.load(_retrying(
        lambda: urllib.request.urlopen(base + "/api/state", timeout=5)))


def test_full_toggle_cycle(server):
    """Ctrl+Space semantics: open when closed, hide when open."""
    srv, runtime, base = server
    assert runtime.sidebar_open is False

    status, out = _toggle(base, runtime.activation_token)
    assert status == 200 and out["open"] is True
    assert _state(base)["sidebarOpen"] is True

    status, out = _toggle(base, runtime.activation_token)
    assert status == 200 and out["open"] is False
    assert _state(base)["sidebarOpen"] is False


def test_repeated_toggles_stay_consistent(server):
    """Many rapid presses must not desynchronize backend state."""
    srv, runtime, base = server
    expected = runtime.sidebar_open
    for _ in range(25):
        expected = not expected
        status, out = _toggle(base, runtime.activation_token)
        assert status == 200
        assert out["open"] is expected
        assert runtime.sidebar_open is expected
    assert _state(base)["sidebarOpen"] is expected


def test_sidebar_state_event_is_published(server):
    """Every toggle publishes SIDEBAR_STATE with the new value."""
    srv, runtime, base = server
    seen = []
    runtime.bus.subscribe("SIDEBAR_STATE", lambda e: seen.append(e.payload))
    _toggle(base, runtime.activation_token)
    _toggle(base, runtime.activation_token)
    assert seen == [{"open": True}, {"open": False}]


def test_toggle_wakes_from_standby(server):
    """Scenario B: hidden/sleeping JARVIS wakes and shows the sidebar."""
    srv, runtime, base = server
    runtime.standby = True
    assert _state(base)["standby"] is True

    status, out = _toggle(base, runtime.activation_token)
    assert status == 200
    assert out["open"] is True
    assert runtime.standby is False
    snap = _state(base)
    assert snap["sidebarOpen"] is True and snap["standby"] is False


def test_sidebar_open_close_from_ui_action(server):
    """The UI's sidebar action must agree with the activation endpoint."""
    srv, runtime, base = server
    req = urllib.request.Request(
        base + "/api/action",
        data=json.dumps({"action": "sidebar", "open": True}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        assert r.status == 200
    assert runtime.sidebar_open is True

    _toggle(base, runtime.activation_token)
    assert runtime.sidebar_open is False


def test_unauthorized_toggle_rejected(server):
    srv, runtime, base = server
    assert _toggle(base, "wrong-token")[0] == 401
    assert _toggle(base, "")[0] == 401
    assert runtime.sidebar_open is False


def test_chat_send_message_returns_honest_payload(server):
    """Chat works end-to-end but never returns a fabricated answer."""
    srv, runtime, base = server
    req = urllib.request.Request(
        base + "/api/action",
        data=json.dumps({"action": "send_message", "text": "hello jarvis"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        body = json.load(r)
    result = body["result"]
    assert result["ok"] is False
    assert result["reason"] == "no_ai_backend"
    assert "not connected" in result["text"].lower()


def test_cancel_turn_action_accepted(server):
    srv, runtime, base = server
    req = urllib.request.Request(
        base + "/api/action",
        data=json.dumps({"action": "cancel_turn"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        assert r.status == 200


def test_health_endpoint_reports_runtime(server):
    srv, runtime, base = server
    with urllib.request.urlopen(base + "/api/health", timeout=5) as r:
        body = json.load(r)
    assert body["status"] in {"HEALTHY", "DEGRADED", "UNKNOWN"}
    assert "core" in body["components"]


def test_state_exposes_sidebar_assets_capabilities(server):
    """The snapshot must expose truthful capabilities for the sidebar."""
    srv, runtime, base = server
    snap = _state(base)
    caps = snap["capabilities"]
    assert caps["frontend"] is True and caps["app_launch"] is True
    assert caps["thinking"] is False
    stt_provider = runtime.voice.get_status().get("providers", {}).get("stt")
    assert caps["speech_to_text"] is (stt_provider == "vosk_stt")
    assert snap["sessionId"]
    assert isinstance(snap["apps"], list) and len(snap["apps"]) > 0