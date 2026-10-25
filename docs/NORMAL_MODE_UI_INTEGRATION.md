# Normal Mode UI integration

The new Normal Mode UI lives in `src/jarvis_frontend/ui/index.html` with CSS in `css/` and JavaScript modules in `js/`. The local Python server serves these directories on loopback. The `js/bridge.js` module uses the existing `/api/state` and `/api/action` endpoints.

## Connected features
- Mode activation/deactivation uses the shared runtime mode state; the existing immersive host opens the Combat/Deep Research iframe and the native sidebar bridge remains available.
- Messages are passed to the existing runtime. It recognizes mode activation phrases, but replies honestly that the AI reasoning backend is not implemented.
- Tasks are synchronized with the runtime's local `data/tasks.json`; website shortcuts persist in the runtime's `data/bookmarks.json`.
- Allowed applications and HTTP/HTTPS websites are opened through the existing host action path. Open File permits an allowlist of non-executable document/media formats and calls Windows default file associations without invoking a shell.
- Real host resource values, news RSS items (including URLs), and weather are passed into the UI when available. If sources are unavailable, the UI may show clearly labeled demo/system states.
- Browser display capture starts only after a user gesture. The current runtime does not analyze captured frames. Split-screen records state only; it does not rearrange OS windows.
- Reduced-motion preference synchronizes with the existing runtime setting. Notes and some presentation preferences remain in browser local storage.

## Capability boundary
The current project has no production reasoning engine, offline speech recognizer, autonomous desktop automation engine, or live web research synthesis engine. Combat and Deep Research interfaces therefore remain interaction demos for those capabilities. UI state/event handling must not be presented as proof that AI research or an OS action occurred.

## Run
Launch JARVIS using the existing Windows launcher scripts from the project root. The Normal UI is served by the runtime URL, normally on `http://127.0.0.1:8765/`. Opening `index.html` directly as a file disables its loopback API adapter.
