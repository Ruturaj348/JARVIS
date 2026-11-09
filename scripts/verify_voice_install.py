from __future__ import annotations

import importlib.util
import os
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
VOSK_DEFAULT = DATA / "models" / "vosk-model-small-en-us-0.15"
PIPER_DEFAULT = DATA / "models" / "piper" / "en_US-lessac-medium.onnx"


def module_status(name: str) -> str:
    return "installed" if importlib.util.find_spec(name) else "MISSING"


def main() -> int:
    print("JARVIS Version 0.2 — Voice installation verification")
    print(f"Platform: {platform.platform()}")
    print(f"Python: {sys.version.split()[0]} ({'64-bit' if sys.maxsize > 2**32 else '32-bit'})")
    print(f"sounddevice: {module_status('sounddevice')}")
    print(f"vosk: {module_status('vosk')}")
    print(f"piper: {module_status('piper')}")

    vosk_path = Path(os.environ.get("VOSK_MODEL_PATH", str(VOSK_DEFAULT))).expanduser()
    piper_path = Path(os.environ.get("PIPER_MODEL_PATH", str(PIPER_DEFAULT))).expanduser()
    print(f"Vosk model: {vosk_path} — {'FOUND' if vosk_path.is_dir() else 'MISSING'}")
    print(f"Piper model: {piper_path} — {'FOUND' if piper_path.is_file() else 'MISSING'}")
    print(f"Piper config: {piper_path.with_suffix(piper_path.suffix + '.json')} — {'FOUND' if piper_path.with_suffix(piper_path.suffix + '.json').is_file() else 'MISSING'}")

    if platform.system() != "Windows":
        print("WASAPI: NOT AVAILABLE on this operating system; run this check on Windows.")
        return 2
    try:
        import sounddevice as sd
        hostapis = sd.query_hostapis()
        wasapi_indexes = [i for i, item in enumerate(hostapis) if "wasapi" in str(item.get("name", "")).lower()]
        if not wasapi_indexes:
            print("WASAPI: MISSING from the PortAudio host APIs.")
            return 2
        print("WASAPI host API: FOUND")
        devices = sd.query_devices()
        inputs = [
            (i, d) for i, d in enumerate(devices)
            if int(d.get("hostapi", -1)) in wasapi_indexes and int(d.get("max_input_channels", 0)) > 0
        ]
        if not inputs:
            print("WASAPI input endpoints: NONE FOUND")
            return 2
        print("WASAPI input endpoints:")
        for index, device in inputs:
            print(f"  [{index}] {device.get('name')} — {device.get('default_samplerate')} Hz, {device.get('max_input_channels')} input channel(s)")
    except Exception as exc:
        print(f"WASAPI enumeration: FAILED — {type(exc).__name__}: {exc}")
        return 2

    missing = [name for name in ("sounddevice", "vosk", "piper") if importlib.util.find_spec(name) is None]
    if missing or not vosk_path.is_dir() or not piper_path.is_file():
        print("\nSome voice dependencies or models are missing. Follow the installation guide.")
        return 1
    print("\nDependencies, models and WASAPI endpoint enumeration look ready.")
    print("This check does not prove that a real recording or playback succeeds. Run test_microphone_capture.bat next.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
