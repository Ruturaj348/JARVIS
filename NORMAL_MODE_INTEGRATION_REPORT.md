> Historical report from an earlier build. For Version 0.2.0 behavior, installation, and verification status, see `START_HERE.md` and `docs/JARVIS_VERSION_0_2_VOICE_SETUP_AND_STAGE_3_READINESS.md`. This file is retained for project history, not as the current acceptance report.

# JARVIS Normal Mode + Ctrl+Space Integration Report

Build marker: `2026.10.29-normal-mode-integrated-2`

## What was integrated

- The user-provided `JARVIS-Normal-Mode-UI` HTML is now the actual served `src/jarvis_frontend/ui/index.html` entry point, rather than merely copied beside the older dashboard.
- Its `css/` and `js/` assets are part of the actual static-file root and are explicitly allowlisted by the local server.
- The server returns the new build marker from `/api/runtime` and sends non-cacheable/revalidation headers for HTML and assets. Launch/bootstrap health checks compare the runtime marker and entry-point marker so an older server should not be treated as the current build.
- `js/host-adapter.js` is loaded before `js/app.js` and attaches the supplied UI bridge to the local runtime (`/api/state`, `/api/action`). It routes message submissions, mode changes, tasks, and allowlisted app launching through runtime APIs without exposing activation credentials to browser JavaScript.
- Existing Combat Mode and Deep Research Mode iframe pages and their runtime-owned mode lifecycle are retained.
- Global Ctrl+Space remains implemented through the Windows native `RegisterHotKey` message pump using `MOD_CONTROL | MOD_NOREPEAT` and `VK_SPACE`. The dashboard startup and bootstrap check the runtime before starting/reusing the resident activation component.
- The canonical shortcut creator targets `scripts/open_dashboard.py`, preserves the current project working directory, and prefers `assets/icon/Jarvis.ico`, with `assets/icons/Jarvis.ico` as a compatibility fallback. The older shortcut script delegates to the canonical creator.
- The manual activation batch file points to `scripts/activation_bootstrap.py`. Optional current-user logon registration uses that same bootstrap.
- Pydantic requirement is restricted to `pydantic>=2.12,<3` to avoid old `pydantic-core` wheels being selected under newer Python versions.

## Verification performed in this environment

- Python compile check: passed.
- JavaScript syntax checks for UI and both mode applications: passed.
- Full Python unit + integration suite: **152 passed, 5 skipped**.
- HTTP server repeated launch/stop smoke test: **5 cycles passed**, checking 20 endpoints per cycle (100 endpoint checks total), including the build marker, all required CSS/JS assets, health/runtime/state/apps APIs, and both mode pages.
- Runtime mode cycle: **5 cycles passed**; each cycled Normal → Combat → Deep Research → Normal and checked the truthful no-AI-backend message response.
- Focused UI/HTTP/activation-bootstrap contract tests passed.

## Not verified here

- Playwright/Chromium navigation to the local runtime was blocked by the environment (`ERR_BLOCKED_BY_ADMINISTRATOR`), so there is no real browser-render smoke-test result from this environment.
- This is not a Windows session. The actual global `RegisterHotKey` registration, physical Ctrl+Space press, native sidebar visibility/hide, Desktop `.lnk` execution, sign-in startup, and five-cycle Windows acceptance test have **not** been executed here. The existing native activation unit module is Windows-only and skipped in this environment. Run the procedures in `KILO_SHORTCUT_PROMPT.md` on Windows and do not treat source inspection as proof that a physical hotkey press works.

## Honest capability boundary

The UI is connected to the current runtime and supports actual mode-state changes and approved app-launch requests. The UI connection does not create a missing AI reasoning engine, full autonomous desktop task executor, real screen-sharing capture engine, or live research synthesis engine; the runtime reports those limitations rather than fabricating successful execution.
