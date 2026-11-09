from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main() -> int:
    if sys.platform != "win32":
        print("This physical microphone test must be run on Windows.")
        return 2

    try:
        from jarvis_core.voice.providers import WASAPIAudioInputProvider, AudioInputConfig
    except Exception as exc:
        print(f"Could not load the JARVIS WASAPI provider: {type(exc).__name__}: {exc}")
        return 2

    provider = None
    try:
        provider = WASAPIAudioInputProvider()
        provider.initialize(AudioInputConfig())
        print("Selected microphone:", getattr(provider, "_device_name", "unknown"))
        input("Press Enter to record 5 seconds. Speak after pressing Enter...")
        provider.start_capture()
        started = time.monotonic()
        time.sleep(5.0)
        result = provider.stop_capture()
        elapsed = time.monotonic() - started
        if getattr(result.status, "value", result.status) != "success":
            print("CAPTURE FAILED:", result.error)
            return 1
        length = len(result.audio_data or b"")
        print(f"Capture succeeded: {length} bytes, reported duration {result.duration_ms} ms, wall time {elapsed:.2f} s")
        print("Audio format:", (result.metadata or {}).get("format", "unknown"))
        if length <= 0 or result.duration_ms <= 0:
            print("Capture returned no usable audio.")
            return 1
        print("Physical capture test PASSED. Audio was kept in memory only and was not saved.")
        return 0
    except Exception as exc:
        print(f"PHYSICAL CAPTURE FAILED: {type(exc).__name__}: {exc}")
        return 1
    finally:
        if provider is not None:
            try:
                provider.shutdown()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
