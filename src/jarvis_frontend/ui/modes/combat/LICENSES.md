# LICENSES — J.A.R.V.I.S. Combat Mode UI

## 1. This project's source code

All original code and documentation in this package (`index.html`,
`styles.css`, `app.js`, `js/*.js`, `tests/*`, `*.md`) is released to the
recipient under the **MIT License**:

```
MIT License

Copyright (c) 2026 J.A.R.V.I.S. Combat Mode UI contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 2. Third-party runtime dependencies

**None.** The application uses only:

- Hand-written HTML, CSS and SVG geometry (original, created for this project).
- Vanilla JavaScript (ECMAScript 2017+ features only — async functions, arrow
  functions, template-free string handling).
- Browser-standard APIs: DOM, Canvas 2D, `matchMedia`, `requestAnimationFrame`,
  `CustomEvent`, and the WebView2 `chrome.webview` messaging surface when
  present. These are part of the host browser/WebView2 runtime and are not
  redistributed here.

## 3. Fonts

No font files are bundled or redistributed. The UI references system font
families by name only:

- `Segoe UI` / `Segoe UI Variable Text` and `Cascadia Mono` / `Consolas`
  (Windows system fonts, licensed to the Windows user by Microsoft — not
  redistributed by this project).
- Generic fallbacks (`system-ui`, `Courier New`) where those are unavailable.

## 4. Graphics and artwork

- All rings, ticks, reticle emblem, favicon and background layers are original
  vector/CSS artwork produced for this project and fall under the MIT license
  above.
- The visual composition is inspired by the user's own supplied reference
  image for their personal JARVIS assistant project. No third-party artwork
  files are included in this package.

## 5. Trademarks

"J.A.R.V.I.S.", "Iron Man" and related names are trademarks of their
respective owners. This project is an original fan-made interface for personal
use and is not affiliated with, endorsed by, or sponsored by any rights
holder. No trademarked logos are reproduced in the bundled assets.
