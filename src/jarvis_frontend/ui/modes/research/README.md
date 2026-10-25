# J.A.R.V.I.S. - Deep Research Mode UI

A production-quality, futuristic **Deep Research Mode** front-end for the
J.A.R.V.I.S. desktop assistant. Vanilla HTML/CSS/JavaScript, zero
dependencies, zero build step - designed for a low-resource Windows machine
(Intel i3, 4 GB RAM) inside WebView2, and equally usable in Edge/Chrome.

> **This is a demonstration prototype.** All research content (sources,
> evidence, verification statuses, scores, reports) is clearly labeled
> locally generated demonstration data. No real web research, source
> verification, or AI reasoning is performed by this build.

![mode](https://img.shields.io/badge/mode-deep%20research-41d1ff) ![deps](https://img.shields.io/badge/dependencies-none-35e0a1) ![build](https://img.shields.io/badge/build%20step-none-35e0a1)

---

## 1. Quick start (Windows)

### Option A - double-click (fastest)

1. Unzip `JARVIS-Deep-Research-UI.zip` to any folder, e.g. `C:\Tools\JARVIS-Deep-Research-UI`.
2. Double-click `index.html`. It opens in your default browser (Edge or Chrome recommended).

### Option B - chromeless app window (closest to the desktop feel)

```bat
start msedge --app="file:///C:/Tools/JARVIS-Deep-Research-UI/index.html"
```

### Option C - embed into your existing JARVIS WebView2 host

Point your host's `CoreWebView2.Navigate()` (or `Source` property) at the
absolute path of `index.html`, for example:

```csharp
webView.Source = new Uri("file:///C:/Tools/JARVIS-Deep-Research-UI/index.html");
```

No build, bundler, package manager, or internet access is required at any point.

### Option D - local static server (optional, not required)

```bat
cd C:\Tools\JARVIS-Deep-Research-UI
python -m http.server 8017
:: then open http://localhost:8017/
```

## 2. What you get

```
JARVIS-Deep-Research-UI/
  index.html            Application markup (single page)
  styles.css            Full theme: deep-blue atmosphere, layout, states, motion
  js/
    core.js             Utilities: escaping, store, emitter, progress math, clipboard
    demo-data.js        Local demonstration scenarios (clearly labeled, swappable)
    demo-transport.js   Scripted demo backend emitting the documented event contract
    bridge.js           JarvisBridge - the integration seam (see INTEGRATION.md)
    ui.js               State-driven renderers (all panels, views, dialogs)
    app.js              Bootstrap: store wiring, chrome, keyboard/focus, toasts
  assets/
    favicon.svg         Local icon
  tests/
    test-suite.html     Automated smoke tests (open in a browser)
    run-tests.js        Test definitions (logic modules; results on window.__JDR_TEST_RESULTS)
    MANUAL-QA-CHECKLIST.md  Repeatable 20-point interactive verification procedure
  README.md             This file
  INTEGRATION.md        How to connect the real JARVIS runtime later
  LICENSES.md           License and asset attribution
```

## 3. Feature tour

- **Mode identity** - DEEP RESEARCH badge, live status line ("Analyzing the
  question.", "Validating evidence.", ...), phase-aware status dot, elapsed timer.
- **Research input** - prominent composer with start / stop / clear, empty-input
  validation, contextual quick chips (sample queries while idle, decision chips
  when options are pending).
- **Research activity** - six pipeline stages with per-task status
  (pending / active / done / failed), a donut + ring whose percentage is
  **derived from real stage state** (no fake infinite progress), retry for a
  failed step.
- **Sources & evidence** - six source channels with live counts and filtering,
  streaming entries with title, domain, summary, relevance bar (labeled
  illustrative), verification badge (Verified / Cross-checked / Pending /
  Unverified), and Open link (with a "No link" state).
- **Findings & synthesis** - central Findings view with Key findings,
  Supporting evidence, Conflicting evidence, Uncertainties, Conclusions,
  Open questions; reference chips jump to the matching source.
- **Alternatives & comparison** - option cards with recommendation badge,
  pros/cons, score bars, evidence strength, trade-off; select, inspect,
  confirm; hidden entirely when a scenario has no meaningful alternatives.
- **Blocking decisions** - a decision dialog pauses the pipeline (progress
  literally stops) until you answer; your answer can re-rank the
  recommendation (try "Response speed first").
- **Report** - completion auto-opens the Report view: title, meta, demo note,
  summary, findings with [n] references, recommended option, uncertainties,
  conclusions, open questions, linked evidence references. Copy report
  (Markdown, with clipboard fallback), new research, reference links.
- **States** - ready, running, awaiting-input, error (retryable), cancelled,
  completed, loading skeletons, empty panels - all reachable in the demo.
- **Demo controls** - the `DEMO DATA` badge opens pipeline speed (1x / 4x /
  instant), failure simulations, and reset.

## 4. Demo behavior and limitations

Demonstration scenarios (click a chip or type any question):

| Chip | Scenario | Demonstrates |
|------|----------|--------------|
| "Compare local LLMs for a 4 GB RAM PC" | `llm` | Full pipeline, streaming sources, verification updates, blocking question that re-ranks options, comparison, confirmed choice, full report. |
| "Reduce JARVIS memory usage" | `memory` | Report-style research **without** a comparison table (no forced alternatives), conflicting evidence. |
| "Ask something else (demo pipeline)" / any typed question | `generic` | Placeholder, clearly-labeled pipeline result; exercises the "No link" source state. |

Limitations (intentional, standalone build):

- Nothing is fetched from the network; all "sources" are illustrative entries.
- Relevance percentages and verification badges are demonstrative, not real.
- Home / Files / Apps / Settings exist for layout fidelity and explain via
  toast that they are outside this prototype.
- Voice input, session history persistence, and true follow-up answering are
  integration-layer concerns (see INTEGRATION.md).

## 5. Performance notes (low-resource target)

- Vanilla JS, no framework, no build; classic scripts (file://-safe).
- Animations are limited to transform/opacity on a few small elements; the
  background atmosphere is painted once with static CSS gradients.
- No `backdrop-filter`, no canvas loops, no continuous rAF work.
- `prefers-reduced-motion: reduce` disables ring rotation, pulses and
  transitions.
- Typing a full pipeline run costs a handful of timers, not CPU spin.

## 6. Accessibility

- Semantic landmarks, skip link, `aria-live` status and stage announcements.
- Full keyboard support: focus-visible rings, arrow-key tabs, focus-trapped
  decision dialog with focus restore, Esc closes chrome layers.
- Text contrast tuned on the dark theme; decorative visuals are `aria-hidden`.

## 7. Troubleshooting

| Symptom | Fix |
|---------|-----|
| Blank page | Make sure the folder was unzipped completely (all `js/` files present). |
| Icons look off | Use Edge/Chrome/WebView2 (Chromium-based) - the theme targets it. |
| Clipboard button reports failure | Some contexts block clipboard; the app shows a fallback message - select the text manually. |
| Opened links do nothing | Popup/redirects from `file://` can be restricted; run via a local server (Option D) or inside WebView2. |
| Tests fail | Open `tests/test-suite.html` and read the failing row; re-run after fixes with the Re-run button. |

## 8. Verifying the build

1. Open `tests/test-suite.html` - all rows must PASS (`window.__JDR_TEST_RESULTS.failed === 0`).
2. Follow `tests/MANUAL-QA-CHECKLIST.md` for the interactive 20-point procedure.
