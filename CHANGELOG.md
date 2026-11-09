# Changelog

All notable changes to JARVIS are recorded here. Versions follow the project's
`0.2.x` release line.

## [0.2.3]

Release date: 2026-11-09

### Added

- Persistent conversation sessions: a local `SessionStore` keeps an index plus
  one JSON document per session under `data/sessions/`, with atomic writes,
  lazy session creation, rename, delete, search, auto-titles and pagination.
- Conversation Sessions panel in the Normal Mode dashboard, replacing the News
  & Insights panel. Sessions are grouped by Today / Yesterday / Previous 7 days
  / Older, with search, "new conversation", rename, delete and "view all".
- Session-aware composer: the active conversation is restored when the panel
  opens, older messages load in pages, and a new session can be started without
  restarting JARVIS.
- Local HTTP endpoints `GET /api/sessions` and `GET /api/sessions/<id>`.
- Automated tests for the session store, runtime integration and news
  notification suppression.

### Changed

- News notifications are off by default. Only notifications originating from
  the news feed are suppressed when the setting is disabled; other JARVIS
  notifications continue to work.
- The sidebar overlay is now activatable for keyboard input: the host window no
  longer sets `WS_EX_NOACTIVATE`, so typing, shortcuts and Enter work while the
  sidebar is open. The overlay is still shown without stealing focus on open.
- Mode overlay controls cleaned up: the "VOICE · START" button and the
  "MODE UI · DEMONSTRATION ONLY …" notice were removed from Combat and Deep
  Research, and "RETURN TO NORMAL" moved from the top-right to the bottom-right.
  The redundant top-right Voice button was removed from the Deep Research
  top bar; in-mode microphone buttons remain available.
- Project version metadata is now `0.2.3` (`VERSION.txt`, core package version,
  UI build marker, frontend server and activation bootstrap).
- `.gitignore` now excludes local conversation data (`data/sessions/` and
  `data/sessions_index.json`).

### Fixed

- Sidebar keyboard input could be blocked because the overlay window was marked
  non-activatable. The overlay now clears that style while keeping the existing
  show/hide behavior.
- Conversation pagination could skip messages on Windows because of the
  platform's coarse clock granularity. Session timestamps are now forced to be
  strictly increasing within a session.
- `GET /api/runtime` reported a hard-coded, stale `uiBuild` value. It now uses
  the shared `UI_BUILD_ID` constant so the health/version check matches the
  served UI.

### Technical

- One conversation store only; existing `data/` layout is preserved and the
  session index is rebuilt if it is missing or corrupt.
- Sessions are written atomically; deleting a session removes its document and
  index entry without touching other user data.
- Unit suite: 391 passed. Integration suite: 51 passed, 1 skipped (real WASAPI
  capture is gated behind `JARVIS_HAS_AUDIO`). Browser UI suite: 28/28.
  Combat static checks: 71. Deep Research smoke tests: 13/13.
- Python `compileall` and JavaScript `node --check` completed without errors.

### Known Limitations

- The Stage 0.3 AI reasoning engine is not implemented. The runtime does not
  fabricate answers when it is unavailable.
- Combat Mode and Deep Research Mode remain demonstration interfaces; live AI,
  research and desktop task engines are not connected.
- Physical microphone capture, Vosk recognition with the user's downloaded
  model, Piper playback, wake-word detection and native WebView2 window
  alignment still require manual Windows acceptance testing. Automated tests
  use mocks or synthetic audio and do not certify hardware behavior.
