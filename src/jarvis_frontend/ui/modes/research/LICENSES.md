# Licenses and asset attribution

## Source code

All original source code in this package (`index.html`, `styles.css`, `js/*`,
`tests/*`, documentation) is provided to you for integration into your
J.A.R.V.I.S. project. You may modify, merge, and redistribute it as part of
your project without restriction. Attribution appreciated but not required.

No third-party JavaScript libraries, CSS frameworks, build tools, or runtime
dependencies are used.

## Fonts

- The UI uses the **system font stack**: `"Segoe UI", "Segoe UI Variable
  Text", system-ui, "Noto Sans SC", sans-serif` and
  `"Cascadia Mono", Consolas, monospace`.
- Segoe UI / Cascadia Mono are Microsoft system fonts supplied with Windows.
  They are **not bundled** with this package; rendering relies on the fonts
  already licensed to the user by Windows. No font files are redistributed
  here, so no additional licensing obligations arise from this package.
- Generic fallbacks (`system-ui`, `sans-serif`, `monospace`) are used when
  the named fonts are unavailable.

## Graphics and icons

- `assets/favicon.svg`, the brand mark, navigation icons, channel icons and
  all inline SVG artwork are **original vector drawings** created for this
  package (simple geometric shapes) - treated as CC0 / public domain by the
  author of this deliverable.
- Visual design (colors, layout composition, glow treatments) is original
  CSS created for this package, following the visual direction of the
  reference screenshot supplied by you.

## Demonstration data

- Scenario content in `js/demo-data.js` is fictional/illustrative sample
  text authored for this prototype.
- The demo source entries link to **real, publicly available documentation
  pages** (e.g. GitHub, Hugging Face, Microsoft Learn) purely so the
  "Open source" action can be exercised; the entries themselves are labeled
  as demonstration data in the UI and do not claim to be verified citations.

## Trademarks

- "J.A.R.V.I.S." and any association with Iron Man / Marvel are the property
  of their respective owners. This name is used here only as a user-facing
  label inside your own project, at your discretion.
- Microsoft, Windows, WebView2, Edge, Chrome: trademarks of their respective
  owners; referenced nominatively for compatibility guidance.

## Summary for shipping

You can zip, ship, and integrate this package inside your J.A.R.V.I.S.
application without licensing actions, provided you keep redistributing no
font binaries (the stack references system fonts only).
