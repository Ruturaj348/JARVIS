from __future__ import annotations

import json
import os
import platform
import secrets
import threading
import time
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from jarvis_core import Event, EventBus, HealthRegistry, JarvisLifecycle
from jarvis_core.state import get_state
from jarvis_core.voice import (
    VoiceSessionController,
    VoiceSessionConfig,
    AudioInputConfig,
    SpeechRecognitionConfig,
    SpeechSynthesisConfig,
    ConversationConfig,
    WASAPIAudioInputProvider,
    WASAPI_AVAILABLE,
    VoskSTTProvider,
    VOSK_AVAILABLE,
    PiperTTSProvider,
    PIPER_AVAILABLE,
)
from jarvis_core.voice.mock_providers import MockConversationProvider

from jarvis_frontend.apps import AppLauncher, is_safe_url, web_search_url, youtube_search_url, youtube_url
from jarvis_frontend.news import NewsService
from jarvis_frontend.sessions import SessionStore

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    psutil = None


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA_DIR / "settings.json"
TASKS_FILE = DATA_DIR / "tasks.json"
BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
ACTIVATION_TOKEN_FILE = DATA_DIR / "activation_token.json"
# Port file written by the activation component. The runtime uses it to
# forward the sidebar's own open/close controls to the ONE authoritative
# close/hide operation (hide the native overlay + restore the captured
# application window). Same local-state pattern as the token file.
ACTIVATION_API_FILE = DATA_DIR / "activation_api.json"
MAX_BOOKMARKS = 16

DEFAULT_SETTINGS: dict[str, Any] = {
    "mic": False,
    "screenShare": False,
    "sidebarDefault": False,
    "reducedMotion": False,
    # Automatic news notifications are OFF by default. News still loads for
    # any surface that asks for it; nothing announces it on its own.
    "newsNotificationsEnabled": False,
}

DEFAULT_NEWS = [
    {"id": "s1", "title": "Live news feed could not be reached — showing system notices", "timeAgo": "system", "category": "Notice"},
    {"id": "s2", "title": "Applications and websites can be launched from Quick Actions and the Apps panel", "timeAgo": "system", "category": "Notice"},
    {"id": "s3", "title": "Speech, thinking and automation stages are not implemented yet", "timeAgo": "system", "category": "Notice"},
]


def _load_json(path: Path, default: Any) -> Any:
    """Load a JSON file, accepting UTF-8 with or without a BOM.

    Windows PowerShell 5.1 writes a UTF-8 BOM for ``Set-Content -Encoding UTF8``.
    Accepting ``utf-8-sig`` prevents valid user settings from being silently
    discarded and replaced with defaults.
    """
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        print(f"[JARVIS] Could not load {path.name}: {exc}. Using defaults.")
    return deepcopy(default)


def _save_json(path: Path, value: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


class JarvisRuntime:
    """Small frontend-facing runtime built on the Stage 0 Core contracts.

    It deliberately does not implement Thinking, voice recognition, or desktop
    automation. Those capabilities are reported as unavailable until their
    proper stages exist instead of being faked.
    """

    def __init__(self, news_enabled: bool = True) -> None:
        self.bus = EventBus()
        self.lifecycle = JarvisLifecycle(self.bus)
        self.health = HealthRegistry(self.bus)
        self.state = get_state()
        self.lock = threading.RLock()
        self.news_enabled = news_enabled
        self.news_service = NewsService()
        self.settings = _load_json(SETTINGS_FILE, DEFAULT_SETTINGS)
        self.settings = {**DEFAULT_SETTINGS, **(self.settings if isinstance(self.settings, dict) else {})}
        self.tasks = _load_json(TASKS_FILE, {})
        self.tasks = self.tasks if isinstance(self.tasks, dict) else {}
        loaded_bookmarks = _load_json(BOOKMARKS_FILE, [])
        self.bookmarks: list[dict[str, Any]] = [
            {"id": str(b.get("id")), "name": str(b.get("name", ""))[:40], "url": str(b.get("url", ""))}
            for b in loaded_bookmarks if isinstance(b, dict) and b.get("name") and b.get("url")
        ][:MAX_BOOKMARKS]
        self.news = deepcopy(DEFAULT_NEWS)
        # Conversation sessions live beside the other runtime JSON files.
        # The path follows SETTINGS_FILE so tests that redirect settings
        # never touch the user's real conversations.
        self.sessions = SessionStore(Path(SETTINGS_FILE).parent)
        self.resources: dict[str, Any] = {"cpu": 0.0, "ram": 0.0, "gpu": None, "disk": 0.0, "battery": 100.0}
        self.mic = bool(self.settings.get("mic", False))
        self.screen_share = False
        self.split_screen = False
        self.standby = False
        self.sidebar_open = bool(self.settings.get("sidebarDefault", False))
        self.current_nav = "home"
        self.current_panel = "sessions"
        self.notifications: list[dict[str, Any]] = []
        self.started_at = datetime.now(timezone.utc).isoformat()
        self._session_id = uuid.uuid4().hex[:12]
        self.apps = AppLauncher(bus=self.bus)
        self._activation_token = self._load_or_create_activation_token()
        self._resource_stop = threading.Event()
        self._resource_thread: threading.Thread | None = None
        self.active_mode = "normal"

        # Voice providers: real capture/STT/TTS are the production default.
        # Mocks are used only when explicitly opted into by tests/developers.
        provider_errors: dict[str, str] = {}
        audio_provider = stt_provider = tts_provider = None
        conversation_provider = MockConversationProvider()
        mock_requested = os.environ.get("JARVIS_VOICE_MOCK", "").strip().lower() in {"1", "true", "yes"}
        use_mock = mock_requested

        if mock_requested:
            from jarvis_core.voice.mock_providers import create_all_mock_providers
            mock_providers = create_all_mock_providers()
            audio_provider = mock_providers["audio"]
            stt_provider = mock_providers["stt"]
            tts_provider = mock_providers["tts"]
            conversation_provider = mock_providers["conversation"]
        else:
            if WASAPI_AVAILABLE:
                try:
                    audio_provider = WASAPIAudioInputProvider()
                    audio_provider.initialize(AudioInputConfig())
                except Exception as exc:
                    provider_errors["audio"] = str(exc)
                    audio_provider = None
            else:
                provider_errors["audio"] = "Windows WASAPI audio provider is unavailable; install sounddevice on Windows."

            if VOSK_AVAILABLE:
                try:
                    model_path = os.environ.get("VOSK_MODEL_PATH")
                    if not model_path:
                        possible_paths = [
                            # Small model first: it decodes ~3x faster than
                            # real time here, so live streaming keeps up.
                            # The large lgraph model is ~2x slower than real
                            # time on this CPU and is only a last resort.
                            str(DATA_DIR / "models" / "vosk-model-small-en-in-0.4"),
                            str(DATA_DIR / "vosk-model-small-en-in-0.4"),
                            str(DATA_DIR / "models" / "vosk-model-small-en-us-0.15"),
                            str(DATA_DIR / "vosk-model-small-en-us-0.15"),
                            str(DATA_DIR / "models" / "vosk-model-en-us-0.22-lgraph"),
                            str(DATA_DIR / "vosk-model-en-us-0.22-lgraph"),
                            os.path.expanduser("~/vosk-model-small-en-in-0.4"),
                            os.path.expanduser("~/vosk-model-small-en-us-0.15"),
                            os.path.expanduser("~/vosk-model-small-en-us-0.15/vosk-model-small-en-us-0.15"),
                            os.path.expanduser("~/vosk-model-en-us-0.22-lgraph"),
                            "C:/vosk-model-small-en-in-0.4",
                            "C:/vosk-model-small-en-us-0.15",
                            "C:/vosk-model-en-us-0.22-lgraph",
                        ]
                        model_path = next((candidate for candidate in possible_paths if os.path.isdir(candidate)), None)
                    if not model_path:
                        raise FileNotFoundError("Vosk model not found; set VOSK_MODEL_PATH to the extracted model directory.")
                    stt_provider = VoskSTTProvider(model_path=model_path)
                    stt_provider.initialize(SpeechRecognitionConfig())
                except Exception as exc:
                    provider_errors["stt"] = str(exc)
                    stt_provider = None
            else:
                provider_errors["stt"] = "Vosk is not installed. Install with: pip install vosk"

            if PIPER_AVAILABLE:
                try:
                    model_path = os.environ.get("PIPER_MODEL_PATH")
                    if not model_path:
                        possible_paths = [
                            # British male neural voice: closest to the movie
                            # JARVIS (calm, polite, en-GB).
                            str(DATA_DIR / "models" / "piper" / "en_GB-alan-medium.onnx"),
                            str(DATA_DIR / "en_GB-alan-medium.onnx"),
                            str(DATA_DIR / "models" / "piper" / "en_US-lessac-medium.onnx"),
                            str(DATA_DIR / "en_US-lessac-medium.onnx"),
                            os.path.expanduser("~/en_GB-alan-medium.onnx"),
                            os.path.expanduser("~/en_US-lessac-medium.onnx"),
                            "C:/en_GB-alan-medium.onnx",
                            "C:/en_US-lessac-medium.onnx",
                        ]
                        model_path = next((candidate for candidate in possible_paths if os.path.isfile(candidate)), None)
                    if not model_path:
                        raise FileNotFoundError("Piper voice model not found; set PIPER_MODEL_PATH to the .onnx voice file.")
                    # Do not load the neural voice here: on this CPU it costs
                    # 12-18 s at startup. Windows SAPI answers instantly and
                    # Piper is initialised lazily only if SAPI is missing.
                    tts_provider = PiperTTSProvider(model_path=model_path)
                except Exception as exc:
                    provider_errors["tts"] = str(exc)
                    tts_provider = None
            else:
                provider_errors["tts"] = "Piper is not installed. Install with: pip install piper-tts"

        self._voice_provider_errors = provider_errors
        self._voice_last_transcript = ""
        self._voice_last_partial = ""
        self._voice_last_sequence = 0
        self._voice_last_transcript_id = None
        self._voice_last_result: dict[str, Any] | None = None
        self._voice_last_error: str | None = None
        self._voice_command_armed = False
        self._voice_active_surface = "normal"
        self._voice_ack_thread: threading.Thread | None = None
        self._voice_speaking_until = 0.0
        self._voice_last_spoken_text = ""
        self._voice_speak_queue: list[str] = []
        self._voice_speak_lock = threading.Lock()
        self._speech_cancel = threading.Event()
        self._sapi_ok: bool | None = None

        self.voice = VoiceSessionController(
            bus=self.bus,
            audio_provider=audio_provider,
            stt_provider=stt_provider,
            tts_provider=tts_provider,
            conversation_provider=conversation_provider,
            default_config=VoiceSessionConfig(session_timeout_ms=0, auto_speak_response=False),
            use_mock_providers=use_mock,
        )
        self.voice.register_shutdown_hook(self.lifecycle)

        self.bus.subscribe("LIFECYCLE_INITIALIZING", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_READY", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_RUNNING", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_FAILED", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_FROZEN", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_SHUTTING_DOWN", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_STOPPED", self._on_lifecycle)
        self.bus.subscribe("SIDEBAR_TOGGLE", self._on_sidebar_toggle)
        self.bus.subscribe("USER_MESSAGE", self._on_user_message)
        self.bus.subscribe("voice:transcript", self._on_voice_transcript)
        self.bus.subscribe("voice:partial_transcript", self._on_voice_partial_transcript)
        self.bus.subscribe("voice:error", self._on_voice_error)
        self.bus.subscribe("CANCEL_TURN", self._on_cancel_turn)
        self.health.register("core", self.health_check)
        self.health.register("frontend", self.frontend_health_check)

    # ------------------------------------------------------------------
    # Activation token (local, loopback-only, per-session)
    # ------------------------------------------------------------------

    def _load_or_create_activation_token(self) -> str:
        """Return the activation token shared with the resident component.

        The token is generated once and persisted in ``data/`` so the
        activation process and the runtime agree on it. It is never sent
        to any remote party; the HTTP server binds to loopback only.
        """
        try:
            if ACTIVATION_TOKEN_FILE.exists():
                data = json.loads(ACTIVATION_TOKEN_FILE.read_text(encoding="utf-8"))
                token = data.get("token")
                if isinstance(token, str) and token:
                    return token
        except Exception:
            pass
        token = secrets.token_urlsafe(32)
        try:
            ACTIVATION_TOKEN_FILE.write_text(json.dumps({"token": token}), encoding="utf-8")
        except Exception:
            pass
        return token

    @property
    def activation_token(self) -> str:
        return self._activation_token

    # ------------------------------------------------------------------
    # Sidebar / activation events
    # ------------------------------------------------------------------

    def _on_sidebar_toggle(self, event: Event) -> None:
        """Toggle sidebar visibility. This is the single source of truth."""
        with self.lock:
            self.sidebar_open = not self.sidebar_open
            open_state = self.sidebar_open
            if self.standby and open_state:
                # Pressing Ctrl+Space wakes JARVIS from sleep.
                self.standby = False
        self.bus.publish(Event(topic="SIDEBAR_STATE",
                               payload={"open": open_state},
                               source="runtime"))

    def _on_user_message(self, event: Event) -> None:
        """Handle a chat message from the sidebar.

        Stage 3 will connect the real Thinking/AI pipeline here. Until
        then an honest result is returned so the UI can display that no
        backend produced an answer. No fabricated reply is emitted.
        """
        text = str(event.payload.get("text", "")).strip()
        if not text:
            return
        self.add_notification(
            "JARVIS",
            "No AI backend is connected — the Thinking engine is not implemented yet.",
            "warn",
        )

    def _on_cancel_turn(self, event: Event) -> None:
        """Cancel an in-flight response. No backend turn exists yet."""
        self.bus.publish(Event(topic="TURN_CANCELLED", payload={"reason": "user"}, source="runtime"))

    def toggle_sidebar(self) -> bool:
        """Toggle the sidebar from the backend and return the new state."""
        self.bus.publish(Event(topic="SIDEBAR_TOGGLE", payload={}, source="runtime"))
        return self.sidebar_open

    def show_sidebar(self) -> bool:
        """Show the sidebar explicitly and return the new state."""
        with self.lock:
            if not self.sidebar_open:
                self.sidebar_open = True
                self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": True}, source="runtime"))
        return self.sidebar_open

    def hide_sidebar(self) -> bool:
        """Hide the sidebar explicitly and return the new state."""
        with self.lock:
            if self.sidebar_open:
                self.sidebar_open = False
                self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": False}, source="runtime"))
        return self.sidebar_open

    def _forward_to_activation(self, action: str) -> Optional[dict]:
        """Forward a sidebar open/close command to the activation component.

        The sidebar's own × control and the runtime both need the ONE
        authoritative close/hide operation (hide the native overlay and
        restore the captured window). That operation lives in the activation
        component, which owns the overlay manager and the window session.

        Returns the activation component's reply, or None when it is not
        running (the caller then falls back to local flag handling).
        """
        import urllib.request

        try:
            if not ACTIVATION_API_FILE.exists():
                return None
            port = int(json.loads(ACTIVATION_API_FILE.read_text(encoding="utf-8"))["port"])
        except Exception:
            return None

        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/{action}",
                method="POST",
                headers={"X-JARVIS-Activation-Token": self.activation_token},
                data=b"{}",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                return dict(json.load(r))
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Voice Session Actions (Stage 2.0)
    # ------------------------------------------------------------------

    def _warm_voice_models(self) -> None:
        """Load the neural voice in the background so the first reply is fast."""
        if getattr(self.voice, "_use_mock_providers", False):
            return

        def worker() -> None:
            try:
                tts = self.voice.tts_provider
                if tts is not None:
                    tts.initialize(SpeechSynthesisConfig())
            except Exception:
                pass
        threading.Thread(target=worker, name="jarvis-voice-warmup", daemon=True).start()

    def _voice_start(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Start or attach to the single authoritative microphone session."""
        if not self.mic:
            return {"ok": False, "error": "Microphone access is disabled in JARVIS Settings.", "code": "MIC_PERMISSION_DISABLED"}
        self._warm_voice_models()
        surface = str(payload.get("surface", "normal")).strip().lower()
        allowed_surfaces = {"normal", "sidebar", "combat", "deep_research"}
        if surface not in allowed_surfaces:
            return {"ok": False, "error": f"Unsupported voice surface: {surface}"}
        active = self.voice.active_session
        if active is not None and active.state_machine.is_active:
            return {
                "ok": True, "attached": True, "session_id": active.session_id,
                "state": active.state_machine.state.value, "surface": self._voice_active_surface,
                "mock": self.voice._use_mock_providers,
                "providers": self.voice.get_status().get("providers", {}),
            }
        if self.voice._use_mock_providers is False:
            status = self.voice.get_status().get("providers", {})
            missing = [name for name in ("audio", "stt") if status.get(name) in (None, "mock", "unknown")]
            if missing:
                details = "; ".join(f"{key}: {value}" for key, value in self._voice_provider_errors.items())
                return {"ok": False, "error": "Required real voice providers are unavailable: " + ", ".join(missing) + (". " + details if details else "")}
        try:
            device_id = payload.get("device_id")
            if device_id:
                self.voice.set_wasapi_audio_device(device_id)
            session = self.voice.create_session()
            session.surface = surface
            self._voice_active_surface = surface
            result_session = self.voice.start_session_capture(session.session_id)
            providers = self.voice.get_status().get("providers", {})
            return {
                "ok": True,
                "session_id": result_session.session_id,
                "state": result_session.state_machine.state.value,
                "transcription": "",
                "response": "",
                "error": None,
                "mock": self.voice._use_mock_providers,
                "surface": surface,
                "providers": providers,
                "stt_engine": providers.get("stt", "unavailable"),
                "tts_engine": providers.get("tts", "unavailable"),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc), "mock": self.voice._use_mock_providers}

    def _voice_cancel(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Cancel and discard the active recording."""
        session_id = payload.get("session_id")
        try:
            session = self.voice.cancel_session(session_id)
            return {"ok": True, "session_id": session.session_id, "state": session.state_machine.state.value, "mock": self.voice._use_mock_providers}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "mock": self.voice._use_mock_providers}

    def _voice_stop(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Stop the microphone stream; final utterances are already routed live."""
        session_id = payload.get("session_id")
        try:
            session = self.voice.stop_session_capture(session_id)
            providers = self.voice.get_status().get("providers", {})
            return {
                "ok": not bool(session.error),
                "session_id": session.session_id,
                "state": session.state_machine.state.value,
                "transcription": session.transcription.text if session.transcription else "",
                "response": session.response.text if session.response else "",
                "error": session.error,
                "mock": self.voice._use_mock_providers,
                "providers": providers,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc), "mock": self.voice._use_mock_providers}

    def _on_voice_partial_transcript(self, event: Event) -> None:
        text = str(event.payload.get("text", "")).strip()
        if text:
            self._voice_last_partial = text

    def _on_voice_error(self, event: Event) -> None:
        """Expose capture/STT worker failures and release a dead session safely."""
        payload = event.payload or {}
        message = str(payload.get("error") or "Voice processing failed")
        session_id = str(payload.get("session_id") or "")
        self._voice_last_error = message
        self._voice_last_partial = ""
        self.add_notification("Voice error", message, "error")
        active = self.voice.active_session
        if active is not None and (not session_id or active.session_id == session_id):
            # The event may be raised from the recognition worker itself. Move
            # cancellation to another thread to avoid joining the current thread.
            def release_failed_session() -> None:
                try:
                    self.voice.cancel_session(active.session_id, "voice_worker_error")
                except Exception:
                    pass
            threading.Thread(target=release_failed_session, name="jarvis-voice-error-cleanup", daemon=True).start()

    def _on_voice_transcript(self, event: Event) -> None:
        """Deduplicate final transcripts and route wake-word/commands once."""
        payload = event.payload or {}
        text = str(payload.get("text", "")).strip()
        transcript_id = str(payload.get("transcript_id") or uuid.uuid4().hex)
        if not text or transcript_id == self._voice_last_transcript_id:
            return
        self._voice_last_transcript_id = transcript_id
        self._voice_last_transcript = text
        self._voice_last_partial = ""
        self._voice_last_sequence += 1
        self._voice_last_result = {
            "transcript_id": transcript_id,
            "sequence": self._voice_last_sequence,
            "text": text,
            "mode": self.active_mode,
            "surface": self._voice_active_surface,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "wake_word_detected": False,
        }
        self.bus.publish(Event(topic="VOICE_TRANSCRIPT_READY", payload=self._voice_last_result, source="voice-runtime"))

        # "Mute" must work even while JARVIS is talking (it is usually said to
        # cut off a reply), so check it before the echo guard.
        if self._is_mute_command(text):
            self._mute_voice()
            return

        # Ignore the microphone picking up JARVIS's own spoken reply, but keep
        # processing real speech that arrives while JARVIS is talking.
        if time.monotonic() < self._voice_speaking_until:
            import difflib
            spoken = self._voice_last_spoken_text
            if spoken:
                ratio = difflib.SequenceMatcher(None, text.lower(), spoken.lower()).ratio()
                if ratio >= 0.7:
                    return

        # Self-correct recogniser near-misses of safe commands before routing.
        corrected, corrected_from = self._correct_transcript(text)
        if corrected_from:
            text = corrected
            self._voice_last_result["raw_text"] = corrected_from
            self._voice_last_result["text"] = corrected
            self._voice_last_result["corrected"] = True

        # Whole-token wake phrase, including bare "Jarvis". The backend is the
        # only place that interprets voice transcripts; UIs only display them.
        import re
        wake_match = re.search(
            r"\b(?:(?:hey|okay|ok)\s+)?(?:jarvis|jervis|javis|jarvus)\b[\s,,:;.!?-]*",
            text,
            flags=re.IGNORECASE,
        )
        mode_intent = self.parse_mode_intent(text)
        if wake_match:
            self._voice_last_result["wake_word_detected"] = True
            command = text[wake_match.end():].strip(" ,:;.!?-\t")
            if command:
                self._voice_command_armed = False
                self._route_voice_command(command, self.active_mode)
            else:
                self._voice_command_armed = True
                self.add_notification("JARVIS", "Yes, I'm listening.", "success")
                self._speak_voice_text("Yes, I'm listening.")
            return

        # Time/date questions are harmless and read-only, so answer them even
        # if Vosk dropped the wake word (it often does at the end of a phrase).
        if self._is_time_query(text):
            self._voice_command_armed = False
            self._route_voice_command(text, self.active_mode)
            return

        # Explicit mode changes are accepted while voice is enabled. Other
        # commands require either the wake phrase or the armed follow-up turn.
        if mode_intent:
            self._voice_command_armed = False
            self._route_voice_command(text, self.active_mode)
        elif self._voice_command_armed:
            self._voice_command_armed = False
            self._route_voice_command(text, self.active_mode)
        elif self.active_mode in {"combat", "deep_research"}:
            # Once the user explicitly enters a mode and enables the mic,
            # ordinary utterances are that mode's command/query without
            # requiring a wake phrase on every single turn.
            self._route_voice_command(text, self.active_mode)

    def _route_voice_command(self, text: str, mode: str) -> dict[str, Any]:
        command = str(text or "").strip()
        if not command:
            return {"ok": False, "reason": "empty_command"}
        self.add_notification("Voice command", command, "info")
        # Mode changes are runtime-owned even when initiated while another
        # immersive mode is active. Do not forward "Normal Mode" or "Combat
        # Mode" as ordinary text into the currently active iframe.
        if self.parse_mode_intent(command):
            return self.send_message(command)

        # Mode UIs own their command-entry presentation. The runtime remains
        # authoritative for transcription and forwards the utterance once.
        # Read-only time/date questions are always answered by the runtime.
        if mode in {"combat", "deep_research"} and not self._is_time_query(command):
            routed = {
                **(self._voice_last_result or {}),
                "command": command,
                "text": command,
                "mode": mode,
                "result": {"ok": True, "delivered_to_mode": mode},
            }
            self._voice_last_result = routed
            self.bus.publish(Event(topic="MODE_VOICE_TRANSCRIPT", payload=routed, source="voice-runtime"))
            return routed["result"]

        result = self._execute_simple_voice_command(command)
        if result is None:
            result = self.send_message(command)
        self._voice_last_result = {
            **(self._voice_last_result or {}),
            "command": command,
            "mode": mode,
            "result": result,
        }
        return result

    @staticmethod
    def _is_mute_command(text: str) -> bool:
        import re
        normalized = re.sub(r"[^a-z\s]", " ", str(text or "").lower())
        normalized = re.sub(r"\s+", " ", normalized).strip()
        return normalized in {
            "mute", "muted", "mute jarvis", "jarvis mute", "hey jarvis mute",
            "ok jarvis mute", "okay jarvis mute", "stop talking", "stop speaking",
        }

    def _stop_speaking(self) -> None:
        """Cut off the current reply and drop anything still queued."""
        self._speech_cancel.set()
        with self._voice_speak_lock:
            self._voice_speak_queue.clear()
        self._voice_speaking_until = 0.0
        self._voice_last_spoken_text = ""
        self.bus.publish(Event(topic="VOICE_PLAYBACK_STOPPED", payload={}, source="voice-runtime"))

    def _mute_voice(self) -> None:
        """Spoken "mute": stop JARVIS talking and stop listening right away."""
        self._stop_speaking()
        active = self.voice.active_session
        if active is not None:
            try:
                self.voice.cancel_session(active.session_id, "voice_mute_command")
            except Exception:
                pass
        self._voice_command_armed = False
        self._voice_last_partial = ""
        self.add_notification("Microphone muted", "Click the mic to listen again.", "info")

    @staticmethod
    def _is_time_query(text: str) -> bool:
        import re
        normalized = re.sub(r"[^a-z0-9\s]", "", str(text or "").lower())
        normalized = re.sub(r"\s+", " ", normalized).strip()
        if not normalized:
            return False
        if normalized in {"time", "the time", "time please", "date", "the date", "todays date", "today s date"}:
            return True
        return bool(re.search(r"\b(time|clock|date|day)\b", normalized)) and bool(
            re.search(r"\b(whats?|which|tell|current|todays?)\b", normalized)
        )

    # Canonical, low-risk commands used to self-correct recogniser near-misses.
    # Free-form speech is never rewritten; only these safe intents are.
    _CORRECTION_PHRASES = (
        "what is the time", "what time is it", "whats the time", "tell me the time",
        "current time", "what is the clock",
        "what is the date", "what is the date today", "what is todays date",
        "what day is it", "tell me the date", "current date",
        "what is the time and date", "tell me the time and date",
        "switch to combat mode", "enter combat mode", "go to combat mode",
        "switch to deep research mode", "enter deep research mode",
        "switch to normal mode", "return to normal mode",
    )

    @classmethod
    def _correct_transcript(cls, text: str) -> tuple[str, str | None]:
        """Rewrite a near-miss of a safe command; return (text, original).

        Vosk often hears "what is thirteen" for "what is the time" or
        "jervis" for "jarvis". Similarity matching against a small canonical
        list fixes those without touching arbitrary dictation.
        """
        import difflib
        import re
        original = str(text or "").strip()
        if not original:
            return original, None
        normalized = re.sub(r"[^a-z0-9\s]", " ", original.lower())
        normalized = re.sub(r"\s+", " ", normalized).strip()
        if not normalized:
            return original, None

        # Fix a misheard wake word first, keeping the rest of the phrase.
        tokens: list[str] = []
        changed = False
        for token in original.split():
            clean = re.sub(r"[^a-z]", "", token.lower())
            if len(clean) >= 5 and clean != "jarvis":
                if difflib.SequenceMatcher(None, clean, "jarvis").ratio() >= 0.8:
                    tokens.append("jarvis")
                    changed = True
                    continue
            tokens.append(token)
        if changed:
            return " ".join(tokens), original

        best, best_ratio = None, 0.0
        for canonical in cls._CORRECTION_PHRASES:
            ratio = difflib.SequenceMatcher(None, normalized, canonical).ratio()
            if ratio > best_ratio:
                best, best_ratio = canonical, ratio
        threshold = 0.75 if len(normalized) >= 8 else 0.85
        if best and best_ratio >= threshold:
            return best, original
        return original, None

    @staticmethod
    def _is_open_command(text: str) -> bool:
        import re
        return bool(re.fullmatch(r"(?:please\s+)?(?:open|launch|start)\s+.+", str(text or "").strip(), flags=re.IGNORECASE))

    @staticmethod
    def _time_answer(text: str) -> str:
        import re
        now = datetime.now()
        time_text = f"{now:%I:%M %p}".lstrip("0")
        date_text = f"{now:%A, %B} {now.day}, {now.year}"
        normalized = re.sub(r"[^a-z0-9\s]", "", str(text or "").lower())
        asks_time = "time" in normalized or "clock" in normalized
        asks_date = "date" in normalized or "day" in normalized
        if asks_time and not asks_date:
            return f"It is {time_text}."
        if asks_date and not asks_time:
            return f"Today is {date_text}."
        return f"It is {time_text} on {date_text}."

    def _execute_simple_voice_command(self, command: str) -> dict[str, Any] | None:
        """Execute only already-supported, low-risk app/mode intents."""
        intent = self.parse_mode_intent(command)
        if intent:
            return self.send_message(command)
        import re
        if self._is_time_query(command):
            answer = self._time_answer(command)
            self.add_notification("JARVIS", answer, "success")
            self._speak_voice_text(answer)
            return {"ok": True, "intent": "time", "answer": answer}
        match = re.fullmatch(r"(?:please\s+)?(?:open|launch|start)\s+(.+?)\s*", command, flags=re.IGNORECASE)
        if not match:
            return None
        target = match.group(1).strip().lower()
        catalog = self.apps.catalog()
        best_app, best_ratio = None, 0.0
        for app in catalog:
            aliases = {str(app.get("id", "")).lower(), str(app.get("name", "")).lower(), str(app.get("label", "")).lower()}
            aliases.discard("")
            if target in aliases:
                launch_result = self.apps.launch(str(app.get("id")))
                self._notify_launch(launch_result)
                return launch_result.to_dict()
            for alias in aliases:
                import difflib
                ratio = difflib.SequenceMatcher(None, target, alias).ratio()
                if ratio > best_ratio:
                    best_app, best_ratio = app, ratio
        # Self-correct small mishears such as "open notpad" -> notepad.
        if best_app is not None and best_ratio >= 0.8 and len(target) >= 4:
            launch_result = self.apps.launch(str(best_app.get("id")))
            self._notify_launch(launch_result)
            return launch_result.to_dict()
        return None

    def _speak_with_piper(self, text: str) -> bool:
        """Speak with the neural British voice; False if it is unavailable."""
        try:
            if getattr(self.voice, "_use_mock_providers", False):
                return False
            tts = self.voice.tts_provider
            if tts is None or getattr(tts, "provider_id", "") != "piper_tts":
                return False
            config = SpeechSynthesisConfig()
            if not tts.is_initialized:
                tts.initialize(config)
            synthesis = tts.synthesize(text, config)
            if synthesis.status.value != "success" or not synthesis.segments:
                return False
            duration = sum(
                len(segment.audio_data) / max(1, int(segment.sample_rate) * int(segment.channels) * 2)
                for segment in synthesis.segments
            )
            self._voice_speaking_until = time.monotonic() + duration + 0.6
            from jarvis_core.voice.providers import play_audio_segment
            for segment in synthesis.segments:
                if self._speech_cancel.is_set():
                    break
                play_audio_segment(segment)
            return True
        except Exception:
            return False

    def _speak_with_sapi(self, text: str) -> bool:
        """Speak with the built-in Windows voice: instant, no model to load.

        Speech is started asynchronously on this thread and polled, so a
        spoken "mute" can purge the current sentence immediately.
        """
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            try:
                speaker = win32com.client.Dispatch("SAPI.SpVoice")
                speaker.Volume = 100
                speaker.Rate = 3
                if not text:
                    return True
                speaker.Speak(text, 1)  # SVSFlagsAsync
                while not self._speech_cancel.is_set():
                    if speaker.WaitUntilDone(50):
                        break
                if self._speech_cancel.is_set():
                    try:
                        speaker.Speak("", 2)  # SVSFPurgeBeforeSpeak
                    except Exception:
                        pass
            finally:
                pythoncom.CoUninitialize()
            return True
        except Exception:
            return False

    def _sapi_available(self) -> bool:
        if self._sapi_ok is None:
            self._sapi_ok = self._speak_with_sapi("")
        return bool(self._sapi_ok)

    def _speak_voice_text(self, text: str) -> None:
        """Speak a short reply with the JARVIS voice (Windows SAPI fallback).

        Replies are queued: if JARVIS is still speaking, the new sentence waits
        its turn instead of being dropped (a dropped answer was why a command
        could run but produce no spoken reply).
        """
        text = str(text or "").strip()
        if not text:
            return
        with self._voice_speak_lock:
            self._speech_cancel.clear()
            self._voice_speak_queue.append(text)
            if self._voice_ack_thread and self._voice_ack_thread.is_alive():
                return
            self._voice_ack_thread = threading.Thread(
                target=self._voice_speak_worker, name="jarvis-voice-ack", daemon=True
            )
            self._voice_ack_thread.start()

    def _voice_speak_worker(self) -> None:
        while True:
            with self._voice_speak_lock:
                if not self._voice_speak_queue:
                    return
                text = self._voice_speak_queue.pop(0)
            self._voice_last_spoken_text = text
            words = max(1, len(text.split()))
            # The mic keeps listening while we speak, so ignore the echo of
            # JARVIS's own voice instead of treating it as a command.
            self._voice_speaking_until = time.monotonic() + 0.35 * words + 1.0
            try:
                if self._speak_with_piper(text):
                    if not self._speech_cancel.is_set():
                        self._voice_speaking_until = max(self._voice_speaking_until, time.monotonic() + 0.4)
                        self.bus.publish(Event(topic="VOICE_PLAYBACK_COMPLETED", payload={"text": text}, source="voice-runtime"))
                    continue
                if self._speak_with_sapi(text):
                    if not self._speech_cancel.is_set():
                        self._voice_speaking_until = max(self._voice_speaking_until, time.monotonic() + 0.4)
                        self.bus.publish(Event(topic="VOICE_PLAYBACK_COMPLETED", payload={"text": text}, source="voice-runtime"))
                    continue
                raise RuntimeError("No speech output available")
            except Exception as exc:
                self._voice_speaking_until = 0.0
                self.add_notification("Voice output unavailable", str(exc), "warn")

    def _voice_devices(self) -> dict[str, Any]:
        """Get available audio input devices."""
        try:
            devices = self.voice.get_available_audio_devices()
            return {
                "ok": True,
                "devices": devices,
            }
        except Exception as e:
            return {
                "ok": False,
                "error": str(e),
            }

    def _voice_status(self) -> dict[str, Any]:
        status = self.voice.get_status()
        active = self.voice.active_session
        providers = status.get("providers", {})
        return {
            "ok": True,
            "controller": status,
            "active_session": {
                "session_id": active.session_id,
                "state": active.state_machine.state.value,
                "created_at": active.created_at,
                "started_at": active.started_at,
                "completed_at": active.completed_at,
                "error": active.error,
                "transcription": active.transcription.text if active.transcription else "",
                "partial_transcription": active.partial_transcription,
                "response": active.response.text if active.response else "",
                "surface": getattr(active, "surface", self._voice_active_surface),
            } if active else None,
            "mock": self.voice._use_mock_providers,
            "providers": providers,
            "provider_errors": dict(self._voice_provider_errors),
            "last_error": self._voice_last_error,
            "last_transcript": self._voice_last_transcript,
            "partial_transcript": self._voice_last_partial,
            "last_sequence": self._voice_last_sequence,
            "last_transcript_id": self._voice_last_transcript_id,
            "last_result": self._voice_last_result,
            "command_armed": self._voice_command_armed,
            "active_mode": self.active_mode,
            "microphone_enabled": self.mic,
            "voice_ready": bool(
                providers.get("audio") == "wasapi_audio_input"
                and providers.get("stt") == "vosk_stt"
                and not self.voice._use_mock_providers
            ),
        }

    def send_message(self, text: str, session_id: str | None = None) -> dict[str, Any]:
        """Record a turn in the conversation store and answer honestly.

        Every user message and every assistant reply is appended to the
        active conversation session, so the dashboard can list, reopen and
        continue conversations after a restart. The returned dict is
        authoritative for the UI: when no Thinking engine is connected the
        response states exactly that instead of pretending an answer was
        produced.
        """
        body = str(text if text is not None else "").strip()
        if not body:
            raise ValueError("send_message requires 'text'")
        resolved = self.sessions.resolve_id(session_id)
        self.sessions.append(resolved, "user", body)
        result = self._respond_to_message(body)
        reply = result.get("text") if isinstance(result, dict) else None
        if isinstance(reply, str) and reply.strip():
            self.sessions.append(resolved, "assistant", reply)
        if isinstance(result, dict):
            result.setdefault("sessionId", resolved)
        return result

    def _respond_to_message(self, text: str) -> dict[str, Any]:
        """Produce the honest answer for one user message (no persistence)."""
        # Check for mode change intent first
        intent = self.parse_mode_intent(text)
        if intent and intent.get("mode"):
            mode = intent["mode"]
            query = intent.get("query", "")
            result = self.set_mode(mode, query=query)
            # Return enhanced result for mode changes
            if result.get("ok"):
                return {
                    "ok": True,
                    "modeActivated": True,
                    "result": {"modeActivated": True},
                    "mode": mode,
                    "modeQuery": query,
                    "state": result.get("state", {}),
                }
            return result

        # Basic local answers work without the Thinking engine.
        if self._is_mute_command(text):
            self._mute_voice()
            return {"text": "Muted. Click the mic to listen again.", "ok": True, "intent": "mute"}
        if self._is_time_query(text):
            answer = self._time_answer(text)
            self.add_notification("JARVIS", answer, "success")
            return {"text": answer, "ok": True, "intent": "time", "answer": answer}
        if self._is_open_command(text):
            result = self._execute_simple_voice_command(text)
            if result is not None:
                return {"text": f"Opening {text.split(maxsplit=1)[-1]}.", "ok": True, "intent": "launch", "result": result}

        self.bus.publish(Event(topic="USER_MESSAGE", payload={"text": text}, source="runtime"))
        capabilities = self.snapshot()["capabilities"]
        if capabilities.get("thinking"):
            # Not reachable today — Stage 3 will implement the response.
            return {"text": "Thinking engine connected.", "ok": True}
        return {
            "text": (
                "JARVIS cannot answer yet: the AI reasoning engine (Thinking stage) "
                "is not connected. Your message was received by the runtime, but no "
                "assistant response was produced."
            ),
            "ok": False,
            "reason": "no_ai_backend",
        }

    def _voice_diagnostic(self) -> dict[str, Any]:
        """Report voice provider readiness without probing unrelated COM APIs."""
        from jarvis_core.voice.providers import WASAPI_AVAILABLE, VOSK_AVAILABLE, PIPER_AVAILABLE
        status = self.voice.get_status()
        providers = status.get("providers", {})
        audio_devices: list[dict[str, Any]] = []
        device_error = None
        if WASAPI_AVAILABLE:
            try:
                audio_devices = self.voice.get_available_audio_devices()
            except Exception as exc:
                device_error = str(exc)
        # JarvisRuntime injects providers through the primary constructor
        # arguments, so inspect those authoritative references first. The
        # legacy provider slots remain supported for older integrations.
        audio_provider = getattr(self.voice, "_audio_provider", None) or getattr(self.voice, "_wasapi_audio_provider", None)
        stt_provider = getattr(self.voice, "_stt_provider", None) or getattr(self.voice, "_vosk_stt_provider", None)
        tts_provider = getattr(self.voice, "_tts_provider", None) or getattr(self.voice, "_piper_tts_provider", None)
        return {
            "ok": True,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "platform": platform.platform(),
            "windows_audio": {
                "backend": "PortAudio / Windows WASAPI",
                "sounddevice_available": WASAPI_AVAILABLE,
                "device_enumeration": "success" if audio_devices else ("failed" if device_error else "no_input_devices"),
                "devices_found": len(audio_devices),
                "devices": audio_devices,
                "error": device_error,
            },
            "wasapi": {
                "available": WASAPI_AVAILABLE,
                "provider_id": providers.get("audio"),
                "initialized": bool(getattr(audio_provider, "is_initialized", False)),
                "capturing": bool(getattr(audio_provider, "is_capturing", False)),
            },
            "vosk": {
                "package_available": VOSK_AVAILABLE,
                "provider_id": providers.get("stt"),
                "initialized": bool(getattr(stt_provider, "is_initialized", False)),
                "model_path": str(getattr(stt_provider, "_model_path", "") or "") or None,
                "model_path_exists": bool(getattr(stt_provider, "_model_path", None) and os.path.isdir(str(stt_provider._model_path))),
                "error": self._voice_provider_errors.get("stt"),
            },
            "piper": {
                "package_available": PIPER_AVAILABLE,
                "provider_id": providers.get("tts"),
                "initialized": bool(getattr(tts_provider, "is_initialized", False)),
                "model_path": str(getattr(tts_provider, "_model_path", "") or "") or None,
                "model_path_exists": bool(getattr(tts_provider, "_model_path", None) and os.path.isfile(str(tts_provider._model_path))),
                "output_backend": "PortAudio / Windows WASAPI",
                "error": self._voice_provider_errors.get("tts"),
            },
            "providers": providers,
            "provider_errors": dict(self._voice_provider_errors),
            "mock_mode": self.voice._use_mock_providers,
            "microphone_enabled_in_jarvis": self.mic,
            "hardware_capture_verified": False,
            "note": "Device enumeration and model initialization do not replace a physical test recording and transcription.",
        }

    def start(self) -> None:
        with self.lock:
            if self.lifecycle.state.value == "CREATED":
                self.lifecycle.initialize()
                self.lifecycle.run()
            self._update_resources()
            if self._resource_thread is None or not self._resource_thread.is_alive():
                self._resource_stop.clear()
                self._resource_thread = threading.Thread(target=self._resource_loop, daemon=True, name="jarvis-resource-monitor")
                self._resource_thread.start()
            if self.news_enabled:
                self.news_service.start()
            # Load the neural voice in the background; the window and health
            # endpoint stay responsive while it warms up.
            self._warm_voice_models()

    def stop(self) -> None:
        self._resource_stop.set()
        self.news_service.stop()
        # Shutdown voice controller (handles active session cleanup)
        try:
            self.voice.shutdown()
        except Exception:
            pass
        try:
            if self.lifecycle.state.value not in {"STOPPED", "SHUTTING_DOWN"}:
                self.lifecycle.shutdown()
        except Exception:
            self.lifecycle.force_stop()

    def _resource_loop(self) -> None:
        while not self._resource_stop.wait(2.0):
            self._update_resources()
            self.bus.publish(Event(topic="HEALTH_REPORT", payload={"resources": self.resources.copy()}, source="frontend-runtime"))

    def _update_resources(self) -> None:
        vals = self.resources.copy()
        if psutil is not None:
            try:
                vals["cpu"] = round(float(psutil.cpu_percent(interval=None)), 1)
                vals["ram"] = round(float(psutil.virtual_memory().percent), 1)
                vals["disk"] = round(float(psutil.disk_usage(str(PROJECT_ROOT.anchor or PROJECT_ROOT)).percent), 1)
                bat = psutil.sensors_battery()
                if bat is not None:
                    vals["battery"] = round(float(bat.percent), 1)
            except Exception:
                pass
        # gpu deliberately stays None: psutil exposes no GPU telemetry and
        # no other source exists yet, so the UI shows "–" instead of a fake 0%.
        with self.lock:
            self.resources = vals

    def _on_lifecycle(self, event: Event) -> None:
        payload = event.payload if isinstance(event.payload, dict) else {}
        to = payload.get("to") or event.topic.removeprefix("LIFECYCLE_")
        mapping = {
            "CREATED": "SLEEPING",
            "INITIALIZING": "ACTIVATING",
            "READY": "WAITING",
            "RUNNING": "LISTENING",
            "SHUTTING_DOWN": "DEACTIVATING",
            "STOPPED": "SLEEPING",
            "FAILED": "ERROR",
            "FROZEN": "RECOVERING",
        }
        self.state.set_lifecycle(str(to))
        self.state.set_system_status("ERROR" if str(to) in {"FAILED", "FROZEN"} else "READY")
        self.state.set_feature_availability("frontend", True)
        self.state.set_feature_availability("voice", str(to) in {"READY", "RUNNING"})
        self.state.set_feature_availability("desktop_automation", False)
        self.state.set_feature_availability("thinking", False)
        self.state.set_system_status("READY" if str(to) not in {"FAILED", "FROZEN"} else "ERROR")
        self._high_level_state = mapping.get(str(to), "WAITING")

    @property
    def high_level_state(self) -> str:
        if getattr(self, "standby", False):
            return "SLEEPING"
        return getattr(self, "_high_level_state", "WAITING")

    def health_check(self):
        from jarvis_core.health import HealthReport
        return HealthReport(status="HEALTHY", components={"core": "HEALTHY"}, checks_count=1)

    def frontend_health_check(self):
        from jarvis_core.health import HealthReport
        return HealthReport(status="HEALTHY", components={"frontend": "HEALTHY"}, checks_count=1)

    def add_notification(self, title: str, message: str, level: str = "info",
                         source: str = "general") -> dict[str, Any]:
        """Queue a notification. News-originated ones are opt-in.

        Automatic news notifications are disabled by default
        (``newsNotificationsEnabled`` is False). Only news-sourced notices
        are filtered: reminders, errors, voice and system messages still
        arrive exactly as before.
        """
        if source == "news" and not bool(self.settings.get("newsNotificationsEnabled", False)):
            return {"id": "", "title": title, "message": message, "level": level,
                    "time": datetime.now(timezone.utc).isoformat(),
                    "source": source, "suppressed": True}
        item = {"id": uuid.uuid4().hex, "title": title, "message": message,
                "level": level, "source": source,
                "time": datetime.now(timezone.utc).isoformat()}
        with self.lock:
            self.notifications.insert(0, item)
            self.notifications = self.notifications[:30]
        self.bus.publish(Event(topic="UI_NOTIFICATION", payload=item, source="frontend-runtime"))
        return item

    def apply_setting(self, key: str, value: Any) -> None:
        if key not in DEFAULT_SETTINGS:
            return
        with self.lock:
            self.settings[key] = bool(value)
            _save_json(SETTINGS_FILE, self.settings)
            if key == "mic":
                self.mic = bool(value)
        if key == "mic" and not bool(value):
            active = self.voice.active_session
            if active is not None:
                try:
                    self.voice.cancel_session(active.session_id, "microphone_permission_disabled")
                except Exception:
                    pass

    def replace_tasks(self, tasks: dict[str, list[dict[str, Any]]]) -> None:
        with self.lock:
            self.tasks = deepcopy(tasks)
            _save_json(TASKS_FILE, self.tasks)

    def update_task_event(self, event_name: str, payload: dict[str, Any]) -> None:
        # The UI already mutates its local model. The backend reconciles known event shapes.
        with self.lock:
            if event_name in {"taskAdd", "add"}:
                date = str(payload.get("date", ""))
                task = payload.get("task") or {}
                if date and task:
                    self.tasks.setdefault(date, []).append(dict(task))
            elif event_name in {"taskUpdate", "update"}:
                date = str(payload.get("date", ""))
                task = payload.get("task") or {}
                for existing in self.tasks.get(date, []):
                    if existing.get("id") == task.get("id"):
                        existing.update(task)
            elif event_name in {"taskDelete", "delete"}:
                date = str(payload.get("date", ""))
                task_id = payload.get("id")
                self.tasks[date] = [t for t in self.tasks.get(date, []) if t.get("id") != task_id]
            elif event_name in {"taskToggle", "toggle"}:
                date = str(payload.get("date", ""))
                task = payload.get("task") or {}
                for existing in self.tasks.get(date, []):
                    if existing.get("id") == task.get("id"):
                        existing.update(task)
            _save_json(TASKS_FILE, self.tasks)

    def add_bookmark(self, name: str, url: str) -> dict[str, Any]:
        if not name:
            raise ValueError("bookmark_add requires 'name'")
        if not url:
            raise ValueError("bookmark_add requires 'url'")
        if "://" not in url:
            url = "https://" + url
        if not is_safe_url(url):
            raise ValueError("bookmark URL must be a plain http(s) website link")
        with self.lock:
            if any(b["url"] == url for b in self.bookmarks):
                raise ValueError("this website is already in Quick Actions")
            if len(self.bookmarks) >= MAX_BOOKMARKS:
                raise ValueError(f"Quick Actions website limit reached ({MAX_BOOKMARKS})")
            bookmark = {"id": uuid.uuid4().hex[:8], "name": name[:40], "url": url}
            self.bookmarks.append(bookmark)
            _save_json(BOOKMARKS_FILE, self.bookmarks)
        return {"ok": True, "bookmark": bookmark}

    def remove_bookmark(self, bookmark_id: str) -> dict[str, Any]:
        with self.lock:
            remaining = [b for b in self.bookmarks if b.get("id") != bookmark_id]
            if len(remaining) == len(self.bookmarks):
                raise ValueError("unknown bookmark id")
            self.bookmarks = remaining
            _save_json(BOOKMARKS_FILE, self.bookmarks)
        return {"ok": True}



    def update_bookmark(self, bookmark_id: str, name: str, url: str) -> dict[str, Any]:
        if not bookmark_id:
            raise ValueError("bookmark_update requires 'id'")
        if not name:
            raise ValueError("bookmark_update requires 'name'")
        if not url:
            raise ValueError("bookmark_update requires 'url'")

        # Check for dangerous protocols before normalizing
        url_lower = url.lower().strip()
        dangerous_protocols = ("javascript:", "data:", "file:", "vbscript:", "mailto:")
        if any(url_lower.startswith(proto) for proto in dangerous_protocols):
            raise ValueError("bookmark URL must be a plain http(s) website link")

        if "://" not in url:
            url = "https://" + url
        if not is_safe_url(url):
            raise ValueError("bookmark URL must be a plain http(s) website link")
        with self.lock:
            bookmark_index = -1
            for i, b in enumerate(self.bookmarks):
                if b.get("id") == bookmark_id:
                    bookmark_index = i
                    break
            if bookmark_index == -1:
                raise ValueError("unknown bookmark id")
            # Check if another bookmark already has this URL
            if any(b["url"] == url for i, b in enumerate(self.bookmarks) if i != bookmark_index):
                raise ValueError("this website is already in Quick Actions")
            # Normalize URL
            if "://" not in url:
                url = "https://" + url
            if not is_safe_url(url):
                raise ValueError("bookmark URL must be a plain http(s) website link")
            # Update the bookmark
            self.bookmarks[bookmark_index] = {
                "id": bookmark_id,
                "name": name[:40],
                "url": url
            }
            _save_json(BOOKMARKS_FILE, self.bookmarks)
        return {"ok": True, "bookmark": self.bookmarks[bookmark_index]}

    def open_file(self, path: str) -> dict[str, Any]:
        if not path:
            raise ValueError("open_file requires 'path'")

        # Resolve path
        path_obj = Path(path).expanduser().resolve()

        # Check if file exists
        if not path_obj.exists():
            raise ValueError(f"file not found: {path}")

        if not path_obj.is_file():
            raise ValueError(f"path is not a file: {path}")

        # Restrict to allowed directories (prevent arbitrary filesystem access)
        # Allowed: user's home directory, project directory, and common user folders
        allowed_roots = [
            Path.home(),
            PROJECT_ROOT,
        ]
        # Add common user folders on Windows
        if os.name == "nt":
            for env_var in ("USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
                env_path = os.environ.get(env_var)
                if env_path:
                    try:
                        allowed_roots.append(Path(env_path).resolve())
                    except Exception:
                        pass
        # Check if path is under any allowed root
        path_allowed = any(
            path_obj.is_relative_to(root) for root in allowed_roots
        )
        if not path_allowed:
            raise ValueError(f"file access denied: path not in allowed directories")

        # Check extension against safe allowlist
        extension = path_obj.suffix.lower()
        if not extension:
            raise ValueError("file has no extension: not allowed")

        # Allowed extensions - non-executable document types
        allowed_extensions = {
            # Documents
            ".txt", ".md", ".pdf", ".doc", ".docx", ".odt", ".rtf", ".tex",
            # Spreadsheets
            ".csv", ".xls", ".xlsx", ".ods", ".tsv",
            # Presentations
            ".ppt", ".pptx", ".odp",
            # Images
            ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".tif", ".webp", ".svg", ".ico",
            # Audio
            ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac",
            # Video
            ".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v",
            # Archives
            ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2",
            # Code/Config (viewable, not executable)
            ".json", ".xml", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".toml",
            ".log",
            # Other
            ".md", ".rst", ".adoc", ".org",
        }

        if extension not in allowed_extensions:
            raise ValueError(f"file extension '{extension}' is not allowed")

        # Try to open the file using the OS default application
        try:
            if os.name == "nt":  # Windows
                os.startfile(str(path_obj))
            else:
                # Linux/macOS fallback
                import subprocess
                subprocess.Popen(["xdg-open", str(path_obj)])
        except Exception as e:
            raise ValueError(f"failed to open file: {e}")

        return {"ok": True, "path": str(path_obj)}

    def set_mode(self, mode: str, query: str = "") -> dict[str, Any]:
        valid_modes = {"normal", "combat", "deep_research"}
        if mode not in valid_modes:
            raise ValueError(f"invalid mode: {mode}. Valid modes: {', '.join(valid_modes)}")
        with self.lock:
            self.active_mode = mode
            self._mode_query = query
        self.bus.publish(Event(topic="MODE_CHANGE", payload={"mode": mode, "query": query}, source="runtime"))
        return {"ok": True, "result": {"modeActivated": True}, "state": {"activeMode": mode, "modeQuery": query}}

    def exit_mode(self) -> dict[str, Any]:
        return self.set_mode("normal")

    def activate_mode(self, mode: str, query: str = "") -> dict[str, Any]:
        """Activate a mode programmatically (used by UI mode buttons)."""
        return self.set_mode(mode, query=query)

    @staticmethod
    def parse_mode_intent(text: str) -> dict | None:
        """Parse natural language text for mode change intent.
        
        Returns a dict with 'mode' and 'query' keys, or None if no mode intent detected.
        """
        text_lower = text.lower().strip()
        
        # First priority: exit/normal phrases (anywhere in text)
        exit_phrases = [
            "exit combat mode", "exit deep research mode", "exit combat", "exit research", 
            "exit mode", "exit_mode", "leave mode", "normal mode", 
            "back to normal", "return to normal mode"
        ]
        for phrase in exit_phrases:
            pos = text_lower.find(phrase)
            if pos >= 0:
                return {"mode": "normal", "query": ""}
        
        # Second priority: find last occurring specific mode phrase
        mode_patterns = [
            ("combat", ["combat mode", "enter combat", "switch to combat", "combat"]),
            ("deep_research", ["deep research mode", "deep research", "research mode", "enter research", "switch to research"]),
        ]
        
        last_match = None
        last_pos = -1
        matched_mode = None
        
        for mode, phrases in mode_patterns:
            for phrase in phrases:
                pos = text_lower.rfind(phrase)
                if pos > last_pos:
                    last_pos = pos
                    last_match = phrase
                    matched_mode = mode
        
        if matched_mode is None:
            return None
        
        # Extract query: text after the matched phrase
        query = ""
        if last_match and last_pos >= 0:
            after = text_lower[last_pos + len(last_match):].strip()
            after = after.lstrip(" ,:;")
            # Strip common connector words
            for connector in ("and ", "to ", "for ", "on ", "about "):
                if after.startswith(connector):
                    after = after[len(connector):]
                    break
            if after:
                query = text[last_pos + len(last_match):].strip().lstrip(" ,:;")
                # Apply same connector stripping to original case query
                for connector in ("and ", "to ", "for ", "on ", "about "):
                    if query.lower().startswith(connector):
                        query = query[len(connector):]
                        break
        
        return {"mode": matched_mode, "query": query}


    def action(self, action: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Execute a UI command. Returns a result dict when an operation ran.

        Raises ValueError for malformed or unsupported requests so the
        server can answer 400 instead of silently doing nothing.
        """
        if action == "mic":
            self.mic = bool(payload.get("active"))
            self.state.set_feature_availability("voice", self.mic)
            # Mic and screen-share settings persist so the settings UI and
            # the header/footer toggles stay one source of truth.
            self.apply_setting("mic", self.mic)
            self.bus.publish(Event(topic="MIC_TOGGLE", payload={"active": self.mic}, source="frontend"))
        elif action == "screen_share":
            self.screen_share = bool(payload.get("active"))
            self.apply_setting("screenShare", self.screen_share)
            self.bus.publish(Event(topic="SCREEN_SHARE_TOGGLE", payload={"active": self.screen_share}, source="frontend"))
        elif action == "split_screen":
            self.split_screen = bool(payload.get("active"))
        elif action == "nav":
            self.current_nav = str(payload.get("id", "home"))
            self.bus.publish(Event(topic="NAV_CHANGE", payload=payload, source="frontend"))
        elif action == "show_sidebar":
            result = self._forward_to_activation("show")
            if result is None:
                self.sidebar_open = True
                self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": True}, source="frontend"))
                return {"ok": False, "reason": "activation component unavailable", "open": True}
            self.sidebar_open = bool(result.get("open"))
            self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": self.sidebar_open}, source="frontend"))
            return {"ok": True, "forwarded": True,
                    "open": self.sidebar_open,
                    "reason": result.get("reason")}
        elif action == "hide_sidebar":
            result = self._forward_to_activation("hide")
            if result is None:
                self.sidebar_open = False
                self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": False}, source="frontend"))
                return {"ok": False, "reason": "activation component unavailable", "open": False}
            self.sidebar_open = bool(result.get("open"))
            self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": self.sidebar_open}, source="frontend"))
            return {"ok": True, "forwarded": True,
                    "open": self.sidebar_open,
                    "reason": result.get("reason")}
        elif action == "sidebar":
            # Legacy toggle: forward to the authoritative close/open operation.
            target = "hide" if self.sidebar_open else "show"
            result = self._forward_to_activation(target)
            if result is not None:
                self.sidebar_open = bool(result.get("open"))
            else:
                self.sidebar_open = not self.sidebar_open
            self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": self.sidebar_open}, source="frontend"))
            return {"ok": result is not None, "forwarded": result is not None,
                    "open": self.sidebar_open}
        elif action == "settings":
            self.apply_setting(str(payload.get("key")), payload.get("value"))
        elif action == "assistant_standby":
            self.standby = bool(payload.get("standby"))
            self.bus.publish(Event(topic="UI_STANDBY", payload={"standby": self.standby}, source="frontend"))
        elif action == "send_message":
            text = str(payload.get("text", "")).strip()
            if not text:
                raise ValueError("send_message requires 'text'")
            return self.send_message(text, payload.get("session_id"))
        elif action == "sessions_list":
            return self.sessions.list(
                str(payload.get("q", "") or ""),
                payload.get("limit", 20),
                payload.get("offset", 0),
            )
        elif action == "sessions_get":
            return self.sessions.get(
                str(payload.get("session_id", "") or ""),
                payload.get("limit", 50),
                payload.get("before"),
            )
        elif action == "sessions_new":
            return self.sessions.create(
                str(payload.get("title", "") or ""),
                str(payload.get("mode", self.active_mode) or self.active_mode),
            )
        elif action == "sessions_activate":
            return self.sessions.activate(str(payload.get("session_id", "") or ""))
        elif action == "sessions_rename":
            return self.sessions.rename(
                str(payload.get("session_id", "") or ""),
                str(payload.get("title", "") or ""),
            )
        elif action == "sessions_delete":
            return self.sessions.delete(str(payload.get("session_id", "") or ""))
        elif action == "cancel_turn":
            self.bus.publish(Event(topic="CANCEL_TURN", payload={"reason": "user"}, source="frontend"))
        elif action == "voice_start":
            return self._voice_start(payload)
        elif action == "voice_stop":
            return self._voice_stop(payload)
        elif action == "voice_cancel":
            return self._voice_cancel(payload)
        elif action == "voice_status":
            return self._voice_status()
        elif action == "voice_devices":
            return self._voice_devices()
        elif action == "voice_diagnostic":
            return self._voice_diagnostic()
        elif action.startswith("task_"):
            self.update_task_event(action.removeprefix("task_"), payload)
        elif action == "launch_app":
            app_id = str(payload.get("app_id", "")).strip()
            if not app_id:
                raise ValueError("launch_app requires 'app_id'")
            result = self.apps.launch(app_id)
            self._notify_launch(result)
            return result.to_dict()
        elif action == "open_url":
            url, label = self._resolve_open_url(payload)
            result = self.apps.open_url(url, label)
            self._notify_launch(result)
            return result.to_dict()
        elif action == "notification":
            self.add_notification(
                str(payload.get("title") or "JARVIS"),
                str(payload.get("message") or ""),
                str(payload.get("level") or "info"),
            )
        elif action == "bookmark_add":
            return self.add_bookmark(
                str(payload.get("name", "")).strip(),
                str(payload.get("url", "")).strip(),
            )
        elif action == "bookmark_remove":
            return self.remove_bookmark(str(payload.get("id", "")))

        elif action == "bookmark_update":
            return self.update_bookmark(
                str(payload.get("id", "")),
                str(payload.get("name", "")).strip(),
                str(payload.get("url", "")).strip(),
            )
        elif action == "open_file":
            return self.open_file(str(payload.get("path", "")).strip())
        elif action == "set_mode":
            result = self.set_mode(str(payload.get("mode", "")).strip(), query=str(payload.get("query", "")).strip())
            if result.get("ok"):
                return {"ok": True, "modeActivated": True, "result": {"modeActivated": True}, "state": result.get("state", {})}
            return result
        elif action == "exit_mode":
            result = self.set_mode("normal")
            if result.get("ok"):
                return {"ok": True, "modeActivated": True, "result": {"modeActivated": True}, "state": result.get("state", {})}
            return result
        elif action == "activate_mode":
            result = self.activate_mode(
                str(payload.get("mode", "")).strip(),
                str(payload.get("query", "")).strip(),
            )
            if result.get("ok"):
                return {"ok": True, "modeActivated": True, "result": {"modeActivated": True}, "state": result.get("state", {})}
            return result
        elif action == "mode_event":
            event_type = str(payload.get("event_type", ""))
            event_payload = payload.get("payload", {})
            event_payload = event_payload if isinstance(event_payload, dict) else {}
            text = str(event_payload.get("text") or event_payload.get("query") or "").strip()
            if event_type == "combat:command-submit" and text:
                self.bus.publish(Event(topic="MODE_COMMAND_RECEIVED", payload={"mode": "combat", "text": text, "source": "mode-ui"}, source="runtime"))
                return {"ok": True, "received": True, "mode": "combat", "text": text, "execution": "not_configured"}
            if event_type in {"ui:research:start", "research:query-submit"} and text:
                self.bus.publish(Event(topic="MODE_COMMAND_RECEIVED", payload={"mode": "deep_research", "text": text, "source": "mode-ui"}, source="runtime"))
                return {"ok": True, "received": True, "mode": "deep_research", "text": text, "research_backend": "demo_only"}
            if event_type.startswith("combat:") or event_type.startswith("research:") or event_type.startswith("ui:research:"):
                return {"ok": True, "received": True, "mode": self.active_mode, "state": self.snapshot()}
            return {"ok": True, "modeActivated": False, "state": self.snapshot()}
        elif action in {"panel", "news_filter", "quick_access", "quick_action"}:
            self.bus.publish(Event(topic=action.upper(), payload=payload, source="frontend"))
        else:
            raise ValueError(f"unsupported action: {action}")
        return None

    def _notify_launch(self, result) -> None:
        if result.ok:
            self.add_notification(result.label or result.app, result.detail or "Started", "success")
        else:
            self.add_notification(f"{result.label or result.app} — not started", result.detail or result.error, "error")

    def _resolve_open_url(self, payload: dict[str, Any]) -> tuple[str, str]:
        service = str(payload.get("service", ""))
        query = str(payload.get("query", "")).strip()
        if service == "youtube":
            return youtube_url(), "YouTube"
        if service == "youtube_search":
            if not query:
                raise ValueError("youtube_search requires a 'query'")
            return youtube_search_url(query), "YouTube search"
        if service == "web_search":
            return (web_search_url(query) if query else "https://www.google.com/"), "Web search"
        url = str(payload.get("url", "")).strip()
        if not url:
            raise ValueError("open_url requires 'service' or 'url'")
        if not is_safe_url(url):
            raise ValueError(f"unsupported URL scheme: only http/https can be opened")
        return url, str(payload.get("label") or "Website")

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            news_snap = self.news_service.snapshot()
            news_items = news_snap["items"] or deepcopy(DEFAULT_NEWS)
            voice_status = self.voice.get_status()
            active_voice = self.voice.active_session
            return {
                "lifecycle": self.lifecycle.state.value,
                "high_level_state": self.high_level_state,
                "resources": dict(self.resources),
                "tasks": deepcopy(self.tasks),
                "news": news_items,
                "newsStatus": news_snap["status"],
                "panels": news_snap["panels"],
                "weather": news_snap["weather"],
                "bookmarks": deepcopy(self.bookmarks),
                "notifications": deepcopy(self.notifications),
                "mic": self.mic,
                "screenShare": self.screen_share,
                "splitScreen": self.split_screen,
                "sidebarOpen": self.sidebar_open,
                "currentNav": self.current_nav,
                "currentPanel": self.current_panel,
                "settings": deepcopy(self.settings),
                "standby": self.standby,
                "sessionId": self._session_id,
                "sessionsActiveId": self.sessions.active_id(),
                "apps": self.apps.catalog(),
                "capabilities": {
                    "frontend": True,
                    "core": True,
                    "app_launch": True,
                    "browser_open": True,
                    "voice_capture": bool(self.voice.get_status().get("providers", {}).get("audio") == "wasapi_audio_input" and self.voice.get_status().get("providers", {}).get("stt") == "vosk_stt"),
                    "screen_share_capture": True,
                    "speech_to_text": bool(self.voice.get_status().get("providers", {}).get("stt") == "vosk_stt"),
                    "thinking": False,
                    "desktop_automation": False,
                    "browser_automation": False,
                    "news_feed": news_snap["status"] == "ok",
                    "weather_feed": bool(news_snap["weather"]),
                },
                "voice": {
                    "enabled": self.mic,
                    "mock": self.voice._use_mock_providers,
                    "active_session_id": voice_status.get("active_session_id"),
                    "active_session_state": voice_status.get("active_session_state"),
                    "providers": voice_status.get("providers"),
                },
                "platform": platform.platform(),
                "startedAt": self.started_at,
                "activeMode": self.active_mode,
                "modeQuery": getattr(self, "_mode_query", ""),
                "modeCapabilities": {
                    "liveResearch": False
                }
            }


def parse_mode_intent(text: str) -> str | None:
    """Module-level wrapper for backward compatibility with tests."""
    return JarvisRuntime.parse_mode_intent(text)
