# JARVIS Version 0.2.0 — Final Build Report

## Included in this release

- One runtime-owned voice session controller shared by Normal Mode, Sidebar, Combat Mode and Deep Research Mode.
- Windows WASAPI input via the PortAudio `sounddevice` backend.
- Streaming Vosk recognition with partial and final transcript events.
- Whole-token `Jarvis` / `Hey Jarvis` / `Okay Jarvis` / `OK Jarvis` wake phrase handling.
- Local Piper speech synthesis and Windows WASAPI playback helper for acknowledgement.
- Explicit microphone permission persistence; the bundled settings file preserves the supplied project's current `mic: true` preference. Fresh-install defaults remain opt-in.
- Shared-session status and transcript delivery to the UI surfaces.
- Combat and Deep Research transcripts populate their respective inputs for review; neither mode automatically executes a voice command. Deep Research transport remains demonstration-only in Version 0.2.
- Sidebar header close control uses a fixed 32 × 32 px grid-centered target and centered 16 × 16 px SVG icon.
- Root `run_jarvis.py` entry point required by the dashboard and activation bootstrap.
- Windows setup, dependency verification, and in-memory microphone capture scripts.
- Stage 0.3 input/response integration contract and readiness documentation.

## Automated verification performed in build environment

- Python test suite: **257 passed, 25 skipped**.
- JavaScript syntax checks: passed for Normal Mode voice, sidebar bridge, mode host, Combat Mode and Deep Research Mode scripts.
- Python compile check: passed for `src`, `scripts` and root `run_jarvis.py`.
- Entry-point argument check: `python run_jarvis.py --help` passed.

## Hardware verification status

**Pending on the target Windows computer.** This build environment is not Windows and does not expose the user's microphone or output device. The skipped tests include Windows/hardware-dependent cases. Consequently, this report does not claim a physical WASAPI recording, actual Vosk recognition with the user's model, audible Piper playback, or native WebView2 visual verification.

The Vosk and Piper model files are not included in this source archive. Follow `START_HERE.md` and `JARVIS_VERSION_0_2_VOICE_SETUP_AND_STAGE_3_READINESS.md` to install the Windows dependencies and models, then run the physical capture test.

## Stage status

The Version 0.2 software integration and regression checks are packaged. **Physical hardware acceptance remains pending**, so Stage 0.2 should not be marked hardware-verified until the Windows checklist passes. Stage 0.3 reasoning is not included; the shared input/response contract is documented for the next implementation stage.
