"""Architectural boundaries for the JARVIS Core.

This module is the single source of truth for what Core is allowed to
depend on, and what must never enter Core.

``scripts/audit_boundaries.py`` enforces these rules mechanically.
If a future stage needs an exception, the exception must be recorded
here, with a reason, and re-approved -- not silently added to a module.
"""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Modules Core is ALLOWED to import.
# ---------------------------------------------------------------------------
# Stdlib only, plus the small set of foundation libraries that are
# deliberately part of the Core contract.  Anything not listed here is
# forbidden and must be moved out of Core (into a feature, an automation
# layer, an interaction layer, or a future implementation module).
ALLOWED_IMPORTS: Final[frozenset[str]] = frozenset(
    {
        # --- standard library (Python 3.12) ---
        "__future__",
        "abc",
        "asyncio",
        "collections",
        "contextlib",
        "copy",
        "dataclasses",
        "datetime",
        "enum",
        "functools",
        "hashlib",
        "inspect",
        "io",
        "json",
        "logging",
        "operator",
        "os",
        "pathlib",
        "re",
        "signal",
        "sqlite3",
        "ssl",
        "struct",
        "sys",
        "threading",
        "time",
        "tomllib",
        "traceback",
        "types",
        "typing",
        "uuid",
        "warnings",
        "weakref",
        # --- third-party foundation libraries deliberately part of Core ---
        "pydantic",
        "structlog",
        "yaml",
        # --- JARVIS internal (same package only) ---
        "jarvis_core",
    }
)

# Explicit list of public Core modules that may be imported.  Anything
# under ``jarvis_core.*`` that is not listed here is rejected by
# ``is_allowed()``.
ALLOWED_CORE_MODULES: Final[frozenset[str]] = frozenset(
    {
        "jarvis_core.boundaries",
        "jarvis_core.config",
        "jarvis_core.events",
        "jarvis_core.health",
        "jarvis_core.lifecycle",
        "jarvis_core.logging",
        "jarvis_core.memory",
        "jarvis_core.registry",
        "jarvis_core.security",
        "jarvis_core.state",
    }
)

# ---------------------------------------------------------------------------
# Modules Core is FORBIDDEN from importing.
# ---------------------------------------------------------------------------
# Each entry is (module-prefix, reason).  These belong to later stages.
FORBIDDEN_IMPORTS: Final[dict[str, str]] = {
    # --- UI / frontend ---
    "PyQt": "UI framework; belongs to Stage 1 Frontend, not Core",
    "PySide": "UI framework; belongs to Stage 1 Frontend, not Core",
    "tkinter": "UI toolkit; belongs to Stage 1 Frontend, not Core",
    "wx": "UI framework; belongs to Stage 1 Frontend, not Core",
    "flask": "web server; belongs to a future service layer, not Core",
    "fastapi": "web server; belongs to a future service layer, not Core",
    "pywebview": "desktop shell; belongs to Stage 1 Frontend, not Core",
    # --- voice / interaction ---
    "speech_recognition": "speech-to-text; belongs to Stage 2 Interaction",
    "whisper": "speech-to-text model; belongs to Stage 2 Interaction",
    "pyttsx3": "text-to-speech; belongs to Stage 2 Interaction",
    "espeak": "text-to-speech; belongs to Stage 2 Interaction",
    "sounddevice": "audio capture; belongs to Stage 2 Interaction",
    "soundfile": "audio I/O; belongs to Stage 2 Interaction",
    "vosk": "speech-to-text; belongs to Stage 2 Interaction",
    # --- Windows automation ---
    "pyautogui": "mouse/keyboard automation; forbidden in Core",
    "pywinauto": "Windows UI automation; belongs to Stage 4 Automation",
    "comtypes": "COM automation; belongs to Stage 4 Automation",
    "pypiwin32": "Windows API; belongs to Stage 4 Automation, never Core",
    "win32": "Windows API; belongs to Stage 4 Automation, never Core",
    "pywin32": "Windows API; belongs to Stage 4 Automation, never Core",
    "mss": "screen capture; belongs to Stage 4 Automation",
    "mouseinfo": "mouse inspection; belongs to Stage 4 Automation",
    "keyboard": "global keyboard hooking; belongs to Stage 2/4, never Core",
    "opencv": "vision; belongs to a future perception layer, not Core",
    "cv2": "vision; belongs to a future perception layer, not Core",
    # --- browser / network ---
    "selenium": "browser automation; belongs to Stage 4 Automation",
    "playwright": "browser automation; belongs to Stage 4 Automation",
    "websockets": "realtime transport; belongs to a future service layer",
    "aiohttp": "HTTP client/server; belongs to a future service layer",
    "requests": "HTTP client; belongs to a future service layer",
    "httpx": "HTTP client; belongs to a future service layer",
    "urllib3": "HTTP transport; belongs to a future service layer",
    # --- AI / model providers ---
    "openai": "cloud AI provider; optional, never part of Core",
    "anthropic": "cloud AI provider; optional, never part of Core",
    "transformers": "model runtime; optional, never part of Core",
    "torch": "model runtime; optional, never part of Core",
    "tensorflow": "model runtime; optional, never part of Core",
    # --- feature-specific business logic ---
    "youtube_dl": "feature-specific; belongs to a feature module",
    "yt_dlp": "feature-specific; belongs to a feature module",
    "spotipy": "feature-specific; belongs to a feature module",
    "sqlite": "database driver; use stdlib sqlite3 in Core",
}

# ---------------------------------------------------------------------------
# Submodules that are internal to Core and may not be imported by name from
# outside the package except through the documented public interface.
# Internal modules that are part of the Core package but are not part of
# the public API surface.  This set is informational; the real constraint
# is that anything under jarvis_core.* is only importable from within
# the package.  There is no "_secrets" module -- it was a placeholder.
INTERNAL_MODULES: Final[frozenset[str]] = frozenset(
    {
        "jarvis_core.boundaries",
    }
)


def is_allowed(module_name: str) -> bool:
    """Return True if ``module_name`` may be imported by Core.

    The full module path is checked, not just the top-level package.
    This prevents ``jarvis_core.anything`` from being silently allowed
    just because ``jarvis_core`` is in the allow-list.
    """
    if module_name == "jarvis_core":
        return True
    if module_name.startswith("jarvis_core."):
        # Only known public Core modules are allowed
        return module_name in ALLOWED_CORE_MODULES
    top = module_name.split(".", 1)[0]
    return top in ALLOWED_IMPORTS


def is_forbidden(module_name: str) -> str | None:
    """Return the reason ``module_name`` is forbidden, or None if allowed."""
    for prefix, reason in FORBIDDEN_IMPORTS.items():
        if module_name == prefix or module_name.startswith(prefix + "."):
            return reason
    return None


def assert_core_clean(module_name: str) -> None:
    """Raise ``BoundaryViolation`` if ``module_name`` is forbidden in Core."""
    reason = is_forbidden(module_name)
    if reason is not None:
        raise BoundaryViolation(module_name, reason)


class BoundaryViolation(Exception):
    """Raised when a module imports something Core is not allowed to use."""

    def __init__(self, module_name: str, reason: str) -> None:
        super().__init__(f"{module_name} is forbidden in Core: {reason}")
        self.module_name = module_name
        self.reason = reason