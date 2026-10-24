"""Event / message bus for JARVIS Core.

Modules communicate through the bus instead of importing each other
directly.  A subscriber receives an :class:`Event`; a handler that raises
is isolated so one bad handler cannot corrupt the whole bus.
"""

from __future__ import annotations

import asyncio
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional


@dataclass
class Event:
    """A single structured message on the bus."""

    topic: str
    payload: Any = None
    session_id: Optional[str] = None
    task_id: Optional[str] = None
    source: str = "core"
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "topic": self.topic,
            "source": self.source,
            "session_id": self.session_id,
            "task_id": self.task_id,
            "timestamp": self.timestamp,
            "payload": self.payload,
        }


Handler = Callable[[Event], None]
AsyncHandler = Callable[[Event], Awaitable[None]]


class EventBus:
    """Publish / subscribe event bus with isolated error handling."""

    def __init__(self) -> None:
        self._sync_handlers: Dict[str, List[Handler]] = {}
        self._async_handlers: Dict[str, List[AsyncHandler]] = {}
        self._lock = threading.RLock()
        self._errors: List[Dict[str, Any]] = []
        self._pending_tasks: List[asyncio.Task] = []

    def subscribe(self, topic: str, handler: Handler) -> None:
        with self._lock:
            self._sync_handlers.setdefault(topic, []).append(handler)

    def subscribe_async(self, topic: str, handler: AsyncHandler) -> None:
        with self._lock:
            self._async_handlers.setdefault(topic, []).append(handler)

    def unsubscribe(self, topic: str, handler: Callable[..., Any]) -> bool:
        with self._lock:
            removed = False
            for store in (self._sync_handlers, self._async_handlers):
                if topic in store and handler in store[topic]:
                    store[topic].remove(handler)
                    removed = True
            return removed

    def _dispatch_sync(self, handlers: List[Handler], event: Event) -> None:
        for handler in handlers:
            self._safe_call(handler, event)

    async def _dispatch_async(self, handlers: List[AsyncHandler], event: Event) -> None:
        for handler in handlers:
            await self._safe_call_async(handler, event)

    def publish(self, event: Event) -> None:
        with self._lock:
            sync = list(self._sync_handlers.get(event.topic, []))
            async_handlers = list(self._async_handlers.get(event.topic, []))
        self._dispatch_sync(sync, event)
        if async_handlers:
            # Schedule async handlers without blocking. The caller is
            # responsible for awaiting them if needed.
            try:
                loop = asyncio.get_event_loop()
            except RuntimeError:
                loop = None
            if loop is not None and loop.is_running():
                # Inside a running loop: schedule tasks and track them so
                # callers can drain them later.
                for handler in async_handlers:
                    task = loop.create_task(self._safe_call_async(handler, event))
                    self._pending_tasks.append(task)
            else:
                # No running loop: drive each coroutine to completion so the
                # handler actually runs and cannot be silently dropped.
                for handler in async_handlers:
                    try:
                        asyncio.run(self._safe_call_async(handler, event))
                    except RuntimeError:
                        # Fallback: call synchronously
                        self._safe_call(handler, event)

    async def publish_async(self, event: Event) -> None:
        """Async version that properly awaits all handlers."""
        with self._lock:
            sync = list(self._sync_handlers.get(event.topic, []))
            async_handlers = list(self._async_handlers.get(event.topic, []))
        self._dispatch_sync(sync, event)
        if async_handlers:
            await self._dispatch_async(async_handlers, event)

    def _safe_call(self, handler: Handler, event: Event) -> None:
        try:
            handler(event)
        except Exception as exc:
            self._errors.append(
                {
                    "topic": event.topic,
                    "handler": getattr(handler, "__name__", repr(handler)),
                    "error": repr(exc),
                }
            )

    async def _safe_call_async(self, handler: AsyncHandler, event: Event) -> None:
        try:
            await handler(event)
        except Exception as exc:
            self._errors.append(
                {
                    "topic": event.topic,
                    "handler": getattr(handler, "__name__", repr(handler)),
                    "error": repr(exc),
                }
            )

    @property
    def handler_errors(self) -> List[Dict[str, Any]]:
        return list(self._errors)

    def clear_errors(self) -> None:
        self._errors.clear()

    async def drain_pending(self) -> None:
        """Wait for all pending async handler tasks to complete.

        This prevents silent event dropping: if the application exits
        immediately after publish(), callers can await this method to
        guarantee every scheduled async handler has run.
        """
        tasks = [t for t in self._pending_tasks if not t.done()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._pending_tasks.clear()

    def close(self) -> None:
        with self._lock:
            self._sync_handlers.clear()
            self._async_handlers.clear()
