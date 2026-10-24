"""Integration test for JARVIS Core lifecycle (Stage 0).

Proves that:

    START -> CONFIG -> INIT -> STATE -> EVENTS -> REGISTRY -> HEALTH -> CLEAN SHUTDOWN

works end-to-end as one coherent system, without real desktop side-effects.
"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core import (
    Config,
    ConfigLoader,
    EventBus,
    Event,
    GlobalState,
    Feature,
    FeatureRegistry,
    HealthRegistry,
    HealthReport,
    JarvisLifecycle,
    LifecycleState,
)


def test_full_core_lifecycle():
    # 1. Config
    config = ConfigLoader.load()
    assert isinstance(config, Config)

    # 2. Event bus
    bus = EventBus()
    events_seen = []
    bus.subscribe("TEST_TOPIC", lambda e: events_seen.append(e.payload))

    # 3. State
    state = GlobalState()
    assert state.lifecycle == "CREATED"

    # 4. Feature Registry
    registry = FeatureRegistry(bus=bus)
    dummy = Feature(name="dummy-proof", capabilities=["noop"])
    registry.register(dummy)
    assert registry.lookup("dummy-proof") == dummy

    # 5. Health Registry
    health = HealthRegistry(bus=bus)
    health.register("core", lambda: HealthReport(status="HEALTHY"))
    assert health.report().is_healthy()

    # 6. Lifecycle startup
    lifecycle = JarvisLifecycle(bus=bus)
    lifecycle.initialize()
    assert lifecycle.state == LifecycleState.READY

    lifecycle.run()
    assert lifecycle.state == LifecycleState.RUNNING

    # 7. Event propagation
    bus.publish(Event(topic="TEST_TOPIC", payload="lifecycle_ok"))
    assert events_seen == ["lifecycle_ok"]

    # 8. Clean shutdown
    shutdown_hook_ran = False
    def on_shutdown():
        nonlocal shutdown_hook_ran
        shutdown_hook_ran = True

    lifecycle.on_shutdown(on_shutdown)
    lifecycle.shutdown()
    assert lifecycle.state == LifecycleState.STOPPED
    assert shutdown_hook_ran is True


if __name__ == "__main__":
    test_full_core_lifecycle()
    print("Integration test passed.")
