"""Integration tests for JARVIS Voice API endpoints (Stage 2.0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

import json
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse
import urllib.request

from jarvis_frontend.runtime import JarvisRuntime
from jarvis_frontend.server import _Handler, start_server


class TestVoiceAPI:
    """Integration tests for voice API endpoints."""
    
    @classmethod
    def setup_class(cls):
        """Start a test-only server with explicit mock providers and mic consent."""
        # Mock providers are explicit in tests; production defaults remain real-only.
        os.environ["JARVIS_VOICE_MOCK"] = "1"
        cls.runtime = JarvisRuntime(news_enabled=False)
        cls.runtime.action("settings", {"key": "mic", "value": True})
        cls.runtime.start()
        
        # Create test handler with runtime
        cls.handler = type("TestHandler", (_Handler,), {})
        cls.handler.runtime = cls.runtime
        
        # Start server on ephemeral port
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), cls.handler)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        
        # Wait for server to be ready
        time.sleep(0.5)
    
    @classmethod
    def teardown_class(cls):
        """Stop test server."""
        cls.runtime.stop()
        cls.server.shutdown()
        cls.server.server_close()
    
    def setup_method(self):
        """Cancel any active voice session before each test."""
        try:
            self.runtime.action("voice_cancel", {})
        except Exception:
            pass
        try:
            self.runtime.action("voice_stop", {})
        except Exception:
            pass
    
    def _request(self, path: str, method: str = "POST", body: dict = None) -> dict:
        """Make HTTP request to test server."""
        url = f"{self.base_url}{path}"
        data = json.dumps(body or {}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    
    def test_voice_start_endpoint(self):
        """Test POST /api/voice/start."""
        result = self._request("/api/voice/start", "POST", {})
        
        assert result["ok"] is True
        assert "session_id" in result
        # With async API, session starts in LISTENING state
        assert result["state"] in ["IDLE", "LISTENING"]
        assert "transcription" in result
        assert "response" in result
        # mock can be True (mock providers) or False (real providers)
        assert "mock" in result
    
    def test_voice_cancel_endpoint(self):
        """Test POST /api/voice/cancel."""
        # First start a session
        start_result = self._request("/api/voice/start", "POST", {})
        session_id = start_result["session_id"]
        
        # Cancel it
        result = self._request("/api/voice/cancel", "POST", {"session_id": session_id})
        
        assert result["ok"] is True
        assert result["session_id"] == session_id
        assert "mock" in result
    
    def test_voice_cancel_unknown_session(self):
        """Test cancelling unknown session."""
        result = self._request("/api/voice/cancel", "POST", {"session_id": "unknown"})
        
        assert result["ok"] is False
        assert "error" in result
        assert "mock" in result
    
    def test_voice_status_endpoint(self):
        """Test POST /api/voice/status."""
        result = self._request("/api/voice/status", "POST", {})
        
        assert result["ok"] is True
        assert "controller" in result
        assert "active_session" in result
        assert "mock" in result
    
    def test_voice_status_after_start(self):
        """Test voice status after starting session."""
        start_result = self._request("/api/voice/start", "POST", {})
        session_id = start_result["session_id"]
        
        status = self._request("/api/voice/status", "POST", {})
        
        assert status["ok"] is True
        # With mock providers, session completes instantly, so active_session may be None
        # Just verify the controller status is returned
        assert "controller" in status
    
    def test_voice_action_via_api_action(self):
        """Test voice actions via /api/action endpoint."""
        # Test voice_start
        result = self._request("/api/action", "POST", {"action": "voice_start"})
        assert result["ok"] is True
        # The /api/action wraps result in 'result' key
        assert "result" in result
        assert "session_id" in result["result"]
        
        # Test voice_cancel
        session_id = result["result"]["session_id"]
        result = self._request("/api/action", "POST", {"action": "voice_cancel", "session_id": session_id})
        assert result["ok"] is True
        
        # Test voice_status
        result = self._request("/api/action", "POST", {"action": "voice_status"})
        assert result["ok"] is True
        assert "result" in result
        assert "controller" in result["result"]
    
    def test_snapshot_includes_voice(self):
        """Test that /api/state snapshot includes voice info."""
        result = self._request("/api/state", "GET")
        
        assert "voice" in result
        assert result["voice"]["enabled"] is True
        assert result["voice"]["mock"] is True
        assert "providers" in result["voice"]
    
    def test_multiple_surfaces_attach_to_single_session(self):
        """A second UI observes the same session; it must not start a second stream."""
        result1 = self._request("/api/voice/start", "POST", {"surface": "normal"})
        assert result1["ok"] is True
        session_id1 = result1["session_id"]

        result2 = self._request("/api/voice/start", "POST", {"surface": "sidebar"})
        assert result2["ok"] is True
        assert result2["attached"] is True
        assert result2["session_id"] == session_id1

        self._request("/api/voice/cancel", "POST", {"session_id": session_id1})
    
    def test_voice_start_invalid_json(self):
        """Test voice start with invalid JSON."""
        url = f"{self.base_url}/api/voice/start"
        req = urllib.request.Request(
            url,
            data=b"not json",
            method="POST",
            headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                assert resp.status == 400
        except urllib.error.HTTPError as e:
            assert e.code == 400