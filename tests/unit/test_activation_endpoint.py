"""Unit tests for the /api/activation/toggle endpoint and token security."""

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

from jarvis_frontend.server import start_server
from tests.integration._server_teardown import shutdown_server


def _start(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    monkeypatch.setattr(rt, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    monkeypatch.setattr(rt, "ACTIVATION_TOKEN_FILE", tmp_path / "activation_token.json")
    monkeypatch.setattr(rt, "ACTIVATION_API_FILE", tmp_path / "activation_api.json")
    server, runtime, url = start_server(runtime=rt.JarvisRuntime(), host="127.0.0.1", port=0)
    base = f"http://127.0.0.1:{server.server_port}"
    return server, runtime, base


def _post(base, endpoint, payload=None, token=None):
    """POST to the test server, retrying transient socket errors.

    These tests start one runtime + server per case, so the race is
    harness-side (Windows can abort a connection while a previous test's
    server is being torn down). ``HTTPError`` is a real result and is never
    retried, so assertions on 401/200 keep their meaning.
    """
    for attempt in range(5):
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["X-JARVIS-Activation-Token"] = token
        data = json.dumps(payload or {}).encode("utf-8")
        req = urllib.request.Request(base + endpoint, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)
        except (ConnectionAbortedError, ConnectionResetError, TimeoutError):
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))
    return None


def _get(base, endpoint):
    try:
        with urllib.request.urlopen(base + endpoint, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_activation_toggle_with_valid_token(tmp_path, monkeypatch):
    server, runtime, base = _start(tmp_path, monkeypatch)
    try:
        initial = runtime.sidebar_open
        status, out = _post(base, "/api/activation/toggle", {}, runtime.activation_token)
        assert status == 200
        assert out["ok"] is True
        assert out["open"] is (not initial)
        assert runtime.sidebar_open is (not initial)

        status, out = _post(base, "/api/activation/toggle", {}, runtime.activation_token)
        assert status == 200
        assert out["open"] is initial
    finally:
        runtime.stop()
        shutdown_server(server)


def test_activation_toggle_rejects_missing_token(tmp_path, monkeypatch):
    server, runtime, base = _start(tmp_path, monkeypatch)
    try:
        status, out = _post(base, "/api/activation/toggle", {}, None)
        assert status == 401
        assert out["ok"] is False
    finally:
        runtime.stop()
        shutdown_server(server)


def test_activation_toggle_rejects_wrong_token(tmp_path, monkeypatch):
    server, runtime, base = _start(tmp_path, monkeypatch)
    try:
        status, out = _post(base, "/api/activation/toggle", {}, "not-the-token")
        assert status == 401
    finally:
        runtime.stop()
        shutdown_server(server)


def test_activation_toggle_wakes_from_standby(tmp_path, monkeypatch):
    server, runtime, base = _start(tmp_path, monkeypatch)
    try:
        runtime.standby = True
        status, out = _post(base, "/api/activation/toggle", {}, runtime.activation_token)
        assert status == 200
        assert out["open"] is True
        assert runtime.standby is False
    finally:
        runtime.stop()
        shutdown_server(server)


def test_static_files_are_served(tmp_path, monkeypatch):
    server, runtime, base = _start(tmp_path, monkeypatch)
    try:
        status, out = _get(base, "/api/state")
        assert status == 200
        assert out["capabilities"]["frontend"] is True

        with urllib.request.urlopen(base + "/scripts/state.js", timeout=5) as r:
            body = r.read().decode("utf-8")
            assert "JARVIS_SIDEBAR_STATE" in body
            assert r.headers.get("Content-Type", "").startswith("application/javascript")

        with urllib.request.urlopen(base + "/styles/sidebar.css", timeout=5) as r:
            body = r.read().decode("utf-8")
            assert ".jvs" in body
            assert r.headers.get("Content-Type", "").startswith("text/css")
    finally:
        runtime.stop()
        shutdown_server(server)


def test_path_traversal_is_rejected(tmp_path, monkeypatch):
    server, runtime, base = _start(tmp_path, monkeypatch)
    try:
        status, out = _get(base, "/../jarvis_core/security.py")
        assert status in (400, 403, 404)
    finally:
        runtime.stop()
        shutdown_server(server)


def test_unknown_static_path_is_404(tmp_path, monkeypatch):
    server, runtime, base = _start(tmp_path, monkeypatch)
    try:
        status, out = _get(base, "/scripts/not-a-real-file.js")
        assert status == 404
    finally:
        runtime.stop()
        shutdown_server(server)