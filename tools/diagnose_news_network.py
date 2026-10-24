"""Diagnose the news module's network/SSL failure separately.

The news feed is NOT on the sidebar's activation path. This probe proves
whether the failure is a real defect in the news module or an external
network condition (certificate / connectivity), and confirms that the
sidebar does not depend on it.
"""
from __future__ import annotations

import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.news import NewsService, fetch_rss


def main() -> int:
    print("== 1. plain HTTPS to a well-known host ==")
    for url in ("https://news.ycombinator.com/rss",
                "https://feeds.bbci.co.uk/news/rss.xml"):
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                data = r.read()
            print(f"  OK       {url} -> {r.status}, {len(data)} bytes "
                  f"({int((time.monotonic()-t0)*1000)} ms)")
        except urllib.error.HTTPError as exc:
            print(f"  HTTP {exc.code} {url} ({int((time.monotonic()-t0)*1000)} ms)")
        except Exception as exc:
            print(f"  FAILED   {url}: {exc!r} "
                  f"({int((time.monotonic()-t0)*1000)} ms)")

    print()
    print("== 2. the news module's own fetch ==")
    t0 = time.monotonic()
    payload = fetch_rss("https://news.ycombinator.com/rss", "tech")
    print(f"  fetch_rss -> {payload!r:.80} ({int((time.monotonic()-t0)*1000)} ms)")

    print()
    print("== 3. the service degrades instead of failing ==")
    service = NewsService()
    service.start()
    time.sleep(2.0)
    snapshot = service.snapshot()
    print(f"  status  = {snapshot.get('status')}")
    print(f"  items   = {len(snapshot.get('items', []))}")
    for item in snapshot.get("items", [])[:3]:
        print(f"     - {item.get('title')!r}")
    service.stop()

    print()
    print("== 4. the SSL context in use ==")
    print(f"  default: {ssl.create_default_context().get_ca_certs() and 'CA bundle loaded'}")
    try:
        import certifi
        print(f"  certifi: {certifi.where()}")
    except Exception as exc:
        print(f"  certifi: not installed ({exc!r})")

    print()
    print("== 5. the sidebar does not wait for the news feed ==")
    import urllib.request as u
    t0 = time.monotonic()
    try:
        with u.urlopen("http://127.0.0.1:8765/api/health", timeout=5) as r:
            print(f"  runtime health: {r.status} ({int((time.monotonic()-t0)*1000)} ms)")
    except Exception as exc:
        print(f"  runtime health: not reachable ({exc!r})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
