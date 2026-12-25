#!/usr/bin/env python3
"""Generate onpar's brand: the mark, the wordmark, the icons, the animation and the tokens.

Every brand file is written by this script. Nobody hand-edits an SVG under
site/assets/brand/ or docs/assets/brand/; change the geometry (tools/marks.py) or
the palette (here) and run it again. Why it looks like this: docs/brand/README.md.

    python3 tools/brand.py                          # every SVG, the tokens, the checks
    python3 tools/brand.py --raster                 # also the GIFs and og.png (Chrome, ffmpeg)
    python3 tools/brand.py --concept cortex --raster  # switch the logo, everywhere
    python3 tools/brand.py --palette kiln --raster    # switch every colour, everywhere
    python3 tools/brand.py --sheet                  # the contact sheet of every round

Writes the same files to site/assets/brand/ (what the site serves) and
docs/assets/brand/ (what the README links), plus site/public/favicon.svg for
the Starlight docs. `--concept` records the choice in docs/brand/concept.txt and also
redraws what carries the mark: the app, the terminal captures and the social card.
Then it re-reads every file it wrote and checks it, and checks every text colour
pair against WCAG AA.

Motion is CSS on `transform` and `opacity`, inside a `prefers-reduced-motion` query,
so the file is small, runs inside an <img>, and holds the finished mark when still.
"""

from __future__ import annotations

import argparse
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import marks
import marks3
import marks4
from marks import LOOP, Concept
from palettes import PALETTES

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONCEPTS = marks.CONCEPTS | marks3.CONCEPTS | marks4.CONCEPTS
OUTS = (ROOT / "site" / "assets" / "brand", ROOT / "docs" / "assets" / "brand")
FAVICON = ROOT / "site" / "public" / "favicon.svg"
CHOICE = ROOT / "docs" / "brand" / "concept.txt"
PALETTE_CHOICE = ROOT / "docs" / "brand" / "palette.txt"
SHEET = ROOT / "docs" / "brand"
APP = ROOT / "src" / "onpar"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# --- palette ------------------------------------------------------------------
# Meaning is fixed everywhere: green is the open model, or proven. Violet is the
# closed, paid model. Amber is an estimate. Red is refused or failed. The values are
# worked out in tools/palettes.py; docs/brand/palette.txt says which set is applied.
PALETTE = PALETTES[PALETTE_CHOICE.read_text().strip()]
DARK, LIGHT = PALETTE.hex("dark"), PALETTE.hex("light")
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

# --- the mark -------------------------------------------------------------------


def chosen() -> Concept:
    return CONCEPTS[CHOICE.read_text().strip()]


def motion(css: str) -> str:
    """The concept's CSS, for a reader who has not asked for less motion."""
    return f"<style>@media (prefers-reduced-motion:no-preference){{{css}}}</style>"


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
#: The letters sit level with the mark: the middle of their x-height is its middle.
WORD_SCALE = 13.6 / WORD_XH
WORD_X, WORD_BASE = 36.6, 16 + 13.6 / 2
LOCKUP_W = WORD_X + WORD_W * WORD_SCALE + 1.5

#: (closed model, open model, hardware and word) for each colourway. Violet is the closed
#: model and green the open one, here as everywhere else.
WAYS = {
    "light": (LIGHT["violet"], LIGHT["mark-open"], LIGHT["ink"]),
    "dark": (DARK["violet"], DARK["mark-open"], DARK["ink"]),
    "black": ("#000000", "#000000", "#000000"),
    "white": ("#ffffff", "#ffffff", "#ffffff"),
}


def mark_body(
    way: str, animated: bool = False, c: Concept | None = None, plain: bool = False
) -> str:
    """The mark's drawing. `plain` asks for the one with fewer parts, for 30 to 64 px."""
    c = c or chosen()
    text = (c.plain if plain and c.plain else c.art)(*WAYS[way])
    if animated:
        return text
    # What a still mark never shows is only weight.
    text = re.sub(r'<path[^>]* opacity="0"/>', "", text)
    return re.sub(r' class="[a-z]{2}-[^"]*"', "", text)


def small_mark(x: float, y: float, size: float, way: str = "dark") -> str:
    """The 16 px drawing as a nested <svg>, for a title bar in another picture."""
    return (
        f'<svg x="{x:g}" y="{y:g}" width="{size:g}" height="{size:g}" viewBox="0 0 32 32">'
        f"{chosen().small(*WAYS[way])}</svg>"
    )


#: The o cut down the middle, for a mark that is two equal halves. Its outline has points at
#: the top and bottom of both curves, so each half is those same curves, closed.
O_LEFT = (
    "M264 12 Q185 12 126 -22 Q66 -57 34 -120 Q1 -182 1 -267 Q1 -352 34 -414 Q66 -477 126 -512 "
    "Q185 -546 264 -546 V-442 Q202 -442 168 -396 Q134 -350 134 -267 Q134 -184 168 -138 Q202 -92 "
    "264 -92 Z "
)
O_RIGHT = (
    "M320 -546 Q399 -546 458 -512 Q517 -477 550 -414 Q582 -352 582 -267 Q582 -182 550 -120 Q517 "
    "-57 458 -22 Q399 12 320 12 V-92 Q381 -92 415 -138 Q449 -184 449 -267 Q449 -350 415 -396 "
    "Q381 -442 320 -442 Z "
)


def word(
    color: str, x: float = WORD_X, base: float = WORD_BASE, scale: float = WORD_SCALE,
    c: Concept | None = None,
) -> str:  # fmt: skip
    d = WORD_D
    if (c or chosen()).cleft:
        d = O_LEFT + O_RIGHT + WORD_D[WORD_D.index("M645") :]
    return (
        f'<path transform="translate({x:.3f} {base:.3f}) scale({scale:.5f})" '
        f'd="{d}" fill="{color}"/>'
    )


# --- documents --------------------------------------------------------------------


def svg(w: float, h: float, body: str, vb: str | None = None, label: str = "onpar") -> str:
    vb = vb or f"0 0 {w:g} {h:g}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" width="{w:g}" '
        f'height="{h:g}" role="img" aria-label="{label}">{body}</svg>\n'
    )


def mark_svg(way: str, size: int = 64, animated: bool = False, c: Concept | None = None) -> str:
    c = c or chosen()
    css = motion(c.css) if animated else ""
    return svg(size, size, css + mark_body(way, animated, c), vb="0 0 32 32")


def lockup_body(
    way: str, animated: bool = False, c: Concept | None = None, plain: bool = False
) -> str:
    return mark_body(way, animated, c, plain) + word(WAYS[way][2], c=c)


def lockup_h_svg(way: str, animated: bool = False, c: Concept | None = None) -> str:
    """The still one is drawn for a title bar, 32 px high, so it uses the simpler mark."""
    c = c or chosen()
    w = round(LOCKUP_W)
    if animated:
        body = motion(c.css) + lockup_body(way, animated, c, plain=True)
    else:
        body = c.small(*WAYS[way]) + word(WAYS[way][2], c=c)
    return svg(w * 3, 96, body, vb=f"0 0 {w} 32")


def lockup_v_svg(way: str) -> str:
    scale = 0.0185
    w = 60
    body = f'<g transform="translate({(w - 32) / 2:g} 1)">{mark_body(way)}</g>' + word(
        WAYS[way][2], (w - WORD_W * scale) / 2, 48, scale
    )
    return svg(w * 3, 54 * 3, body, vb=f"0 0 {w} 54")


def mark_group(way: str, x: float, y: float, size: float) -> str:
    """The still mark as a <g> with its corner at (x, y), for composing into another SVG."""
    return f'<g transform="translate({x:g} {y:g}) scale({size / 32:g})">{mark_body(way)}</g>'


def app_icon_svg() -> str:
    body = (
        f'<rect width="32" height="32" rx="7.2" fill="{DARK["bg"]}"/>'
        f'<rect x=".25" y=".25" width="31.5" height="31.5" rx="6.95" fill="none" '
        f'stroke="{DARK["line"]}" stroke-width=".5"/>'
        f'<g transform="translate(5.6 5.6) scale(.65)">{mark_body("dark")}</g>'
    )
    return svg(512, 512, body, vb="0 0 32 32")


def favicon_svg() -> str:
    # At 16 px the tile leaves ten pixels for the mark, so it is drawn for ten: on the
    # halves, three lines of two pixels with two-pixel gaps.
    c = chosen()
    k = 22 / 28
    art = (c.tiny or c.small)(*WAYS["dark"])
    return svg(
        32,
        32,
        f'<rect width="32" height="32" rx="7" fill="{DARK["bg"]}"/>'
        f'<g transform="translate({16 - 16 * k:.3f} {16 - 16 * k:.3f}) scale({k:.4f})">{art}</g>',
    )


def lanes(x: float, w: float, ys: list[float], h: float, ink: str, cls: str) -> tuple[str, str]:
    """Rows of tokens moving right for ever, and the CSS that moves them. Every row goes
    round in one loop, so a GIF closes, and each has its own length, so speeds differ."""
    out = css = ""
    for i, y in enumerate(ys):
        run, at, k, toks = (360, 300, 420, 330)[i % 4], 0, i * 2 + 1, ""
        while at < run - 24:
            tw = min((26, 58, 38, 84, 30, 48)[k % 6], run - at - 8)
            for off in range(-run, round(w) + run, run):
                toks += f'<rect x="{at + off}" y="{y:g}" width="{tw}" height="{h:g}" rx="2"/>'
            at, k = at + tw + 8, k + 1
        out += f'<g class="{cls}{i}">{toks}</g>'
        css += (
            f"@keyframes {cls}{i}{{to{{transform:translateX({run}px)}}}}"
            f".{cls}{i}{{animation:{cls}{i} {LOOP}s linear infinite}}"
        )
    return f'<g transform="translate({x:.0f} 0)" fill="{ink}">{out}</g>', css


def scene(w: int, h: int, s: float, named: bool) -> tuple[str, str]:
    """What onpar does, in one line: your requests go into a machine you own, and tokens
    come out. On its own dark ground, so it reads on a light or a dark page."""
    wide = LOCKUP_W if named else 32
    x, y = (w - wide * s) / 2, (h - 32 * s) / 2
    left, right = x - 5 * s, x + (wide + 5) * s
    ys = [y + (5 + 6.2 * i) * s for i in range(4)]
    ask, a_css = lanes(0, left, ys, 2.6 * s, DARK["weight"], "ask")
    say, s_css = lanes(right, w - right, ys, 2.6 * s, DARK["accent"], "say")

    def fade(name: str, x0: float, x1: float, a: float, b: float) -> str:
        return (
            f'<linearGradient id="g{name}" x1="0" x2="1">'
            f'<stop stop-color="#fff" stop-opacity="{a}"/>'
            f'<stop offset="1" stop-color="#fff" stop-opacity="{b}"/></linearGradient>'
            f'<mask id="m{name}"><rect x="{x0:.0f}" width="{x1 - x0:.0f}" height="{h}" '
            f'fill="url(#g{name})"/></mask>'
        )

    body = (
        f"<defs>{fade('a', 0, left, 0, 0.5)}{fade('s', right, w, 0.75, 0)}"
        f'<clipPath id="c"><rect width="{w}" height="{h}" rx="20"/></clipPath></defs>'
        f'<g clip-path="url(#c)"><rect width="{w}" height="{h}" fill="{DARK["bg"]}"/>'
        f'<g mask="url(#ma)">{ask}</g><g mask="url(#ms)">{say}</g>'
        f'<g transform="translate({x:.1f} {y:.1f}) scale({s:g})">'
        + (lockup_body("dark", animated=True) if named else mark_body("dark", animated=True))
        + "</g></g>"
    )
    return body, chosen().css + a_css + s_css


def banner_svg() -> str:
    body, css = scene(960, 260, 4.5, named=True)
    return svg(960, 260, motion(css) + body)


def hero_svg() -> str:
    body, css = scene(960, 420, 9.5, named=False)
    return svg(960, 420, motion(css) + body)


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
        "/* A panel that stays dark in both themes, such as a terminal. */\n"
        ".on-dark{\n  color-scheme:dark;\n" + _decls(DARK) + "}\n"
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
        "mark-animated-on-light.svg": mark_svg("light", animated=True),
        "logo-animated.svg": lockup_h_svg("light", animated=True),
        "logo-animated-on-dark.svg": lockup_h_svg("dark", animated=True),
        "logo-banner.svg": banner_svg(),
        "logo-hero.svg": hero_svg(),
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
        pairs = [
            (ink, ground)
            for ink in ("ink", "ink2", "accent-text", "violet", "amber", "red")
            for ground in ("bg", "surface", "raised", "sunken")
        ]
        pairs += [("on-accent", "accent"), ("on-accent", "accent-hover"), ("on-red", "red")]
        pairs += [(ink, "accent-wash") for ink in ("accent-text", "ink", "ink2")]
        pairs += [(ink, "amber-wash") for ink in ("amber", "ink")]
        pairs += [(ink, "red-wash") for ink in ("red", "ink")]
        rows += [(theme, ink, ground, contrast(p[ink], p[ground])) for ink, ground in pairs]
    return rows


def component_table() -> list[tuple[str, str, str, float]]:
    """The same, for what is not text: control edges, bars, focus rings and the logo."""
    return [
        (theme, part, ground, contrast(p[part], p[ground]))
        for theme, p in (("dark", DARK), ("light", LIGHT))
        for part in ("edge", "accent", "mark-open", "context", "weight", "violet", "amber", "red")
        for ground in ("bg", "surface")
    ]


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
    assert "<animate" not in text, f"{name}: move it with CSS, which reduced motion can stop"
    if "@keyframes" in text:
        assert "prefers-reduced-motion:no-preference" in text, name


def shoot(page: str, out: pathlib.Path, w: int, h: int) -> None:
    """One screenshot of an HTML page, in headless Chrome."""
    if not pathlib.Path(CHROME).exists():
        sys.exit("this needs Google Chrome")
    with tempfile.TemporaryDirectory() as tmp:
        src = pathlib.Path(tmp) / "page.html"
        src.write_text(f"<!doctype html><meta charset=utf-8>{page}")
        out.unlink(missing_ok=True)
        subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             f"--user-data-dir={tmp}/profile", f"--window-size={w},{h}",
             f"--screenshot={out}", src.as_uri()],
            capture_output=True, timeout=300,
        )  # fmt: skip
        # Chrome can write the picture and still exit with an error, so look for the picture.
        assert out.exists(), f"Chrome did not write {out.name}"


def stills(cells: str, count: int) -> str:
    """Script that stops the clock of the i-th `cells` element at the i-th of `count`
    moments through the loop. Works per group of `count`, so a page can hold many strips.
    The styles are then written down and the animations dropped: Chrome gives each animated
    part a layer, and with ninety frames on a page it ran out and left parts undrawn."""
    return (
        f"<script>document.querySelectorAll('{cells}').forEach((d,i)=>d.getAnimations("
        f"{{subtree:true}}).forEach(a=>{{a.pause();"
        f"a.currentTime=(i%{count})*{LOOP * 1000 / count:g};a.commitStyles();a.cancel()"
        "}))</script>"
    )


def gif(name: str, body: str, css: str, vb: tuple[float, float], w: int, h: int, fps: int) -> None:
    """The animated SVG itself, once per frame on one page with its clock stopped at that
    frame's time, shot as a contact sheet and cut apart by ffmpeg."""
    if not shutil.which("ffmpeg"):
        sys.exit("brand --raster needs ffmpeg on PATH")
    n, cols = LOOP * fps, 10
    rows = math.ceil(n / cols)
    one = svg(w, h, body, vb=f"0 0 {vb[0]:g} {vb[1]:g}")
    page = (
        f"<style>{css}body{{margin:0;background:{DARK['bg']};display:grid;"
        f"grid-template-columns:repeat({cols},{w}px);grid-auto-rows:{h}px}}"
        "div{overflow:hidden}svg{display:block}</style>"
        + f"<div>{one}</div>" * n
        + stills("div", n)
    )
    with tempfile.TemporaryDirectory() as tmp:
        png = pathlib.Path(tmp) / "sheet.png"
        shoot(page, png, w * cols, h * rows)
        for out in OUTS:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(png), "-vf",
                 f"untile={cols}x{rows},setpts=N/({fps}*TB),split[a][b];"
                 "[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=none",
                 "-r", str(fps), "-loop", "0", str(out / name)],
                check=True,
            )  # fmt: skip
    print(f"brand: {name}, {n} frames at {fps} fps, {(OUTS[0] / name).stat().st_size} B")


def raster() -> None:
    """The GIFs, for places that refuse an SVG, and the social card."""
    vw, s = round(LOCKUP_W), 4.4
    pad = f'<g transform="translate({(640 / s - vw) / 2:.2f} {(220 / s - 32) / 2:.2f})">'
    body = f"{pad}{lockup_body('dark', animated=True)}</g>"
    gif("logo.gif", body, chosen().css, (640 / s, 220 / s), 640, 220, 20)
    body, css = scene(960, 420, 9.5, named=False)
    gif("logo-hero.gif", body, css, (960, 420), 960, 420, 15)
    card = ROOT / "site" / "assets" / "og-card.svg"
    if card.exists():
        shoot(f"<style>body{{margin:0}}svg{{display:block}}</style>{card.read_text()}",
              card.with_name("og.png"), 1200, 630)  # fmt: skip


def sheet() -> None:
    """Every round of concepts, at every size, dark, light, in one colour and with the word.
    Later rounds also get six moments of the animation, and the last its best three in place."""
    for name, concepts in (
        ("concepts", marks.CONCEPTS),
        ("concepts3", marks3.CONCEPTS),
        ("concepts4", marks4.CONCEPTS),
    ):
        contact_sheet(name, concepts)


def own_ids(text: str, tag: str) -> str:
    """The same drawing with ids of its own, for a page that holds it in more than one colour."""
    return re.sub(r'( id="|url\(#)', rf"\g<1>{tag}", text)


def in_place(c: Concept, tmp: pathlib.Path) -> str:
    """The concept on the real landing page and in the real app's rail, as two pictures."""
    art = SHEET / "concepts4"
    nav = tmp / f"{c.name}-nav.svg"
    nav.write_text(lockup_h_svg("dark", c=c))
    page = (ROOT / "site" / "index.html").read_text()
    page = re.sub(r"<!DOCTYPE html>|<script.*?</script>", "", page, flags=re.S)
    page = re.sub(r"<picture>[^\n]*mark-animated-on-light[^\n]*</picture>", "", page)
    page = page.replace('<source media="(prefers-reduced-motion:reduce)"', "<source media=not-all")
    page = page.replace("assets/brand/mark-animated.svg", (art / f"{c.name}.svg").as_uri())
    page = page.replace("assets/brand/lockup-horizontal-on-dark.svg", nav.as_uri())
    page = page.replace('<html lang="en"', '<html lang="en" data-theme="dark"')
    page = page.replace("<head>", f'<head><base href="{(ROOT / "site").as_uri()}/">')
    shoot(page, tmp / f"{c.name}-site.png", 1440, 900)
    app = (APP / "workbench.html").read_text()
    app = re.sub(r"<!doctype html>|<link[^>]*>|<script.*?</script>", "", app, flags=re.S)
    app = re.sub(r"(<!-- gen:mark-nav -->).*?(<!-- /gen:mark-nav -->)",
                 lambda m: m[1] + '<svg class="logo" viewBox="0 0 32 32">'
                 + mark_body("dark", c=c, plain=True) + "</svg>" + m[2],
                 app, flags=re.S)  # fmt: skip
    app = app.replace('<div id="frame" hidden>', '<div id="frame">')
    app = app.replace('aria-labelledby="t-home" hidden', 'aria-labelledby="t-home"')
    css = (APP / "workbench.css").read_text() + ":root{color-scheme:dark}"
    shoot(f"<style>{css}</style>{app}", tmp / f"{c.name}-app.png", 1440, 900)
    return "".join(
        f'<img src="{(tmp / f"{c.name}-{where}.png").as_uri()}" width="980">'
        for where in ("site", "app")
    )


def contact_sheet(name: str, concepts: dict[str, Concept]) -> None:
    art = SHEET / name
    art.mkdir(exist_ok=True)
    film, last = name != "concepts", name == "concepts4"
    rows = "".join(f"<style>{c.css}</style>" for c in concepts.values() if film)

    def pic(size: int, body: str, way: str) -> str:
        return svg(size, size, own_ids(body, way), vb="0 0 32 32")

    for c in concepts.values():
        for file, text in (
            (f"{c.name}.svg", mark_svg("dark", 256, c=c)),
            (f"{c.name}-on-light.svg", mark_svg("light", 256, c=c)),
            (f"{c.name}-animated.svg", mark_svg("dark", 256, animated=True, c=c)),
        ):
            check(file, text)
            (art / file).write_text(text)
        rows += f"<section><h2>{c.title}<i>{c.name}</i></h2>"
        for ways, bg in ((("dark", "white"), DARK["bg"]), (("light", "black"), LIGHT["bg"])):
            big = pic(512, mark_body(ways[0], c=c), ways[0])
            rows += f'<div style="background:{bg}">{big}<p>'
            for way in ways:
                rows += "<span>" + pic(128, mark_body(way, c=c), way)
                rows += pic(64, mark_body(way, c=c, plain=True), way)
                rows += pic(32, c.small(*WAYS[way]), way)
                rows += pic(16, (c.tiny or c.small)(*WAYS[way]), way)
                rows += "</span>" + lockup_h_svg(way, c=c)
            rows += "</p></div>"
        if film:
            still = pic(150, mark_body("dark", True, c), "dark")
            rows += f'<div class="film" style="background:{DARK["bg"]}">'
            rows += f"<b>{still}</b>" * 6 + "</div>"
        rows += "</section>"
    with tempfile.TemporaryDirectory() as tmp:
        best = list(concepts.values())[:3] if last else []
        for c in best:
            rows += f"<section><h2>{c.title}, in place<i>{c.name}</i></h2>"
            rows += f"{in_place(c, pathlib.Path(tmp))}</section>"
        page = (
            f"<style>body{{margin:0;background:{DARK['line']};color:{DARK['ink']};"
            "font:500 30px Geist,-apple-system,sans-serif}img{display:block}"
            "section{display:grid;grid-template-columns:1fr 1fr;padding:22px 30px 10px;gap:0}"
            "h2{grid-column:1/-1;font-size:34px;margin:0 0 14px}"
            "i{font:400 24px ui-monospace,monospace;opacity:.6;margin-left:18px}"
            "div{display:flex;gap:44px;padding:34px;align-items:center}"
            "p{margin:0;display:grid;gap:22px}span{display:flex;align-items:end;gap:20px}"
            ".film{grid-column:1/-1;justify-content:space-between;padding:24px 60px;margin-top:4px}"
            "</style>" + rows + stills(".film b", 6)
        )
        tall = (880 if film else 690) * len(concepts) + 710 * len(best)
        shoot(page, SHEET / f"{name}.png", 2060, tall)
    print(f"brand: {len(concepts)} concepts -> docs/brand/{name}.png, docs/brand/{name}/")


def inject(path: pathlib.Path, a: str, b: str, body: str) -> None:
    text = path.read_text()
    assert text.count(a) == text.count(b) == 1, f"{path.name}: expected one {a} and one {b}"
    path.write_text(text[: text.index(a) + len(a)] + body + text[text.index(b) :])


def app_mark() -> None:
    """The mark inside the app. It is inline, because the app's policy allows no image,
    and it moves while `data-busy` is set, and once under `data-done` when work ends. A
    still mark means nothing is running."""
    c = chosen()
    body = (
        '<svg class="logo" viewBox="0 0 32 32" aria-hidden="true">'
        f"{(c.plain or c.art)('var(--violet-mark)', 'var(--mark-open)', 'var(--ink)')}</svg>"
    )
    for slot in ("locked", "nav"):
        tag = f"gen:mark-{slot} -->"
        inject(APP / "workbench.html", f"<!-- {tag}", f"<!-- /{tag}", body)
    css = ""
    for state, rules in (("busy", c.work or c.css), ("done", c.done)):
        css += re.sub(r"(^|[},])\.([a-z]{2}-)", rf"\1[data-{state}] .logo .\2", rules)
    css = css.replace("@keyframes", "\n@keyframes").strip()
    inject(APP / "workbench.css", "/* gen:mark */", "/* /gen:mark */", f"\n{css}\n")


#: The app's name for a token, where it differs. The app was written first.
APP_NAMES = {
    "wash": "accent-wash",
    "m-weights": "mark-open",
    "m-context": "context",
    "m-overhead": "weight",
    "violet-mark": "violet",
}
APP_TOKENS = [
    "bg",
    "surface",
    "raised",
    "sunken",
    "line",
    "edge",
    "ink",
    "ink2",
    "accent",
    "accent-hover",
    "on-accent",
    "accent-text",
    "wash",
    "violet",
    "amber",
    "amber-wash",
    "red",
    "red-wash",
    "m-weights",
    "m-context",
    "m-overhead",
    "violet-mark",
    "mark-open",
]


def app_tokens() -> str:
    """Every app colour as `light-dark(light,dark)`, so neither theme can miss one."""

    def both(name: str, alpha: tuple[float, float] | None = None) -> str:
        pair = []
        for i, pal in enumerate((LIGHT, DARK)):
            # On a light page a raised card is white, and its shadow does the raising.
            h = pal["surface" if (i, name) == (0, "raised") else name].lower()
            if alpha:
                h = f"rgb({' '.join(str(int(h[j : j + 2], 16)) for j in (1, 3, 5))}/{alpha[i]:g})"
            pair.append(h)
        return f"light-dark({','.join(pair)})"

    out = "".join(f"  --{t}:{both(APP_NAMES.get(t, t))};\n" for t in APP_TOKENS)
    return (
        out
        + f"  --glow:{both('accent-text', (0.12, 0.12))};\n"
        + f"  --closed-light:{both('violet', (0.05, 0.06))};\n"
        + f"  --open-light:{both('accent-text', (0.05, 0.05))};\n  "
    )


def apply_palette() -> None:
    """The colours, in the three places that cannot read tokens.css: the app, whose policy
    allows no other sheet, the terminal, and the brief, which is one file by design."""
    inject(APP / "workbench.css", "/* gen:palette */", "/* /gen:palette */", f"\n{app_tokens()}")
    body = "".join(f'    "{k}": "{v.lower()}",\n' for k, v in PALETTE.terminal().items())
    inject(APP / "term.py", "# gen:palette", "# /gen:palette", f"\n{body}    ")

    def brief(p: dict[str, str]) -> str:
        names = dict(bg="bg", card="surface", ink="ink", muted="ink2", line="line-strong")
        names |= dict(good="accent-text", bad="red", warn="amber")
        return ":root{" + ";".join(f"--{k}:{p[v].lower()}" for k, v in names.items()) + "}"

    css = f"\n{brief(LIGHT)}\n@media(prefers-color-scheme:dark){{{brief(DARK)}}}\n"
    inject(APP / "brief.py", "/* gen:palette */", "/* /gen:palette */", css)
    readme = ROOT / "README.md"
    readme.write_text(
        re.sub(
            r"(badge/(?:status-beta|tests-\d+)-)[0-9A-F]{6}",
            lambda m: m[1] + LIGHT["accent"][1:],
            readme.read_text(),
        )
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate onpar's brand files.")
    ap.add_argument("--concept", choices=CONCEPTS, help="switch the logo to this concept")
    ap.add_argument("--palette", choices=PALETTES, help="switch every colour to this palette")
    ap.add_argument("--raster", action="store_true", help="also the GIFs and og.png")
    ap.add_argument("--sheet", action="store_true", help="the contact sheets of every concept")
    ap.add_argument("--contrast", action="store_true", help="print the contrast table")
    args = ap.parse_args()
    if args.palette and args.palette != PALETTE.name:
        # The colours are read at import, here and in the scripts below, so start again.
        PALETTE_CHOICE.write_text(args.palette + "\n")
        os.execv(sys.executable, [sys.executable, __file__, *sys.argv[1:]])
    if args.concept:
        CHOICE.write_text(args.concept + "\n")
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
    app_mark()
    apply_palette()
    failed = [r for r in contrast_table() if r[3] < 4.5]
    assert not failed, f"below WCAG AA: {failed}"
    faint = [r for r in component_table() if r[3] < 3]
    assert not faint, f"too faint for a control, a bar or the logo: {faint}"
    print(f"brand: {chosen().name}, {len(out)} files -> "
          + ", ".join(str(d.relative_to(ROOT)) for d in OUTS))  # fmt: skip
    if args.contrast:
        for need, rows in ((4.5, contrast_table()), (3, component_table())):
            print(f"  {PALETTE.name}: at least {need} to 1")
            for theme, ink, ground, ratio in rows:
                print(f"  {theme:<6} {ink:<12} on {ground:<12} {ratio:5.2f}:1")
    if args.concept or args.palette:  # everything else that carries the mark or a colour
        import diagrams
        import illustrations
        import shots

        illustrations.main()
        shots.main()
        if args.palette:
            subprocess.run([sys.executable, str(ROOT / "tools" / "diagrams.py")], check=True)
        else:
            diagrams.og_card()
    if args.raster:
        raster()
    if args.sheet:
        sheet()


if __name__ == "__main__":
    main()
