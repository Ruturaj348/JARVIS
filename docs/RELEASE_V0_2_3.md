# JARVIS Version 0.2.3 — Release Notes

## Release overview

Version 0.2.3 publishes the current JARVIS source to the existing
`Ruturaj348/JARVIS` GitHub repository. It builds on the local voice and
microphone integration work and adds persistent conversation sessions, a
sidebar keyboard-focus repair, and a cleanup of the immersive mode overlay
controls.

This release does not add the Stage 0.3 reasoning engine. JARVIS continues to
report honestly when that engine is not connected.

## Version changes

| Source | Value |
| --- | --- |
| `VERSION.txt` | `JARVIS Version 0.2.3` |
| `src/jarvis_core/__init__.py` | `__version__ = "0.2.3"` |
| UI build marker (`index.html`, `server.py`, `scripts/activation_bootstrap.py`) | `2026.11.09-version-0.2.3` |
| `run_jarvis.py` entry point description | `JARVIS Version 0.2.3` |

The local runtime exposes the build marker through `GET /api/runtime`
(`uiBuild`) and the dashboard `<meta name="jarvis-ui-build">` tag.

## Main features

- **Unified local voice session.** Normal Mode, the Sidebar, Combat Mode and
  Deep Research Mode share one backend voice session instead of creating a
  second microphone stream per surface.
- **WASAPI audio capture, Vosk speech recognition and Piper speech synthesis**
  providers, with the existing SAPI fallback and wake-word handling.
- **Persistent conversation sessions.** A local session store keeps an index and
  one JSON document per conversation, with search, rename, delete, pagination
  and automatic titles. The dashboard now shows a Conversation Sessions panel
  instead of News & Insights.
- **Session-aware composer.** Opening a conversation restores its messages,
  older messages load in pages, and new conversations can be started from the
  panel.
- **Sidebar reliability.** The overlay is activatable for keyboard input, so
  typing and Enter work while the sidebar is open. Close, minimize and restore
  behavior were verified.
- **Mode overlay cleanup.** Combat and Deep Research no longer show the
  "VOICE · START" button or the demonstration notice. "RETURN TO NORMAL" is at
  the bottom-right. The Deep Research top-bar Voice button was removed; the
  in-mode microphone controls remain.

## Bug fixes

- Sidebar typing could be blocked because the overlay window was marked
  non-activatable. The overlay now clears `WS_EX_NOACTIVATE` while keeping the
  existing non-focus-stealing show behavior.
- Session pagination could skip messages because of Windows clock granularity.
  Session timestamps are now strictly increasing.
- `GET /api/runtime` returned a stale hard-coded build marker; it now uses the
  shared `UI_BUILD_ID` constant.
- News-originated notifications are suppressed when the news setting is off,
  without disabling unrelated JARVIS notifications.

## Installation and update

1. Clone or update the existing repository:

   ```bash
   git clone https://github.com/Ruturaj348/JARVIS.git
   cd JARVIS
   ```

   For an existing checkout:

   ```bash
   git pull origin main
   ```

2. Create a Python 3.12 virtual environment and install dependencies:

   ```bat
   py -3.12 -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. Run `install_voice_dependencies.bat` if voice support is required.
4. Download the Vosk and Piper models into `data\models` as described in
   `docs/JARVIS_VERSION_0_2_VOICE_SETUP_AND_STAGE_3_READINESS.md`.
5. Enable microphone access in JARVIS Settings and check the Windows
   microphone privacy settings.
6. Run `verify_voice_install.bat` and `test_microphone_capture.bat`.
7. Start JARVIS with `start_jarvis.bat`.

Updating from 0.2.0 does not require deleting local data. Existing settings,
tasks and bookmarks are read as before. Conversation sessions are created on
first use under `data/sessions/`; that folder and `data/sessions_index.json`
are local-only and are excluded from Git.

## Configuration requirements

- Python 3.12 on Windows.
- WebView2 runtime for the desktop UI.
- Optional voice stack: `sounddevice`/WASAPI, Vosk, Piper, and downloaded
  model files in `data/models`.
- No API keys, cloud credentials or external AI services are required for the
  released functionality.
- Local runtime state stays in `data/` and is not committed.

## Test results

Executed on the release working tree on 2026-11-09:

| Check | Result |
| --- | --- |
| Python `compileall` (`src`, `tests`, `scripts`, `run_jarvis.py`) | Passed |
| JavaScript `node --check` (all shipped `.js`) | Passed |
| Unit suite (`pytest tests/unit`) | 391 passed |
| Session / sidebar / news / activation subset | 170 passed, 221 deselected |
| Integration suite (`pytest tests/integration`) | 51 passed, 1 skipped |
| Browser UI suite (headless Chrome) | 28 / 28 passed |
| Combat static verification | 71 checks passed |
| Deep Research smoke tests | 13 / 13 passed |
| `git diff --check` | Clean |

The single integration skip is the real WASAPI capture test, gated behind the
`JARVIS_HAS_AUDIO` environment variable. It was not run because no microphone
was exercised during the release build.

## Hardware verification

Automated voice tests use mock providers or synthetic audio. The following were
**not** verified on physical hardware during this release:

- Live WASAPI capture from a physical microphone.
- Vosk recognition accuracy with the user's downloaded model.
- Piper playback through the user's speakers.
- Wake-word detection from live speech.
- Native WebView2 window alignment on the target display.

Manual Windows acceptance steps remain in
`docs/JARVIS_VERSION_0_2_VOICE_SETUP_AND_STAGE_3_READINESS.md` and
`docs/MANUAL_TEST_PROCEDURE.md`.

## Known limitations

- Stage 0.3 AI reasoning is not implemented; the runtime does not fabricate
  answers.
- Combat Mode and Deep Research Mode are demonstration interfaces. Live AI,
  research and desktop task engines are not connected.
- Voice features depend on local models and Windows audio configuration.
- Physical voice behavior is not certified by this release.

## Upgrade compatibility

- Existing configuration and `data/` files are preserved.
- No second conversation database is introduced.
- The session index is rebuilt automatically if it is missing or corrupt.
- Existing sessions are never deleted by an upgrade.
- The previous News & Insights panel code is retained but unloaded; news
  backend behavior and its tests remain intact.
