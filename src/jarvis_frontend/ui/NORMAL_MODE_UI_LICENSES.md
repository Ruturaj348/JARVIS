# Licenses & Asset Attribution

## Project code

The J.A.R.V.I.S. Normal Mode UI source code (HTML, CSS, JavaScript,
documentation) is released under the **MIT License**:

```
MIT License

Copyright (c) 2026 J.A.R.V.I.S. Normal Mode UI contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## Bundled assets

| Asset | Origin | License |
|---|---|---|
| All icons (`assets` + inline SVG sprite in `index.html`) | Drawn originally for this project | MIT (same as project) |
| Holographic sphere artwork (SVG rings, ticks, plexus, favicon) | Drawn originally for this project | MIT (same as project) |

No third-party JavaScript libraries, CSS frameworks, fonts, images, or
runtime dependencies are bundled. **Zero external assets ship in this ZIP.**

## Runtime-only, optional third-party services (not bundled)

These are *not* dependencies — the UI works fully without them, and they are
contacted only when you use the matching feature:

| Service | Used for | When contacted |
|---|---|---|
| Google favicon service (`www.google.com/s2/favicons`) | Shortcut card thumbnails | Rendering website shortcut cards / icon preview. Offline, a letter avatar is shown instead. |
| Google web search | "Search" quick action | Only when you submit a search. |
| youtube.com | "YouTube" quick action | Only when you click it. |
| Browser speech recognition (Edge/Chrome cloud SR) | Voice input | Only after you click a microphone button. |

## Fonts

The UI uses the system font stack `"Segoe UI", "Segoe UI Variable Text",
system-ui, ...`. Segoe UI ships with Microsoft Windows; it is **not** bundled
with this project and is not redistributed. On non-Windows systems the stack
falls back to the OS default UI font.

## Trademarks

J.A.R.V.I.S. and Iron Man are references to fictional characters. This
project is a fan-style UI and is not affiliated with, endorsed by, or
connected to Marvel Studios, The Walt Disney Company, or Microsoft.
