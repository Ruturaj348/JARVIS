from pathlib import Path

import pytest


def test_bookmark_update_persists_validated_url(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt

    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    monkeypatch.setattr(rt, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    monkeypatch.setattr(rt, "ACTIVATION_TOKEN_FILE", tmp_path / "activation_token.json")
    monkeypatch.setattr(rt, "ACTIVATION_API_FILE", tmp_path / "activation_api.json")
    runtime = rt.JarvisRuntime(news_enabled=False)
    try:
        added = runtime.action("bookmark_add", {"name": "Example", "url": "example.com"})
        bookmark_id = added["bookmark"]["id"]
        updated = runtime.action("bookmark_update", {"id": bookmark_id, "name": "Updated", "url": "https://example.org/path"})
        assert updated["bookmark"]["name"] == "Updated"
        assert runtime.snapshot()["bookmarks"][0]["url"] == "https://example.org/path"
        with pytest.raises(ValueError):
            runtime.action("bookmark_update", {"id": bookmark_id, "name": "Bad", "url": "javascript:alert(1)"})
    finally:
        runtime.stop()


def test_open_file_rejects_unsafe_extensions_before_launch(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt

    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    monkeypatch.setattr(rt, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    monkeypatch.setattr(rt, "ACTIVATION_TOKEN_FILE", tmp_path / "activation_token.json")
    monkeypatch.setattr(rt, "ACTIVATION_API_FILE", tmp_path / "activation_api.json")
    runtime = rt.JarvisRuntime(news_enabled=False)
    try:
        unsafe = tmp_path / "danger.ps1"
        unsafe.write_text("Write-Output test", encoding="utf-8")
        with pytest.raises(ValueError, match="not allowed"):
            runtime.action("open_file", {"path": str(unsafe)})
    finally:
        runtime.stop()
