"""Live news + weather feeds for the JARVIS frontend runtime.

Real data only: Google News RSS topic feeds (no API key) and wttr.in
current conditions. All network access is best-effort with short
timeouts; any failure degrades honestly to the labeled system notices
instead of showing stale or fabricated items.
"""

from __future__ import annotations

import hashlib
import json
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Optional
from urllib.request import Request, urlopen

RSS_TOPICS = {
    "Technology": "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en",
    "Science": "https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=en-US&gl=US&ceid=US:en",
    "World": "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en",
    "Financial": "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en",
    "Sports": "https://news.google.com/rss/headlines/section/topic/SPORTS?hl=en-US&gl=US&ceid=US:en",
    "Weather": "https://news.google.com/rss/headlines/section/topic/WEATHER?hl=en-US&gl=US&ceid=US:en",
}

WEATHER_URL = "https://wttr.in/?format=j1"
USER_AGENT = "JARVIS-frontend/1.0"
REFRESH_INTERVAL = 600.0  # 10 minutes


def _fetch_url(url: str, timeout: float) -> Optional[bytes]:
    try:
        req = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception:
        return None


def _time_ago(when: datetime) -> str:
    secs = max(0.0, (datetime.now(timezone.utc) - when).total_seconds())
    if secs < 60:
        return "just now"
    mins = int(secs // 60)
    if mins < 60:
        return f"{mins} min ago"
    hours = int(mins // 60)
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = int(hours // 24)
    return f"{days} day{'s' if days != 1 else ''} ago"


def parse_rss(data: bytes, category: str, limit: int = 8) -> list[dict[str, Any]]:
    """Parse an RSS document into UI news items. Raises ParseError upstream."""
    root = ET.fromstring(data)
    items: list[dict[str, Any]] = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        display = title.rsplit(" - ", 1)[0] if " - " in title else title
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            when = datetime.now(timezone.utc)
        items.append({
            "id": hashlib.sha1(link.encode()).hexdigest()[:12],
            "title": display,
            "timeAgo": _time_ago(when),
            "category": category,
            "_ts": when.timestamp(),
        })
        if len(items) >= limit:
            break
    return items


def fetch_rss(url: str, category: str, limit: int = 8,
              timeout: float = 6.0) -> Optional[list[dict[str, Any]]]:
    data = _fetch_url(url, timeout)
    if data is None:
        return None
    try:
        return parse_rss(data, category, limit)
    except ET.ParseError:
        return None


def fetch_weather(timeout: float = 6.0) -> Optional[dict[str, Any]]:
    data = _fetch_url(WEATHER_URL, timeout)
    if data is None:
        return None
    try:
        doc = json.loads(data.decode("utf-8"))
        cur = doc["current_condition"][0]
        return {
            "ok": True,
            "temp": float(cur["temp_C"]),
            "label": str(cur["weatherDesc"][0]["value"]),
            "feels": float(cur.get("FeelsLikeC", cur["temp_C"])),
            "source": "wttr.in",
        }
    except (KeyError, IndexError, ValueError):
        return None


class NewsService:
    """Background news/weather poller. Never blocks startup."""

    def __init__(
        self,
        rss_fetcher: Optional[Callable[[str, str], Optional[list[dict[str, Any]]]]] = None,
        weather_fetcher: Optional[Callable[[], Optional[dict[str, Any]]]] = None,
        interval: float = REFRESH_INTERVAL,
    ) -> None:
        self._rss = rss_fetcher or fetch_rss
        self._weather = weather_fetcher or fetch_weather
        self._interval = interval
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._items: list[dict[str, Any]] = []
        self._panels: dict[str, list[dict[str, Any]]] = {}
        self.weather: Optional[dict[str, Any]] = None
        self.status = "not_fetched"
        self.last_refresh: Optional[str] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="jarvis-news")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while True:
            self.refresh()
            if self._stop.wait(self._interval):
                return

    def refresh(self) -> None:
        per_cat: dict[str, list[dict[str, Any]]] = {}
        for category, url in RSS_TOPICS.items():
            # A failing feed (SSL error, DNS failure, timeout) must never
            # escape: this runs on the background thread, and an exception
            # there kills the poller and surfaces as an unhandled thread
            # exception in the test suite. The service degrades to the
            # system notices instead.
            try:
                items = self._rss(url, category)
            except Exception:
                # A failing feed (SSL error, DNS failure, timeout) must
                # never escape: this runs on the background thread, and an
                # exception there kills the poller and surfaces as an
                # unhandled thread exception. The service degrades to the
                # "unavailable" state instead.
                self.status = "unavailable"
                self.last_refresh = datetime.now(timezone.utc).isoformat()
                return
            if items:
                per_cat[category] = items
        if per_cat:
            flat = [dict(item) for items in per_cat.values() for item in items]
            flat.sort(key=lambda x: x.get("_ts", 0), reverse=True)
            for item in flat:
                item.pop("_ts", None)
            self._items = flat[:40]
            self._panels = {
                "sports": [dict(i) for i in per_cat.get("Sports", [])],
                "weather": [dict(i) for i in per_cat.get("Weather", [])],
                "technology": [dict(i) for i in per_cat.get("Technology", [])],
                "markets": [dict(i) for i in per_cat.get("Financial", [])],
            }
            self.status = "ok"
            self.last_refresh = datetime.now(timezone.utc).isoformat()
        else:
            self.status = "unavailable"
        try:
            weather = self._weather()
        except Exception:
            weather = None
        if weather:
            self.weather = weather

    def snapshot(self) -> dict[str, Any]:
        return {
            "items": [dict(i) for i in self._items],
            "panels": {k: [dict(i) for i in v] for k, v in self._panels.items()},
            "weather": dict(self.weather) if self.weather else None,
            "status": self.status,
            "lastRefresh": self.last_refresh,
        }
