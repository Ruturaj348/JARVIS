from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from urllib.request import Request, urlopen

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.server import start_server


def test_frontend_http_api(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    server, runtime, url = start_server(port=0)
    try:
        with urlopen(url, timeout=3) as r:
            assert r.status == 200
            html = r.read().decode("utf-8")
            assert "J.A.R.V.I.S." in html
            assert 'name="jarvis-ui-build" content="2026.11.09-version-0.2.3"' in html
            assert "Neural Command Centre &middot; Normal Mode" in html
            assert "js/host-adapter.js" in html
            assert "scripts/modes-host.js" in html
            assert r.headers.get("Cache-Control") == "no-cache, no-store, must-revalidate"
        with urlopen(url.replace("/?demo=0", "/api/state"), timeout=3) as r:
            data = json.load(r)
            assert data["lifecycle"] == "RUNNING"
            assert data["activeMode"] == "normal"
        with urlopen(url.replace("/?demo=0", "/api/runtime"), timeout=3) as r:
            runtime_info = json.load(r)
            assert runtime_info["service"] == "jarvis-frontend"
            assert runtime_info["uiBuild"] == "2026.11.09-version-0.2.3"
        with urlopen(url.replace("/?demo=0", "/css/base.css"), timeout=3) as r:
            assert r.status == 200
            assert "Cache-Control" in r.headers
            assert "--bg" in r.read().decode("utf-8")
        with urlopen(url.replace("/?demo=0", "/js/host-adapter.js"), timeout=3) as r:
            assert r.status == 200
            adapter_source = r.read().decode("utf-8")
            assert "global.JarvisHost.send = handleEnvelope" in adapter_source
        with urlopen(url.replace("/?demo=0", "/assets/favicon.svg"), timeout=3) as r:
            assert r.status == 200
        for path, expected in (
            ("/modes/combat/index.html", "Combat Mode"),
            ("/modes/research/index.html", "Deep Research"),
            ("/modes/combat/js/adapter.js", "jarvis-combat-ui"),
            ("/modes/research/js/bridge.js", "JarvisBridge"),
        ):
            with urlopen(url.replace("/?demo=0", path), timeout=3) as r:
                assert r.status == 200
                assert expected in r.read().decode("utf-8")
        req = Request(url.replace("/?demo=0", "/api/action"), data=json.dumps({"action":"send_message", "text":"Combat mode"}).encode(), headers={"Content-Type":"application/json"})
        with urlopen(req, timeout=3) as r:
            out = json.load(r)
            assert out["ok"] is True
            assert out["result"]["modeActivated"] is True
            assert out["state"]["activeMode"] == "combat"
        req = Request(url.replace("/?demo=0", "/api/action"), data=json.dumps({"action":"exit_mode"}).encode(), headers={"Content-Type":"application/json"})
        with urlopen(req, timeout=3) as r:
            out = json.load(r)
            assert out["ok"] is True
            assert out["state"]["activeMode"] == "normal"
        req = Request(url.replace("/?demo=0", "/api/action"), data=json.dumps({"action":"settings","key":"sidebarDefault","value":True}).encode(), headers={"Content-Type":"application/json"})
        with urlopen(req, timeout=3) as r:
            out = json.load(r)
            assert out["ok"] is True
    finally:
        runtime.stop()
        server.shutdown()
        server.server_close()
