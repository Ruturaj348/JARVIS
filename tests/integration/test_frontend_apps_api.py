from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.server import start_server

from jarvis_frontend.apps import LaunchResult


@pytest.fixture()
def server(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    srv, runtime, url = start_server(port=0)
    yield srv, runtime, url
    runtime.stop()
    srv.shutdown()
    srv.server_close()


def _get(url: str):
    with urlopen(url, timeout=3) as r:
        return r.status, json.load(r)


def _post(url: str, payload: dict):
    req = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=5) as r:
        return r.status, json.load(r)


def test_apps_endpoint(server):
    _srv, _runtime, url = server
    status, data = _get(url.replace("/?demo=0", "/api/apps"))
    assert status == 200
    ids = {a["id"] for a in data["apps"]}
    assert {"notepad", "calculator", "explorer", "chrome"} <= ids


def test_launch_app_flow_via_http(server, monkeypatch):
    _srv, runtime, url = server
    monkeypatch.setattr(runtime.apps, "launch", lambda app_id: LaunchResult(
        True, app_id, label="Notepad", verified_by="pid"))
    status, out = _post(url.replace("/?demo=0", "/api/action"), {"action": "launch_app", "app_id": "notepad"})
    assert status == 200 and out["ok"] is True
    assert out["result"]["ok"] is True and out["result"]["verified_by"] == "pid"


def test_launch_app_failure_via_http(server, monkeypatch):
    _srv, runtime, url = server
    monkeypatch.setattr(runtime.apps, "launch", lambda app_id: LaunchResult(
        False, app_id, label="Notepad", error="verification_failed", detail="Could not verify"))
    status, out = _post(url.replace("/?demo=0", "/api/action"), {"action": "launch_app", "app_id": "notepad"})
    assert status == 200 and out["ok"] is True
    assert out["result"]["ok"] is False


def test_launch_app_missing_id_is_400(server):
    _srv, _runtime, url = server
    base = url.replace("/?demo=0", "/api/action")
    import urllib.error
    with pytest.raises(urllib.error.HTTPError) as ei:
        _post(base, {"action": "launch_app", "app_id": ""})
    assert ei.value.code == 400


def test_unknown_action_is_400(server):
    _srv, _runtime, url = server
    base = url.replace("/?demo=0", "/api/action")
    import urllib.error
    with pytest.raises(urllib.error.HTTPError) as ei:
        _post(base, {"action": "no_such_action"})
    assert ei.value.code == 400


def test_ui_serves_latest_normal_mode_apps_and_search_surface(server):
    _srv, _runtime, url = server
    with urlopen(url, timeout=3) as r:
        html = r.read().decode("utf-8")
        assert r.headers.get("Cache-Control") == "no-cache, no-store, must-revalidate"
    # These assertions describe the uploaded latest Normal Mode UI, not the
    # previous embedded dashboard which used apps-modal/yt-query placeholders.
    assert 'name="jarvis-ui-build" content="2026.11.09-version-0.2.3"' in html
    assert 'data-nav="apps"' in html
    assert 'data-action="open-app"' in html
    assert 'data-action="youtube"' in html
    assert 'id="composerInput"' in html
    assert 'id="composerSend"' in html
    for route in ("/css/base.css", "/css/layout.css", "/js/core.js", "/js/quickActions.js", "/js/host-adapter.js"):
        with urlopen(url.replace("/?demo=0", route), timeout=3) as r:
            assert r.status == 200, route
            assert r.read(128)
