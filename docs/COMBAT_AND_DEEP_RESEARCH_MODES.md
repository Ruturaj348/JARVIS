# Combat Mode and Deep Research Mode Integration

## Activation

The runtime exposes shared `activeMode`, `modeQuery`, and `modeActivationId` state through `GET /api/state`.

Supported text phrases:

- `Combat mode`
- `Deep research mode`
- `Exit combat mode`, `Exit deep research mode`, or `Normal mode`

The parser is case-insensitive and also accepts a query after the activation phrase, for example `Deep research mode compare two options`. The most recent mode phrase wins when a user corrects themselves.

The JARVIS sidebar sends typed chat messages through the runtime parser. Both mode UIs also forward phrase-bearing command/query text to the same parser, so a mode can switch directly to the other mode. The main dashboard includes opt-in browser SpeechRecognition for mode keywords; after a phrase it pauses briefly and resumes while the microphone remains enabled, permitting later voice-based mode switches. A visible `VOICE ON · STOP` control in the immersive overlay stops the actual parent-dashboard microphone stream. Voice mode listening is not an offline wake-word system; the browser may use its own speech service, microphone permission is required, and text activation remains available if recognition is unsupported.

## UI hosting and communication

- Main home UI: `src/jarvis_frontend/ui/index.html`
- Mode host/controller: `src/jarvis_frontend/ui/scripts/modes-host.js`
- Combat UI: `src/jarvis_frontend/ui/modes/combat/`
- Deep Research UI: `src/jarvis_frontend/ui/modes/research/`
- Runtime state/actions: `src/jarvis_frontend/runtime.py`
- Local static serving allowlist: `src/jarvis_frontend/server.py`

`modes-host.js` loads the mode UI in a same-origin iframe over the existing local runtime server. It forwards only same-origin messages from the current active iframe to the runtime `mode_event` action. The runtime remains authoritative for active mode. The Return to Normal control sends `exit_mode`.

## Capability boundary

This build integrates the mode UIs and their interactive demonstration workflows. It does **not** add a real reasoning/LLM engine, live research crawler/source verification, speech-to-text engine, or desktop-task execution engine. Combat task actions and Deep Research progress, sources, and reports remain marked/treated as demonstration data. The UI does not get permission to execute OS commands by sending iframe events.

The existing mode UIs contain their own demo workflows; this integration keeps those usable while mirroring UI intents to the parent. A future real engine must replace demo transport at documented integration points without treating demo outcomes as verified work.

## Verify

```powershell
python -m pytest tests/unit tests/integration -q
python scripts/audit_boundaries.py
```

Browser speech recognition should be checked on the intended Windows Chrome/Edge/WebView2 configuration with Microphone access enabled in JARVIS Settings and the user explicitly clicking the microphone button. It is browser-dependent and is not guaranteed in all embedded runtimes.
