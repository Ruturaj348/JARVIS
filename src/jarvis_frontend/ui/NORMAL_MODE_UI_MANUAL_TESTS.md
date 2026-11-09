# Manual Verification Checklist — J.A.R.V.I.S. Normal Mode UI

Run the automated harness first (`tests/automated.html`), then walk this
list against the real UI. Every item maps to the pre-packaging test plan.
Check boxes as you go; all steps assume the "Windows launch instructions"
from `README.md` (Option A double-click, or Option B `py -m http.server 8080`).

## Environment

- [ ] 1. UI launches via the documented procedure with no install steps.
- [ ] 2. Browser console (F12) is free of errors on load
        (info lines like `[JARVIS] Normal Mode UI ready` are expected).

## Calendar & tasks

- [ ] 3. Month navigation: `‹` / `›` step months; December → January rolls
         the year; label text matches the rendered grid.
- [ ] 4. Clicking a day selects it (cyan highlight); tasks header switches
         to `Tasks · Mon DD`; Yesterday / Today / Tomorrow chips highlight
         and select the right day.
- [ ] 5. Add Task: click `+ Add Task`, submit empty → inline error; type a
         task → appears; it survives a page reload (localStorage).
- [ ] 6. Complete: checkbox ticks the task and strikes the text through.
- [ ] 7. Edit: double-click the text (or the pencil), Enter saves,
         Escape cancels, empty edit is rejected with a toast.
- [ ] 8. Delete: cross shows a confirmation dialog; Cancel keeps, Delete
         removes. Turning off confirmations in Settings skips the dialog.
- [ ] 9. Arrow keys move focus inside the day grid; Enter selects.

## Website shortcuts

- [ ] 10. Starter shortcuts (Google, YouTube, ChatGPT, Spotify, GitHub)
          render with favicons (or letter avatars offline).
- [ ] 11. Single click opens the site in a new tab; double-click also opens
          exactly one tab (no double-open). Enter on a focused card opens.
- [ ] 12. Add Website: empty name/URL show inline errors; `javascript:...`
          and other unsafe protocols are rejected with a clear message;
          `example.com` style input is auto-completed to https.
- [ ] 13. Adding the same site twice (incl. with `www.` or trailing `/`)
          is rejected as a duplicate — no second card.
- [ ] 14. Edit (pencil) renames a shortcut; Edit-mode cross removes it after
          confirmation; deletions persist across reloads.

## Quick actions

- [ ] 15. Search opens a dialog and opens Google results in a new tab.
- [ ] 16. YouTube opens youtube.com in a new tab.
- [ ] 17. Create Note saves a note; it appears in the dialog list; delete
          works.
- [ ] 18. Calculator: mouse and keyboard (digits, `+ - * /`, Enter, Backspace,
          Escape); `5 ÷ 0` shows Error; C resets.
- [ ] 19. Open App / Open File show honest "host integration required"
          dialogs with the exact event schema; dispatching is explicit.
- [ ] 20. System Info scrolls to + flashes the performance panel and states
          that standalone values are demo data.
- [ ] 21. Settings opens; every toggle applies immediately (try Reduce
          animations, then reload — the setting sticks).
- [ ] 22. Add Website card (magenta) opens the same shortcut dialog as the
          Add card in My Website Shortcuts.

## Modes

- [ ] 23. Clicking Combat Mode: card shows ACTIVE, sphere re-tints red,
          toast confirms, `jarvis:mode:change` is visible in the console
          event stream (or verify via `J.Bridge.send` interception).
- [ ] 24. Deep Research Mode behaves identically (blue).
- [ ] 25. "Return to Normal" appears when a special mode is active and
          restores Normal Mode.
- [ ] 26. Console check: `window.dispatchEvent(new CustomEvent('jarvis:mode:change',
          {detail:{mode:'combat', source:'host'}}))` from the console
          switches the UI to Combat Mode (host → UI path).

## Sphere & states

- [ ] 27. Sphere shows J.A.R.V.I.S. + current state + mode; rings rotate
          slowly; state changes re-colour the core (submit a message to see
          processing → completed → ready).
- [ ] 28. Reduced motion: enable Settings → Reduce animations (or OS
          "Show animations off") — particles disappear, rings stop, all
          functionality still works.

## Composer & voice

- [ ] 29. Submitting with Enter and with the Send button both produce a
          labelled DEMO reply; the send button is disabled while busy.
- [ ] 30. Try `help`, `what time is it`, `tasks today` — replies use real
          local data.
- [ ] 31. Mic button in Edge/Chrome (Option B serving): first click asks
          permission; granted → "Listening..." + live waveform; speech
          lands in the input and is answered. Never starts by itself.
- [ ] 32. Deny permission → status shows "Mic blocked" with guidance; a
          browser without speech support shows "Voice unsupported".
- [ ] 33. Paperclip (attach) explains that attachments require the host.

## Status bar & top nav

- [ ] 34. Clock ticks with the real system time; date format matches today.
- [ ] 35. Weather shows `--` with an honest tooltip; after
          `J.NormalModeUI.pushWeather({tempC:31,condition:'Sunny'})` in the
          console it shows 31°C Sunny (host path).
- [ ] 36. Battery shows a real percentage where the Browser API allows, or
          `-- (no API)` — never a made-up number.
- [ ] 37. Screen Share / Split Screen / Backup / Files respond with
          honest unavailable/integration states, no fake success.
- [ ] 38. Tools menu opens, closes on outside click/Escape, and its five
          entries all work.

## Layout & content

- [ ] 39. Desktop ≥1400px: three columns match the reference arrangement
          (calendar/quick/shortcuts/modes left, sphere center, system/news/
          events right).
- [ ] 40. ~1200px: right panels reflow into a row below; nothing overlaps.
- [ ] 41. ~800px and below: single column, sphere first; nav collapses to
          icons; the app scrolls normally.
- [ ] 42. All panels collapse via their chevron buttons.
- [ ] 43. No missing assets: DevTools Network shows zero 404s (favicon
          requests to Google may fail offline — the letter-avatar fallback
          is intentional).
- [ ] 44. `tests/automated.html` reports all assertions passed with
          `window errors: 0`.

## Hygiene

- [ ] 45. Search the project for secrets: no API keys, tokens, credentials
          or personal data exist in any file.
- [ ] 46. Reset check: Settings → Reset all JARVIS UI data wipes tasks,
          shortcuts, notes, settings and reloads to the seeded state.
