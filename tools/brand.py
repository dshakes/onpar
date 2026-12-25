#!/usr/bin/env python3
"""Generate onpar's brand: the mark, the wordmark, the icons, the animation and the tokens.

Every brand file is written by this script. Nobody hand-edits an SVG under
site/assets/brand/ or docs/assets/brand/; change the geometry or the palette
here and run it again. Why it is shaped the way it is: docs/brand/README.md.

    python3 tools/brand.py             # every SVG, the tokens, the checks
    python3 tools/brand.py --raster    # also logo.gif (needs Chrome and ffmpeg)

Writes the same files to site/assets/brand/ (what the site serves) and
docs/assets/brand/ (what the README links), plus site/public/favicon.svg for
the Starlight docs. Then it re-reads every file it wrote and checks it, and
checks every text colour pair against WCAG AA.

## The idea

The name is a claim: "on par", two things level. The straight bar is the closed
model you pay for. The line below it is the open one: it starts out as a wave,
settles, and runs level with the bar. That is the product in one drawing. The
wordmark continues it: the bar is the letters' x-height and the settled line is
their baseline, so the name sits between the two lines.

In motion the lower line is a live wave that settles from right to left, holds
level, and loops. It is SMIL path animation, because CSS cannot animate a path's
`d` in every browser. A still copy replaces it under `prefers-reduced-motion`,
and a renderer that ignores SMIL draws the still mark.
"""

from __future__ import annotations

import math
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTS = (ROOT / "site" / "assets" / "brand", ROOT / "docs" / "assets" / "brand")
FAVICON = ROOT / "site" / "public" / "favicon.svg"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# --- palette ------------------------------------------------------------------
# Meaning is fixed everywhere: green is the open model, or proven. Violet is the
# closed, paid model. Amber is an estimate. Red is refused or failed.
DARK = {
    "bg": "#0B0C0E",
    "surface": "#131518",
    "raised": "#1A1D21",
    "line": "#26292E",
    "line-strong": "#3B4047",
    "ink": "#F2F3EE",
    "ink2": "#A0A69B",
    "accent": "#C8F53C",
    "on-accent": "#0B0C0E",
    "accent-text": "#C8F53C",
    "accent-wash": "#1C2210",
    "violet": "#9D8CFF",
    "amber": "#FFB547",
    "red": "#FF6B5E",
}
LIGHT = {
    "bg": "#F7F7F2",
    "surface": "#FFFFFF",
    "raised": "#EFEFE8",
    "line": "#E2E3DA",
    "line-strong": "#C3C5B9",
    "ink": "#0E100C",
    "ink2": "#565B50",
    "accent": "#C8F53C",
    "on-accent": "#0E100C",
    "accent-text": "#3B6E00",
    "accent-wash": "#EEF8D0",
    "violet": "#5B45E0",
    "amber": "#9A5B00",
    "red": "#C4321F",
}
#: Names the lab page and the Starlight theme already read, pointed at the tokens
#: above, so those pages follow the brand without a second palette.
LEGACY = {
    "void": "var(--bg)",
    "deep": "var(--surface)",
    "panel": "var(--surface)",
    "panel2": "var(--raised)",
    "ink3": "var(--ink2)",
    "line2": "var(--line-strong)",
    "incumbent": "var(--violet)",
    "incumbent-dim": "color-mix(in srgb,var(--violet) 55%,var(--bg))",
    "candidate": "var(--accent-text)",
    "candidate-dim": "color-mix(in srgb,var(--accent-text) 60%,var(--bg))",
    "candidate-wash": "var(--accent-wash)",
    "proof": "var(--ink2)",
    "alarm": "var(--red)",
}

# --- the mark, on a 32-unit grid ----------------------------------------------
X0, X1 = 7.0, 25.0  # both lines
Y_BAR, Y_WAVE = 11.5, 20.5
STROKE = 3.2
AMP, WAVELEN = 4.1, 9.4  # of the live wave
SEGMENTS = 18


def _path(y) -> str:
    """A smooth cubic path through y(x) from X0 to X1. One structure for every
    frame, which is what lets SMIL interpolate between them."""
    h = (X1 - X0) / SEGMENTS

    def slope(x: float) -> float:
        return (y(x + 1e-3) - y(x - 1e-3)) / 2e-3

    d = f"M{X0:g} {y(X0):.2f}"
    for i in range(SEGMENTS):
        a, b = X0 + i * h, X0 + (i + 1) * h
        d += (
            f"C{a + h / 3:.2f} {y(a) + slope(a) * h / 3:.2f} "
            f"{b - h / 3:.2f} {y(b) - slope(b) * h / 3:.2f} {b:.2f} {y(b):.2f}"
        )
    return d


def _still(x: float) -> float:
    """The resting mark: two swings, then level with the bar."""
    s = (x - X0) / (X1 - X0)
    fade = math.exp(-((s / 0.4) ** 2))
    return Y_WAVE - AMP * 1.12 * fade * math.sin(2 * math.pi * (x - X0) / 9.6 - 0.75)


#: The loop, in seconds: a live wave, the settling, the hold, the restart.
LOOP, LIVE, SETTLE, WAKE = 6.0, 1.3, 1.5, 0.7
FPS = 10


def _smooth(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _moving(t: float):
    """y(x) at time t. The right end settles first, as in the still mark."""

    def y(x: float) -> float:
        s = (x - X0) / (X1 - X0)
        start = LIVE + (1 - s) * 0.7
        amp = 1 - _smooth((t - start) / SETTLE)
        amp = max(amp, _smooth((t - (LOOP - WAKE)) / WAKE))
        # Nine whole periods per loop, so the last frame meets the first.
        phase = 2 * math.pi * ((x - X0) / WAVELEN - 9 * t / LOOP)
        return Y_WAVE - AMP * 0.92 * amp * math.sin(phase)

    return y


def frames() -> list[str]:
    n = int(LOOP * FPS)
    return [_path(_moving(i * LOOP / n)) for i in range(n + 1)]


BAR = f"M{X0:g} {Y_BAR:g}H{X1:g}"
STILL = _path(_still)


def lines(bar: str, wave: str, animated: bool = False, stroke: float = STROKE) -> str:
    """The two lines. `bar` and `wave` are colours."""
    common = f'fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="{stroke:g}"'
    top = f'<path d="{BAR}" stroke="{bar}" {common}/>'
    if not animated:
        return top + f'<path d="{STILL}" stroke="{wave}" {common}/>'
    vals = ";".join(frames())
    return (
        top
        + f'<path class="onpar-live" d="{STILL}" stroke="{wave}" {common}>'
        + f'<animate attributeName="d" dur="{LOOP:g}s" repeatCount="indefinite" values="{vals}"/>'
        + "</path>"
        + f'<path class="onpar-still" d="{STILL}" stroke="{wave}" {common}/>'
    )


MOTION_CSS = (
    "<style>.onpar-still{display:none}"
    "@media (prefers-reduced-motion:reduce){"
    ".onpar-live{display:none}.onpar-still{display:inline}}</style>"
)

# --- the wordmark ---------------------------------------------------------------
# "onpar" in Geist SemiBold (SIL OFL), tracked -28/1000 and converted to outlines
# once with fontTools, so no file here needs the font to render.
WORD_XH, WORD_W = 534, 2702
WORD_D = (
    "M302 12 Q223 12 164 -22 Q104 -57 72 -120 Q39 -182 39 -267 Q39 -352 72 -414 Q104 -477 164 "
    "-512 Q223 -546 302 -546 Q381 -546 440 -512 Q499 -477 532 -414 Q564 -352 564 -267 Q564 "
    "-182 532 -120 Q499 -57 440 -22 Q381 12 302 12 Z M302 -92 Q363 -92 397 -138 Q431 -184 431 "
    "-267 Q431 -350 397 -396 Q363 -442 302 -442 Q240 -442 206 -396 Q172 -350 172 -267 Q172 "
    "-184 206 -138 Q240 -92 302 -92 Z M645 0 V-534 H761 L764 -443 Q786 -498 828 -522 Q871 "
    "-546 924 -546 Q1012 -546 1059 -490 Q1106 -433 1106 -343 V0 H978 V-302 Q978 -370 958 -406 "
    "Q937 -442 885 -442 Q833 -442 803 -406 Q773 -370 773 -302 V0 Z M1218 150 V-534 H1341 "
    "L1343 -454 Q1366 -499 1408 -522 Q1450 -546 1503 -546 Q1579 -546 1630 -508 Q1680 -471 "
    "1705 -408 Q1730 -344 1730 -267 Q1730 -190 1704 -127 Q1679 -64 1628 -26 Q1578 12 1502 12 "
    "Q1451 12 1410 -10 Q1368 -33 1346 -73 V150 Z M1472 -92 Q1530 -92 1564 -138 Q1597 -185 "
    "1597 -267 Q1597 -349 1564 -396 Q1530 -442 1472 -442 Q1414 -442 1380 -398 Q1346 -354 1346 "
    "-267 Q1346 -180 1380 -136 Q1413 -92 1472 -92 Z M1966 12 Q1882 12 1831 -26 Q1780 -64 1780 "
    "-134 Q1780 -203 1823 -242 Q1866 -281 1954 -298 L2131 -333 Q2131 -447 2028 -447 Q1982 "
    "-447 1955 -426 Q1928 -404 1919 -364 L1789 -370 Q1805 -454 1867 -500 Q1929 -546 2028 -546 "
    "Q2142 -546 2200 -488 Q2259 -431 2259 -324 V-130 Q2259 -109 2266 -101 Q2274 -93 2289 -93 "
    "H2306 V0 Q2289 4 2259 4 Q2216 4 2186 -14 Q2156 -32 2148 -81 V-82 Q2128 -40 2080 -14 "
    "Q2031 12 1966 12 Z M1992 -81 Q2056 -81 2094 -118 Q2131 -155 2131 -216 V-246 L1993 -218 "
    "Q1950 -209 1932 -192 Q1913 -174 1913 -146 Q1913 -81 1992 -81 Z M2363 0 V-534 H2483 L2486 "
    "-430 Q2502 -484 2533 -509 Q2564 -534 2614 -534 H2663 V-424 H2613 Q2552 -424 2522 -396 "
    "Q2491 -369 2491 -308 V0 Z "
)
#: The bar's upper edge and the settled line's lower edge.
TOP, BASE = Y_BAR - STROKE / 2, Y_WAVE + STROKE / 2
WORD_SCALE = (BASE - TOP) / WORD_XH
WORD_X = 38.5
LOCKUP_W = WORD_X + WORD_W * WORD_SCALE + 1.5

# (tile, bar, wave, word) per colourway. A tile of None leaves the lines bare.
WAYS = {
    "light": (DARK["bg"], DARK["ink"], DARK["accent"], LIGHT["ink"]),
    "dark": (DARK["raised"], DARK["ink"], DARK["accent"], DARK["ink"]),
    "black": (None, "#000000", "#000000", "#000000"),
    "white": (None, "#ffffff", "#ffffff", "#ffffff"),
}


def mark_body(way: str, animated: bool = False) -> str:
    tile, bar, wave, _ = WAYS[way]
    bg = f'<rect width="32" height="32" rx="8" fill="{tile}"/>' if tile else ""
    return bg + lines(bar, wave, animated)


def word(color: str, x: float = WORD_X, base: float = BASE, scale: float = WORD_SCALE) -> str:
    return (
        f'<path transform="translate({x:.3f} {base:.3f}) scale({scale:.5f})" '
        f'd="{WORD_D}" fill="{color}"/>'
    )


# --- documents --------------------------------------------------------------------


def svg(w: float, h: float, body: str, vb: str | None = None, label: str = "onpar") -> str:
    vb = vb or f"0 0 {w:g} {h:g}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" width="{w:g}" '
        f'height="{h:g}" role="img" aria-label="{label}">{body}</svg>\n'
    )


def mark_svg(way: str, size: int = 64, animated: bool = False) -> str:
    css = MOTION_CSS if animated else ""
    return svg(size, size, css + mark_body(way, animated), vb="0 0 32 32")


def lockup_body(way: str, animated: bool = False) -> str:
    return mark_body(way, animated) + word(WAYS[way][3])


def lockup_h_svg(way: str, animated: bool = False) -> str:
    css = MOTION_CSS if animated else ""
    w = round(LOCKUP_W)
    return svg(w * 3, 96, css + lockup_body(way, animated), vb=f"0 0 {w} 32")


def lockup_v_svg(way: str) -> str:
    scale = 0.0185
    w = 60
    body = f'<g transform="translate({(w - 32) / 2:g} 1)">{mark_body(way)}</g>' + word(
        WAYS[way][3], (w - WORD_W * scale) / 2, 48, scale
    )
    return svg(w * 3, 54 * 3, body, vb=f"0 0 {w} 54")


def lockup_group(way: str, x: float, y: float, scale: float) -> str:
    """The lockup as a <g> with its tile's corner at (x, y), for composing into
    another SVG (the social card) without a second copy of the art."""
    return f'<g transform="translate({x:g} {y:g}) scale({scale:g})">{lockup_body(way)}</g>'


def app_icon_svg() -> str:
    body = (
        f'<rect width="32" height="32" rx="7.2" fill="{DARK["bg"]}"/>'
        f'<rect x=".25" y=".25" width="31.5" height="31.5" rx="6.95" fill="none" '
        f'stroke="{DARK["line"]}" stroke-width=".5"/>' + lines(DARK["ink"], DARK["accent"])
    )
    return svg(512, 512, body, vb="0 0 32 32")


def favicon_svg() -> str:
    # Redrawn for 16 px: whole-pixel bar, a heavier line and one clear swing, so
    # the wave is still a wave when a pixel is two units wide.
    c = 'fill="none" stroke-linecap="round" stroke-width="4"'
    body = (
        f'<rect width="32" height="32" rx="7" fill="{DARK["bg"]}"/>'
        f'<path d="M7 10H25" stroke="{DARK["ink"]}" {c}/>'
        f'<path d="M7 23.5C9 17.5 11.5 17.5 13.5 21.2S17 22 19 22H25" '
        f'stroke="{DARK["accent"]}" {c}/>'
    )
    return svg(32, 32, body)


def banner_svg() -> str:
    """The README's animated logo: the lockup on its own dark ground, so it reads
    on a light or a dark page, with the wave running in from the left edge."""
    w, h = 960, 260
    s = 4.6
    x, y = (w - LOCKUP_W * s) / 2, (h - 32 * s) / 2
    c = 'fill="none" stroke-linecap="round"'
    bar_y, wave_y = y + Y_BAR * s, y + Y_WAVE * s
    left, right = x + 1.5 * s, x + LOCKUP_W * s + 2 * s
    rails = (
        f'<path d="M0 {bar_y:.1f}H{left - 20:.1f}M{right + 6:.1f} {bar_y:.1f}H{w}" '
        f'stroke="{DARK["violet"]}" stroke-opacity=".55" stroke-width="2" {c}/>'
        f'<path d="M{right + 6:.1f} {wave_y:.1f}H{w}" stroke="{DARK["accent"]}" '
        f'stroke-opacity=".55" stroke-width="2" {c}/>'
    )

    def lead(t: float) -> str:
        """The candidate's line on its way in: rough far out, calmer near the mark."""
        d, n = "", 60
        for i in range(n + 1):
            px = (left - 20) * i / n
            swing = 26 * (1 - i / n) ** 1.2 + 1.5
            py = wave_y - swing * math.sin(2 * math.pi * (px / 62 - 9 * t / LOOP))
            d += f"{'M' if not i else 'L'}{px:.1f} {py:.1f}"
        return d

    n = 54
    vals = ";".join(lead(i * LOOP / n) for i in range(n + 1))
    wave = (
        f'<path class="onpar-live" d="{lead(0)}" stroke="{DARK["accent"]}" stroke-opacity=".55" '
        f'stroke-width="2" stroke-linejoin="round" {c}><animate attributeName="d" '
        f'dur="{LOOP:g}s" repeatCount="indefinite" values="{vals}"/></path>'
        f'<path class="onpar-still" d="{lead(0)}" stroke="{DARK["accent"]}" '
        f'stroke-opacity=".55" stroke-width="2" {c}/>'
    )
    body = (
        MOTION_CSS
        + f'<rect width="{w}" height="{h}" rx="20" fill="{DARK["bg"]}"/>'
        + rails
        + wave
        + f'<g transform="translate({x:.1f} {y:.1f}) scale({s:g})">'
        + lockup_body("dark", animated=True)
        + "</g>"
    )
    return svg(w, h, body)


# --- tokens.css ---------------------------------------------------------------------

TYPE = {
    "font-sans": "Geist,ui-sans-serif,-apple-system,'Segoe UI',system-ui,sans-serif",
    "font-mono": "'Geist Mono',ui-monospace,'SF Mono',Menlo,monospace",
    "fs-2xs": "11px",
    "fs-xs": "12.5px",
    "fs-sm": "14.5px",
    "fs-base": "16px",
    "fs-md": "18px",
    "fs-lg": "21px",
    "fs-h2": "clamp(32px,4.6vw,60px)",
    "fs-h1": "clamp(42px,6.2vw,88px)",
    "track-tight": "-.045em",
    "track-caps": ".08em",
}
SHAPE = {
    "r-xs": "6px",
    "r-sm": "8px",
    "r-md": "12px",
    "r-lg": "16px",
    "r-xl": "24px",
    "sp-1": "4px",
    "sp-2": "8px",
    "sp-3": "12px",
    "sp-4": "16px",
    "sp-5": "24px",
    "sp-6": "32px",
    "sp-7": "48px",
    "sp-8": "96px",
}
MOTION = {
    "dur-fast": "160ms",
    "dur-base": "320ms",
    "dur-slow": "700ms",
    "ease-out": "cubic-bezier(.2,.7,.2,1)",
}
FACES = "".join(
    f"@font-face{{font-family:'{family}';src:url('../fonts/{file}') format('woff2');"
    "font-weight:100 900;font-style:normal;font-display:swap}\n"
    for family, file in (
        ("Geist", "Geist-Variable.woff2"),
        ("Geist Mono", "GeistMono-Variable.woff2"),
    )
)


def _decls(d: dict[str, str], indent: str = "  ") -> str:
    return "".join(f"{indent}--{k}:{v};\n" for k, v in d.items())


def tokens_css() -> str:
    return (
        "/* onpar design tokens. GENERATED by tools/brand.py; edit there, not here.\n"
        "   Dark is the default. [data-theme='light'] selects light, and with no\n"
        "   attribute set the reader's system preference decides.\n"
        "   Green: the open model, or proven. Violet: the closed, paid model.\n"
        "   Amber: an estimate, not measured. Red: refused or failed.\n"
        "   On a light surface green text is --accent-text; --accent is a fill. */\n"
        + FACES
        + ":root{\n  color-scheme:dark;\n"
        + _decls(DARK)
        + _decls(TYPE)
        + _decls(SHAPE)
        + _decls(MOTION)
        + "}\n"
        "/* Earlier names, kept as aliases. New CSS uses the names above. */\n"
        ":root,:root[data-theme]{\n" + _decls(LEGACY) + "}\n"
        ":root[data-theme='light']{\n  color-scheme:light;\n" + _decls(LIGHT) + "}\n"
        "@media (prefers-color-scheme:light){\n"
        "  :root:not([data-theme='dark']){\n    color-scheme:light;\n"
        + _decls(LIGHT, "    ")
        + "  }\n}\n"
        "@media (prefers-reduced-motion:reduce){\n"
        "  :root{--dur-fast:0ms;--dur-base:0ms;--dur-slow:0ms}\n}\n"
        "/* Brand images come in a dark and a light colourway; show the one that\n"
        "   matches the theme by the same rule the tokens follow. */\n"
        ".for-light{display:none}\n"
        ":root[data-theme='light'] .for-light{display:inline-block}\n"
        ":root[data-theme='light'] .for-dark{display:none}\n"
        "@media (prefers-color-scheme:light){\n"
        "  :root:not([data-theme='dark']) .for-light{display:inline-block}\n"
        "  :root:not([data-theme='dark']) .for-dark{display:none}\n}\n"
    )


# --- write and check ---------------------------------------------------------------


def files() -> dict[str, str]:
    return {
        "mark.svg": mark_svg("light"),
        "mark-on-dark.svg": mark_svg("dark"),
        "mark-mono-black.svg": mark_svg("black"),
        "mark-mono-white.svg": mark_svg("white"),
        "lockup-horizontal.svg": lockup_h_svg("light"),
        "lockup-horizontal-on-dark.svg": lockup_h_svg("dark"),
        "lockup-horizontal-mono-black.svg": lockup_h_svg("black"),
        "lockup-horizontal-mono-white.svg": lockup_h_svg("white"),
        "lockup-stacked.svg": lockup_v_svg("light"),
        "lockup-stacked-on-dark.svg": lockup_v_svg("dark"),
        "mark-animated.svg": mark_svg("dark", animated=True),
        "logo-animated.svg": lockup_h_svg("light", animated=True),
        "logo-animated-on-dark.svg": lockup_h_svg("dark", animated=True),
        "logo-banner.svg": banner_svg(),
        "app-icon.svg": app_icon_svg(),
        "favicon.svg": favicon_svg(),
        "tokens.css": tokens_css(),
    }


def _luminance(hex_: str) -> float:
    rgb = [int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def contrast_table() -> list[tuple[str, str, str, float]]:
    """(theme, text, ground, ratio) for every pair the pages set text in."""
    rows = []
    for theme, p in (("dark", DARK), ("light", LIGHT)):
        for ink in ("ink", "ink2", "accent-text", "violet", "amber", "red"):
            for ground in ("bg", "surface", "raised"):
                rows.append((theme, ink, ground, contrast(p[ink], p[ground])))
        rows.append((theme, "on-accent", "accent", contrast(p["on-accent"], p["accent"])))
        rows.append(
            (theme, "accent-text", "accent-wash", contrast(p["accent-text"], p["accent-wash"]))
        )
        rows.append((theme, "ink", "accent-wash", contrast(p["ink"], p["accent-wash"])))
    return rows


def check(name: str, text: str) -> None:
    """The repo's SVG rules (tests/test_docs_lab.py), applied to brand files."""
    if not name.endswith(".svg"):
        assert "--accent:" in text and "[data-theme='light']" in text, name
        return
    head = text[:600]
    vb = re.search(r'viewBox="([\d.\- ]+)"', head)
    wh = re.search(r'width="([\d.]+)"\s+height="([\d.]+)"', head)
    assert vb and wh, f"{name}: needs viewBox, width and height"
    _, _, vw, vh = map(float, vb.group(1).split())
    w, h = map(float, wh.groups())
    assert abs(w / h - vw / vh) < 0.01, f"{name}: {w}x{h} vs viewBox {vw}x{vh}"
    assert "<text" not in text, f"{name}: brand art carries no live text"
    if "<animate" in text:
        assert "prefers-reduced-motion" in text and "onpar-still" in text, name


def raster() -> None:
    """logo.gif: every frame drawn from the same function as the SVG, shot once
    as a contact sheet in headless Chrome and cut apart by ffmpeg."""
    if not (pathlib.Path(CHROME).exists() and shutil.which("ffmpeg")):
        sys.exit("brand --raster needs Google Chrome and ffmpeg on PATH")
    fps, w, h, cols = 20, 640, 220, 10
    n = int(LOOP * fps)
    rows = math.ceil(n / cols)
    s = 5.2
    x, y = (w - LOCKUP_W * s) / 2, (h - 32 * s) / 2
    c = f'fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="{STROKE}"'
    cells = []
    for i in range(n):
        d = _path(_moving(i / fps))
        cells.append(
            f'<g transform="translate({(i % cols) * w + x:.1f} {(i // cols) * h + y:.1f}) '
            f'scale({s})"><rect width="32" height="32" rx="8" fill="{DARK["raised"]}"/>'
            f'<path d="{BAR}" stroke="{DARK["ink"]}" {c}/>'
            f'<path d="{d}" stroke="{DARK["accent"]}" {c}/>{word(DARK["ink"])}</g>'
        )
    sheet = svg(
        w * cols,
        h * rows,
        f'<rect width="100%" height="100%" fill="{DARK["bg"]}"/>' + "".join(cells),
    )
    with tempfile.TemporaryDirectory() as tmp:
        src, png = pathlib.Path(tmp) / "sheet.svg", pathlib.Path(tmp) / "sheet.png"
        src.write_text(sheet)
        subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             f"--user-data-dir={tmp}/profile", f"--window-size={w * cols},{h * rows}",
             f"--screenshot={png}", src.as_uri()],
            check=True, capture_output=True, timeout=120,
        )  # fmt: skip
        for out in OUTS:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(png), "-vf",
                 f"untile={cols}x{rows},setpts=N/({fps}*TB),split[a][b];"
                 "[a]palettegen=max_colors=48[p];[b][p]paletteuse=dither=none",
                 "-r", str(fps), "-loop", "0", str(out / "logo.gif")],
                check=True,
            )  # fmt: skip
    print(f"brand: logo.gif, {n} frames at {fps} fps, {(OUTS[0] / 'logo.gif').stat().st_size} B")


def main() -> None:
    out = files()
    for d in OUTS:
        d.mkdir(parents=True, exist_ok=True)
        for name, text in out.items():
            (d / name).write_text(text)
    FAVICON.write_text(out["favicon.svg"])
    for d in OUTS:
        for name in out:
            check(name, (d / name).read_text())
    check("favicon.svg", FAVICON.read_text())
    # The loop must close: the last frame is the first.
    f = frames()
    assert f[0] == f[-1], "the animation jumps when it loops"
    failed = [r for r in contrast_table() if r[3] < 4.5]
    assert not failed, f"below WCAG AA: {failed}"
    print(f"brand: {len(out)} files -> " + ", ".join(str(d.relative_to(ROOT)) for d in OUTS))
    if "--contrast" in sys.argv:
        for theme, ink, ground, ratio in contrast_table():
            print(f"  {theme:<6} {ink:<12} on {ground:<12} {ratio:5.2f}:1")
    if "--raster" in sys.argv:
        raster()


if __name__ == "__main__":
    main()
