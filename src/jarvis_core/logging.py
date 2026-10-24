from __future__ import annotations
import logging
from typing import Any, Dict, Optional

_SENSITIVE_KEYS = frozenset({"password", "secret", "token", "key", "api_key", "credential", "auth"})
_SENSITIVE_VALUE_PATTERNS = frozenset({"sk-", "xoxb-", "xoxp-", "ghp_", "glpat-", "bearer ", "basic "})

def mask_sensitive(data: Any) -> Any:
    """Recursively mask sensitive keys and secret-like values.

    Only the sensitive key's value is replaced with "[REDACTED]".
    Sibling keys are preserved.
    """
    if isinstance(data, dict):
        return {
            k: "[REDACTED]" if k.lower() in _SENSITIVE_KEYS else mask_sensitive(v)
            for k, v in data.items()
        }
    if isinstance(data, (list, tuple, set)):
        return type(data)(mask_sensitive(v) for v in data)
    if isinstance(data, str):
        if any(p in data.lower() for p in _SENSITIVE_VALUE_PATTERNS):
            return "[REDACTED]"
    return data

class StructuredLogger:
    def __init__(self, name: str = "jarvis_core") -> None:
        self._name = name
        self._logger = logging.getLogger(name)

    def log(self, level: int, event: str, session_id: Optional[str] = None, task_id: Optional[str] = None, **context: Any) -> Dict[str, Any]:
        cleaned = mask_sensitive(context)
        record = {"module": self._name, "event": event, "session_id": session_id, "task_id": task_id, **cleaned}
        try:
            self._logger.log(level, f"[{self._name}] {event} {cleaned}")
        except Exception: pass
        return record

    def debug(self, event: str, **context: Any) -> Dict[str, Any]: return self.log(logging.DEBUG, event, **context)
    def info(self, event: str, **context: Any) -> Dict[str, Any]: return self.log(logging.INFO, event, **context)
    def warning(self, event: str, **context: Any) -> Dict[str, Any]: return self.log(logging.WARNING, event, **context)
    def error(self, event: str, **context: Any) -> Dict[str, Any]: return self.log(logging.ERROR, event, **context)
