"""Generate the JARVIS application icon (multi-resolution .ico).

Drawn with PIL only — no external asset needed. The design matches the
sidebar's own arc-reactor mark and its amber/navy palette, and every frame
is rendered on a transparent background.

Priority order used by create_desktop_shortcut.py:
  1. the user's own supplied image (any of ICON_SOURCE_NAMES)
  2. this generated JARVIS icon
  3. a valid standard Windows shell icon (only if PIL is unavailable)
"""

from __future__ import annotations

import argparse
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = PROJECT_ROOT / "src" / "jarvis_frontend" / "ui" / "assets" / "jarvis.ico"

# Matches sidebar.css: --jvs-bg #0a1120 and --jvs-accent #f6a821.
BG = (10, 17, 32, 255)
AMBER = (246, 168, 33, 255)
AMBER_SOFT = (255, 201, 92, 255)
CORE = (255, 247, 220, 255)

ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _draw(size: int):
    """Draw the icon at `size`×`size` on a transparent canvas.

    Supersampled 4× then downscaled, so small frames keep clean edges.
    """
    from PIL import Image, ImageDraw

    ss = 4
    big = size * ss
    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)

    cx = cy = big / 2
    r_outer = big * 0.46

    # --- dark navy disc -------------------------------------------------
    d.ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer], fill=BG)

    # --- outer amber ring ----------------------------------------------
    ring = big * 0.035
    d.ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer],
              outline=AMBER, width=max(1, int(ring)))

    # --- radial ticks ---------------------------------------------------
    tick_in = r_outer * 0.80
    tick_out = r_outer * 0.94
    tick_w = max(1, int(big * 0.022))
    for i in range(8):
        import math
        a = i * math.pi / 4
        x1 = cx + math.cos(a) * tick_in
        y1 = cy + math.sin(a) * tick_in
        x2 = cx + math.cos(a) * tick_out
        y2 = cy + math.sin(a) * tick_out
        d.line([x1, y1, x2, y2], fill=AMBER, width=tick_w)

    # --- inner rings ----------------------------------------------------
    for factor, alpha_color in ((0.66, AMBER_SOFT), (0.40, AMBER)):
        r = r_outer * factor
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  outline=alpha_color, width=max(1, int(big * 0.018)))

    # --- bright core ----------------------------------------------------
    r = r_outer * 0.26
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CORE)
    r2 = r_outer * 0.12
    d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], fill=(255, 255, 255, 255))

    return canvas.resize((size, size), Image.LANCZOS)


def generate_icon(output: Path = DEFAULT_OUTPUT) -> Path:
    """Write a multi-resolution .ico and return its path."""
    from PIL import Image

    frames = [_draw(s) for s in ICO_SIZES]
    output.parent.mkdir(parents=True, exist_ok=True)
    # One high-resolution frame + a full sizes list is the only way PIL
    # embeds every frame; passing a stack of append_images writes just one.
    base = frames[-1]
    base.save(output, format="ICO", sizes=[(s, s) for s in ICO_SIZES])
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the JARVIS icon")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()
    path = generate_icon(Path(args.output))
    with Image_open(path) as img_check:
        sizes = sorted(Image_open_sizes(path))
    print(f"icon written   : {path}")
    print(f"embedded sizes : {sizes}")
    return 0


def Image_open(path):
    from PIL import Image
    return Image.open(path) if False else _Ctx(path)


class _Ctx:
    def __init__(self, path):
        self._path = path

    def __enter__(self):
        from PIL import Image
        return Image.open(self._path)

    def __exit__(self, *a):
        return False


def Image_open_sizes(path):
    from PIL import Image
    with Image.open(path) as im:
        return {(w, h) for (w, h) in im.ico.sizes()}


if __name__ == "__main__":
    sys_exit = getattr(__import__("sys"), "exit")
    raise SystemExit(main())