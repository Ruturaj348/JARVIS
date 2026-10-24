"""Unit tests for JARVIS Core EventBus (Stage 0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core.events import EventBus, Event


def test_publish_subscribe():
    bus = EventBus()
    received = []
    bus.subscribe("test", lambda e: received.append(e.payload))
    bus.publish(Event(topic="test", payload="hello"))
    assert received == ["hello"]


def test_unsubscribe():
    bus = EventBus()
    received = []
    handler = lambda e: received.append(e.payload)
    bus.subscribe("test", handler)
    bus.unsubscribe("test", handler)
    bus.publish(Event(topic="test", payload="x"))
    assert received == []


def test_handler_error_isolated():
    bus = EventBus()
    def bad(e):
        raise ValueError("boom")
    bus.subscribe("test", bad)
    bus.subscribe("test", lambda e: None)
    bus.publish(Event(topic="test", payload="x"))
    assert len(bus.handler_errors) == 1
    assert "boom" in bus.handler_errors[0]["error"]


def test_event_payload():
    e = Event(topic="x", payload={"a": 1}, session_id="s1", task_id="t1")
    d = e.to_dict()
    assert d["topic"] == "x"
    assert d["payload"] == {"a": 1}
    assert d["session_id"] == "s1"
    assert d["task_id"] == "t1"
    assert "timestamp" in d
    assert "event_id" in d


def test_multiple_subscribers():
    bus = EventBus()
    a, b = [], []
    bus.subscribe("t", lambda e: a.append(1))
    bus.subscribe("t", lambda e: b.append(2))
    bus.publish(Event(topic="t", payload=None))
    assert a == [1] and b == [2]
