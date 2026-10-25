# Manual QA Checklist - J.A.R.V.I.S. Deep Research UI

Repeatable verification procedure. Work through every item after any change.
The automated logic tests (item 2) run in `tests/test-suite.html`; everything
else is an interactive check. Mark items only after actually performing them.

## Environment

- Windows 10/11 with Microsoft Edge or Chrome (or the existing JARVIS WebView2 host).
- No internet connection required - verify by disconnecting the network before starting.

## Checklist

| # | Check | Steps | Expected | Date / Result |
|---|-------|-------|----------|---------------|
| 1 | Launch procedure | Open `index.html` by double-clicking (or via the WebView2 host). | UI renders with the deep-blue theme, orb visible, no missing-asset icons. | |
| 2 | Automated logic tests | Open `tests/test-suite.html`. | All rows PASS; summary shows 0 failed. `window.__JDR_TEST_RESULTS.failed === 0` in the console. | |
| 3 | Console is clean | Press F12, open the Console tab, reload. | No JavaScript errors. Info logs from the demo transport are acceptable. | |
| 4 | Empty-input validation | Click "Start research" with an empty input. | Red inline message appears; input regains focus; no session starts. | |
| 5 | Full comparison workflow | Click the chip "Compare local LLMs for a 4 GB RAM PC". | Progress % climbs from real stage state; sources stream in; a blocking question appears and pauses progress. | |
| 6 | Blocking decision | Answer the question with "Response speed first". | Modal closes, progress resumes, Option B becomes "Recommended", summary notes the choice. | |
| 7 | Option inspect/select/confirm | Expand "Details" on Option B, select it, then confirm. | Card shows "Confirmed choice"; summary and report reflect the confirmation. | |
| 8 | Report completion | Wait for completion (or use Demo controls > Instant). | Report view opens automatically with title, summary, findings, references, option box; "Copy report" puts Markdown on the clipboard; "New research" resets to standby. | |
| 9 | Cancellation | Start any research, click "Stop" (composer or progress panel). | Status shows cancelled; state card appears; partial results remain; "Start new research" works. | |
| 10 | Failed step + retry | Demo controls > "Simulate a failed source fetch" while running. | A failed step appears with a "Retry failed step" button; retry resumes and completes. | |
| 11 | Connection-loss error | Demo controls > "Simulate connection loss" while running. | Error state card with "Retry session" and "Back to standby"; status dot red. | |
| 12 | Sources filtering | Click each source channel (Web Search, Documentation, ...). | List filters by channel; counts match; "Show all" restores. An entry without a link shows a disabled "No link" button (run the free-typed question demo). | |
| 13 | Findings + references | Open the Findings view during/after a run; click a [n] reference chip. | All six categories tab correctly; clicking a chip scrolls to and flashes the source in the Sources panel. | |
| 14 | Panel collapse | Click each panel header toggle. | Panels collapse/expand; chevron and aria-label update. | |
| 15 | Sidebar behavior | Click Home / Files / Apps / Settings; then collapse the sidebar; then narrow the window below ~980 px. | Non-research items show an explanatory toast (no dead click); collapse keeps icons; narrow layout shows the hamburger drawer which opens/closes, Esc closes it. | |
| 16 | Narrow embedded view | Resize the window to ~760 px width. | Center column stacks above panels; nothing overflows horizontally; composer remains usable. | |
| 17 | Keyboard access | Tab through the whole UI; use Enter in the input; arrow keys on the view tabs and findings tabs. | Visible focus ring everywhere; Enter starts research; tabs navigate with arrows; question dialog traps focus and restores it on answer. | |
| 18 | Reduced motion | Windows Settings > Accessibility > Visual effects > Animation effects OFF, then reload (or emulate `prefers-reduced-motion` in DevTools). | Ring rotation, pulses and transitions are disabled; the interface stays fully usable. | |
| 19 | Demo-data honesty | Inspect every panel while demo data is visible. | The DEMO DATA badge, source legend, and report note clearly state that content is demonstration data and not verified research. | |
| 20 | Package integrity | Unzip a fresh copy into a clean folder and repeat items 1-3. | Everything works from the unzipped copy; no absolute paths; no stray files. | |

## Known limitations (by design)

- No real web research, verification, or AI reasoning happens in this build.
- Sources, relevance scores, verification statuses and token-speed figures are illustrative.
- Home / Files / Apps / Settings are outside the prototype's scope and explain that via toast.
- Voice input, history persistence, and real follow-up answering require the integration layer.
