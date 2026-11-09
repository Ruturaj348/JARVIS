from __future__ import annotations

import json
import mimetypes
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .runtime import JarvisRuntime

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
UI_BUILD_ID = "2026.11.09-version-0.2.3"
UI_DIR = Path(__file__).resolve().parent / "ui"

# Security limits
MAX_REQUEST_BODY_SIZE = 1_048_576  # 1 MiB

# Only these file types are ever served from the local UI directory.
# Compared against the content type without its charset parameter.
_ALLOWED_CONTENT_TYPES = {
    "text/html",
    "text/css",
    "application/javascript",
    "text/javascript",
    "image/png",
    "image/jpeg",
    "image/svg+xml",
    "image/x-icon",
    "font/woff2",
    "font/woff",
    "font/ttf",
    "text/plain",
}

# Paths relative to UI_DIR that are explicitly allowed. Anything else is 404.
_ALLOWED_SUBDIRS = ("styles/", "scripts/", "assets/", "css/", "js/", "modes/")
_ALLOWED_ROOT_FILES = ("index.html", "sidebar-host.html")


class _Handler(BaseHTTPRequestHandler):
    runtime: JarvisRuntime
    server_version = "JARVISFrontend/1.0"
    # HTTP/1.1 so callers can use a keep-alive connection. The activation
    # component polls the runtime on every hotkey and the sidebar page polls
    # /api/state; a fresh TCP connection per request cost 15-110 ms each.
    protocol_version = "HTTP/1.1"
    _post_body: bytes = b""

    def log_message(self, fmt: str, *args) -> None:
        # Quiet by default; the runtime's persistent log is the source of truth.
        return

    def _json(self, status: int, payload) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _validate_post_request(self) -> bool:
        """Validate POST request: Content-Type, body size, and origin."""
        # Check Content-Type
        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("application/json"):
            self._json(400, {"error": "Content-Type must be application/json"})
            return False
        # Check body size
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            content_length = 0
        if content_length > MAX_REQUEST_BODY_SIZE:
            self._json(413, {"error": "Request body too large"})
            return False
        # Check Origin/Host for cross-origin protection
        # Only allow requests from same origin (localhost) or no origin (direct API calls)
        origin = self.headers.get("Origin", "")
        host = self.headers.get("Host", "")
        if origin:
            # Must be localhost
            if not (origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:")):
                self._json(403, {"error": "Cross-origin request forbidden"})
                return False
        elif host:
            # Host header must be localhost
            if not (host.startswith("127.0.0.1:") or host.startswith("localhost:")):
                self._json(403, {"error": "Invalid Host header"})
                return False
        return True

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/state":
            self._json(200, self.runtime.snapshot())
            return
        if path == "/api/health":
            report = self.runtime.health.report()
            self._json(200, {"status": report.status, "components": report.components, "errors": report.errors, "timestamp": report.timestamp})
            return
        if path == "/api/runtime":
            self._json(200, {"ok": True, "service": "jarvis-frontend", "port": self.server.server_port, "uiBuild": UI_BUILD_ID})
            return
        if path == "/api/apps":
            self._json(200, {"apps": self.runtime.apps.catalog()})
            return
        if path == "/api/sessions":
            params = parse_qs(parsed.query or "")
            query = (params.get("q") or [""])[0]
            try:
                limit = int((params.get("limit") or ["20"])[0])
            except (TypeError, ValueError):
                limit = 20
            try:
                offset = int((params.get("offset") or ["0"])[0])
            except (TypeError, ValueError):
                offset = 0
            try:
                self._json(200, self.runtime.sessions.list(query, limit, offset))
            except Exception as exc:  # noqa: BLE001
                self._json(400, {"error": repr(exc)})
            return
        if path.startswith("/api/sessions/"):
            session_id = path[len("/api/sessions/"):].strip("/")
            params = parse_qs(parsed.query or "")
            try:
                limit = int((params.get("limit") or ["50"])[0])
            except (TypeError, ValueError):
                limit = 50
            before = (params.get("before") or [None])[0]
            try:
                self._json(200, self.runtime.sessions.get(session_id, limit, before))
            except ValueError as exc:
                self._json(404, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                self._json(400, {"error": repr(exc)})
            return
        if path in {"/", "/index.html"}:
            self._serve_static_file(UI_DIR / "index.html")
            return
        self._serve_static_file(UI_DIR / path.lstrip("/"))

    def do_POST(self) -> None:
        # Validate request before processing
        if not self._validate_post_request():
            return
            
        parsed = urlparse(self.path)
        # The request body is read ONCE here. With HTTP/1.1 keep-alive an
        # unread body would desynchronise the next request on the same
        # connection, so every POST route must consume it.
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            n = 0
        self._post_body = self.rfile.read(n) if n else b""
        if parsed.path == "/api/activation/show":
            self._handle_activation_show()
            return
        if parsed.path == "/api/activation/hide":
            self._handle_activation_hide()
            return
        if parsed.path == "/api/activation/toggle":
            self._handle_activation_toggle()
            return
        if parsed.path == "/api/voice/start":
            self._handle_voice_start()
            return
        if parsed.path == "/api/voice/stop":
            self._handle_voice_stop()
            return
        if parsed.path == "/api/voice/cancel":
            self._handle_voice_cancel()
            return
        if parsed.path == "/api/voice/status":
            self._handle_voice_status()
            return
        if parsed.path == "/api/voice/devices":
            self._handle_voice_devices()
            return
        if parsed.path == "/api/voice/diagnostic":
            self._handle_voice_diagnostic()
            return
        if parsed.path != "/api/action":
            self._json(404, {"error": "not found"})
            return
        try:
            body = self._post_body or b"{}"
            payload = json.loads(body.decode("utf-8"))
            action = str(payload.pop("action", ""))
            result = self.runtime.action(action, payload)
            # Wrap result in consistent format for backward compatibility
            if result is not None:
                # If result already has the expected structure (ok, result, state), return as-is
                if isinstance(result, dict) and "ok" in result and "result" in result and "state" in result:
                    self._json(200, result)
                else:
                    self._json(200, {"ok": True, "result": result, "state": self.runtime.snapshot()})
            else:
                self._json(200, {"ok": True, "state": self.runtime.snapshot()})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._json(400, {"ok": False, "error": repr(exc)})

    # ------------------------------------------------------------------
    # Activation endpoint (used by the resident Ctrl+Space component)
    # ------------------------------------------------------------------

    def _handle_activation_show(self) -> None:
        """Show the sidebar after verifying the local activation token."""
        token = self.headers.get("X-JARVIS-Activation-Token", "")
        if not token or token != self.runtime.activation_token:
            self._json(401, {"ok": False, "error": "invalid activation token"})
            return
        try:
            body = self._post_body or b"{}"
            json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            pass
        is_open = self.runtime.show_sidebar()
        self._json(200, {"ok": True, "open": is_open})

    def _handle_activation_hide(self) -> None:
        """Hide the sidebar after verifying the local activation token."""
        token = self.headers.get("X-JARVIS-Activation-Token", "")
        if not token or token != self.runtime.activation_token:
            self._json(401, {"ok": False, "error": "invalid activation token"})
            return
        try:
            body = self._post_body or b"{}"
            json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            pass
        is_open = self.runtime.hide_sidebar()
        self._json(200, {"ok": True, "open": is_open})

    def _handle_activation_toggle(self) -> None:
        """Toggle the sidebar after verifying the local activation token.

        The activation component is the only caller with a valid token.
        Browser requests cannot forge the header cross-origin.
        """
        token = self.headers.get("X-JARVIS-Activation-Token", "")
        if not token or token != self.runtime.activation_token:
            self._json(401, {"ok": False, "error": "invalid activation token"})
            return
        try:
            body = self._post_body or b"{}"
            json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            # Body is optional for a toggle; ignore malformed content.
            pass
        is_open = self.runtime.toggle_sidebar()
        self._json(200, {"ok": True, "open": is_open})

    # ------------------------------------------------------------------
    # Voice endpoints (Stage 2.0)
    # ------------------------------------------------------------------

    def _handle_voice_start(self) -> None:
        """Start a new voice session."""
        try:
            body = self._post_body or b"{}"
            payload = json.loads(body.decode("utf-8")) if body else {}
            result = self.runtime.action("voice_start", payload)
            if result is not None:
                self._json(200, result)
            else:
                self._json(200, {"ok": True, "state": self.runtime.snapshot()})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._json(400, {"ok": False, "error": repr(exc)})

    def _handle_voice_cancel(self) -> None:
        """Cancel the active voice session."""
        try:
            body = self._post_body or b"{}"
            payload = json.loads(body.decode("utf-8")) if body else {}
            result = self.runtime.action("voice_cancel", payload)
            if result is not None:
                self._json(200, result)
            else:
                self._json(200, {"ok": True, "state": self.runtime.snapshot()})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._json(400, {"ok": False, "error": repr(exc)})

    def _handle_voice_status(self) -> None:
        """Get voice controller status."""
        try:
            result = self.runtime.action("voice_status", {})
            if result is not None:
                self._json(200, result)
            else:
                self._json(200, {"ok": True, "state": self.runtime.snapshot()})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._json(400, {"ok": False, "error": repr(exc)})

    def _handle_voice_stop(self) -> None:
        """Stop the active voice session (finalize recording and process)."""
        try:
            body = self._post_body or b"{}"
            payload = json.loads(body.decode("utf-8")) if body else {}
            result = self.runtime.action("voice_stop", payload)
            if result is not None:
                self._json(200, result)
            else:
                self._json(200, {"ok": True, "state": self.runtime.snapshot()})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._json(400, {"ok": False, "error": repr(exc)})

    def _handle_voice_diagnostic(self) -> None:
        """Run voice system diagnostic."""
        try:
            result = self.runtime.action("voice_diagnostic", {})
            if result is not None:
                self._json(200, result)
            else:
                self._json(200, {"ok": True, "state": self.runtime.snapshot()})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._json(400, {"ok": False, "error": repr(exc)})

    def _handle_voice_devices(self) -> None:
        """Get available audio input devices."""
        try:
            result = self.runtime.action("voice_devices", {})
            if result is not None:
                self._json(200, result)
            else:
                self._json(200, {"ok": True, "state": self.runtime.snapshot()})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            self._json(400, {"ok": False, "error": repr(exc)})

    # ------------------------------------------------------------------
    # Static file serving (local UI only)
    # ------------------------------------------------------------------

    def _serve_static_file(self, relative: Path) -> None:
        """Serve a file from the local UI dir, refusing anything outside it."""
        try:
            root = UI_DIR.resolve()
            resolved = relative.resolve()
            if root not in resolved.parents and resolved != root:
                self._json(403, {"error": "forbidden"})
                return
            if not resolved.is_file():
                self._json(404, {"error": "not found"})
                return
            rel = resolved.relative_to(root)
            rel_str = rel.as_posix()
            allowed = (
                rel_str in _ALLOWED_ROOT_FILES
                or any(rel_str.startswith(sub) for sub in _ALLOWED_SUBDIRS)
            )
            if not allowed:
                self._json(403, {"error": "forbidden"})
                return
            data = resolved.read_bytes()
            self._send_file(data, resolved.name)
        except Exception:
            self._json(500, {"error": "static file error"})

    def _send_file(self, data: bytes, filename: str = "", content_type: str | None = None) -> None:
        if content_type is None:
            guessed, _ = mimetypes.guess_type(filename or self.path)
            if filename:
                if filename.endswith(".js"):
                    guessed = "application/javascript"
                elif filename.endswith(".css"):
                    guessed = "text/css"
                elif filename.endswith(".html"):
                    guessed = "text/html"
                elif filename.endswith(".svg"):
                    guessed = "image/svg+xml"
            content_type = guessed or "application/octet-stream"
        if content_type not in _ALLOWED_CONTENT_TYPES:
            content_type = "text/plain"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type = content_type + "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        # HTML files need stronger cache control for UI updates
        if filename and filename.endswith(".html"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        else:
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _port_is_serving(port: int) -> bool:
    """True when a JARVIS server already answers on this port.

    Used to make a second launch fail with an accurate message instead of an
    opaque WinError 10048, which previously produced a confusing traceback.
    """
    try:
        req = urllib.request.Request(f"http://{HOST}:{port}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_server(runtime: JarvisRuntime | None = None, host: str = HOST, port: int = DEFAULT_PORT) -> tuple[ThreadingHTTPServer, JarvisRuntime, str]:
    """Start the JARVIS frontend HTTP server and its runtime.

    If another healthy JARVIS runtime already owns the port, this exits with
    a clear message rather than raising a raw socket error, so the
    activation component can report the true state instead of guessing.
    """
    if _port_is_serving(port):
        sys.stderr.write(
            f"JARVIS is already running on {host}:{port} (health check OK).\n"
            f"Use the existing instance, or stop it before launching a new one.\n"
        )
        raise SystemExit(2)

    runtime = runtime or JarvisRuntime()
    runtime.start()
    handler = type("JarvisHandler", (_Handler,), {})
    handler.runtime = runtime
    try:
        server = ThreadingHTTPServer((host, port), handler)
    except OSError as exc:
        runtime.stop()
        if exc.winerror == 10048:  # WSAEADDRINUSE
            sys.stderr.write(
                f"Could not bind {host}:{port}: the port is in use and no healthy\n"
                f"JARVIS instance answered there. Stop the other process before launching.\n"
            )
        else:
            sys.stderr.write(f"Could not bind {host}:{port}: {exc!r}\n")
        raise SystemExit(2) from exc
    server.daemon_threads = True
    # allow_reuse_address keeps a quick restart after shutdown from failing.
    server.server_thread = threading.Thread(target=server.serve_forever, daemon=True, name="jarvis-ui-http")
    server.server_thread.start()
    return server, runtime, f"http://{host}:{server.server_port}/?demo=0"