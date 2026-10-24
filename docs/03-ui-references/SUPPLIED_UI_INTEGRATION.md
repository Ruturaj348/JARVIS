# Supplied Full-Screen UI Integration

The file `supplied_jarvis_fullscreen_ui_source.txt` is the user-supplied UI source that was integrated into `src/jarvis_frontend/ui/index.html`.

The integration preserves the supplied HTML/CSS/JavaScript visual implementation and adds a thin runtime bridge around its public `window.JARVIS / window.JARVIS_UI` contract.

## Bridge

`src/jarvis_frontend/server.py` exposes:
- `GET /api/state`
- `GET /api/health`
- `GET /api/runtime`
- `POST /api/action`

`src/jarvis_frontend/runtime.py` owns the bridge state and connects it to `jarvis_core.EventBus`, `JarvisLifecycle`, `GlobalState`, and `HealthRegistry`.

## Browser capabilities

The UI uses browser APIs for:
- microphone permission + live audio-level analysis;
- screen-share/display-capture permission.

These browser capabilities are not equivalent to speech recognition, autonomous reasoning, or desktop automation. Those later subsystems were not present in the supplied JARVIS ZIP and are therefore intentionally not fabricated.
