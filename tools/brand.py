#!/usr/bin/env python3
"""Generate onpar's brand: the mark, the wordmark, the icons, the animation and the tokens.

Every brand file is written by this script. Nobody hand-edits an SVG under
site/assets/brand/ or docs/assets/brand/; change the geometry (tools/marks.py) or
the palette (here) and run it again. Why it looks like this: docs/brand/README.md.

    python3 tools/brand.py                          # every SVG, the tokens, the checks
    python3 tools/brand.py --raster                 # also logo.gif and og.png (Chrome, ffmpeg)
    python3 tools/brand.py --concept parity --raster  # switch the logo, everywhere
    python3 tools/brand.py --sheet                  # docs/brand/concepts.png, all eight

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
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from marks import CONCEPTS, LOOP, Concept

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTS = (ROOT / "site" / "assets" / "brand", ROOT / "docs" / "assets" / "brand")
FAVICON = ROOT / "site" / "public" / "favicon.svg"
CHOICE = ROOT / "docs" / "brand" / "concept.txt"
SHEET = ROOT / "docs" / "brand"
APP = ROOT / "src" / "onpar"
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
    "mark-open": "#C8F53C",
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
    "mark-open": "#5C9A00",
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

#: (closed half, open half, word) for each colourway. Violet is the closed model and
#: green the open one, here as everywhere else.
WAYS = {
    "light": (LIGHT["violet"], LIGHT["mark-open"], LIGHT["ink"]),
    "dark": (DARK["violet"], DARK["mark-open"], DARK["ink"]),
    "black": ("#000000", "#000000", "#000000"),
    "white": ("#ffffff", "#ffffff", "#ffffff"),
}


def mark_body(way: str, animated: bool = False, c: Concept | None = None) -> str:
    a, b, _ = WAYS[way]
    text = (c or chosen()).art(a, b)
    return text if animated else re.sub(r' class="om-[^"]*"', "", text)


def small_mark(x: float, y: float, size: float, way: str = "dark") -> str:
    """The 16 px drawing as a nested <svg>, for a title bar in another picture."""
    a, b, _ = WAYS[way]
    return (
        f'<svg x="{x:g}" y="{y:g}" width="{size:g}" height="{size:g}" viewBox="0 0 32 32">'
        f"{chosen().small(a, b)}</svg>"
    )


def word(color: str, x: float = WORD_X, base: float = WORD_BASE, scale: float = WORD_SCALE) -> str:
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


def mark_svg(way: str, size: int = 64, animated: bool = False, c: Concept | None = None) -> str:
    c = c or chosen()
    css = motion(c.css) if animated else ""
    return svg(size, size, css + mark_body(way, animated, c), vb="0 0 32 32")


def lockup_body(way: str, animated: bool = False, c: Concept | None = None) -> str:
    return mark_body(way, animated, c) + word(WAYS[way][2])


def lockup_h_svg(way: str, animated: bool = False, c: Concept | None = None) -> str:
    css = motion((c or chosen()).css) if animated else ""
    w = round(LOCKUP_W)
    return svg(w * 3, 96, css + lockup_body(way, animated, c), vb=f"0 0 {w} 32")


def lockup_v_svg(way: str) -> str:
    scale = 0.0185
    w = 60
    body = f'<g transform="translate({(w - 32) / 2:g} 1)">{mark_body(way)}</g>' + word(
        WAYS[way][2], (w - WORD_W * scale) / 2, 48, scale
    )
    return svg(w * 3, 54 * 3, body, vb=f"0 0 {w} 54")


def lockup_group(way: str, x: float, y: float, scale: float) -> str:
    """The lockup as a <g> with the mark's corner at (x, y), for composing into
    another SVG (the social card) without a second copy of the art."""
    return f'<g transform="translate({x:g} {y:g}) scale({scale:g})">{lockup_body(way)}</g>'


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
    a, b, _ = WAYS["dark"]
    c = chosen()
    k = 22 / 28
    art = (c.tiny or c.small)(a, b)
    return svg(
        32,
        32,
        f'<rect width="32" height="32" rx="7" fill="{DARK["bg"]}"/>'
        f'<g transform="translate({16 - 16 * k:.3f} {16 - 16 * k:.3f}) scale({k:.4f})">{art}</g>',
    )


def banner_svg() -> str:
    """The README's animated logo: the lockup on its own dark ground, so it reads on a
    light or a dark page. To its left the closed side is one unbroken field; to its right
    the open side is lines of tokens, still being written."""
    w, h, s = 960, 260, 4.5
    d = DARK
    x, y = (w - LOCKUP_W * s) / 2, (h - 32 * s) / 2
    right = x + LOCKUP_W * s + 34
    rows = ""
    for i in range(4):
        ty = y + (2 + 8 * i) * s
        at, k = 0.0, i
        toks = ""
        # Two copies of one run, so moving by its length is seamless.
        run = 360
        while at < run - 30:
            tw = (26, 58, 38, 84, 30, 48)[k % 6]
            tw = min(tw, run - at - 8)
            for off in (0, run):
                toks += f'<rect x="{at + off:g}" y="{ty:g}" width="{tw:g}" height="{4 * s:g}"/>'
            at += tw + 8
            k += 1
        rows += f'<g class="lane l{i}">{toks}</g>'
    css = "@keyframes lane{from{transform:translateX(-360px)}to{transform:none}}" + "".join(
        f".l{i}{{animation:lane {t}s linear infinite}}" for i, t in enumerate((26, 19, 23, 30))
    )
    body = (
        motion(chosen().css + css)
        + f'<defs><linearGradient id="gl" x1="0" x2="1"><stop stop-color="{d["violet"]}" '
        f'stop-opacity=".34"/><stop offset="1" stop-color="{d["violet"]}" stop-opacity="0"/>'
        '</linearGradient><linearGradient id="gr" x1="0" x2="1"><stop stop-color="#fff" '
        'stop-opacity="0"/><stop offset="1" stop-color="#fff" stop-opacity=".42"/>'
        f'</linearGradient><mask id="m"><rect x="{right:.0f}" width="{w - right:.0f}" height="{h}" '
        'fill="url(#gr)"/></mask>'
        f'<clipPath id="c"><rect width="{w}" height="{h}" rx="20"/></clipPath></defs>'
        f'<g clip-path="url(#c)"><rect width="{w}" height="{h}" fill="{d["bg"]}"/>'
        f'<rect y="{y + 2 * s:g}" width="{x - 34:.0f}" height="{28 * s:g}" fill="url(#gl)"/>'
        f'<g mask="url(#m)"><g transform="translate({right:.0f} 0)" fill="{d["accent"]}">'
        f"{rows}</g></g>"
        f'<g transform="translate({x:.1f} {y:.1f}) scale({s:g})">'
        + lockup_body("dark", animated=True)
        + "</g></g>"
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
        "mark-animated-on-light.svg": mark_svg("light", animated=True),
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
        subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             f"--user-data-dir={tmp}/profile", f"--window-size={w},{h}",
             f"--screenshot={out}", src.as_uri()],
            check=True, capture_output=True, timeout=180,
        )  # fmt: skip


def raster() -> None:
    """logo.gif: the animated SVG itself, once per frame on one page with its clock
    stopped at that frame's time, shot as a contact sheet and cut apart by ffmpeg."""
    if not shutil.which("ffmpeg"):
        sys.exit("brand --raster needs ffmpeg on PATH")
    fps, w, h, cols = 20, 640, 220, 10
    n = LOOP * fps
    rows = math.ceil(n / cols)
    s = 4.4
    vw = round(LOCKUP_W)
    one = svg(vw * s, 32 * s, lockup_body("dark", animated=True), vb=f"0 0 {vw} 32")
    page = (
        f"<style>{chosen().css}body{{margin:0;background:{DARK['bg']};display:grid;"
        f"grid-template-columns:repeat({cols},{w}px);grid-auto-rows:{h}px}}"
        "div{display:grid;place-items:center;overflow:hidden}</style>"
        + f"<div>{one}</div>" * n
        + "<script>document.querySelectorAll('div').forEach((d,i)=>d.getAnimations({subtree:true})"
        f".forEach(a=>{{a.pause();a.currentTime=i*{1000 / fps:g}}}))</script>"
    )
    with tempfile.TemporaryDirectory() as tmp:
        png = pathlib.Path(tmp) / "sheet.png"
        shoot(page, png, w * cols, h * rows)
        for out in OUTS:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(png), "-vf",
                 f"untile={cols}x{rows},setpts=N/({fps}*TB),split[a][b];"
                 "[a]palettegen=max_colors=48[p];[b][p]paletteuse=dither=none",
                 "-r", str(fps), "-loop", "0", str(out / "logo.gif")],
                check=True,
            )  # fmt: skip
    print(f"brand: logo.gif, {n} frames at {fps} fps, {(OUTS[0] / 'logo.gif').stat().st_size} B")
    card = ROOT / "site" / "assets" / "og-card.svg"
    if card.exists():
        shoot(f"<style>body{{margin:0}}svg{{display:block}}</style>{card.read_text()}",
              card.with_name("og.png"), 1200, 630)  # fmt: skip


def sheet() -> None:
    """Every concept at 512, 128, 32 and 16 px, dark, light and one colour, with the word."""
    art = SHEET / "concepts"
    art.mkdir(exist_ok=True)
    rows = ""
    for c in CONCEPTS.values():
        for name, text in (
            (f"{c.name}.svg", mark_svg("dark", 256, c=c)),
            (f"{c.name}-on-light.svg", mark_svg("light", 256, c=c)),
            (f"{c.name}-animated.svg", mark_svg("dark", 256, animated=True, c=c)),
        ):
            check(name, text)
            (art / name).write_text(text)
        rows += f"<section><h2>{c.title}<i>{c.name}</i></h2>"
        for ways, bg in ((("dark", "white"), DARK["bg"]), (("light", "black"), LIGHT["bg"])):
            big = svg(512, 512, mark_body(ways[0], c=c), vb="0 0 32 32")
            rows += f'<div style="background:{bg}">{big}<p>'
            for way in ways:
                a, b, _ = WAYS[way]
                rows += "<span>" + svg(128, 128, mark_body(way, c=c), vb="0 0 32 32")
                for px in (32, 16):
                    rows += svg(px, px, c.small(a, b), vb="0 0 32 32")
                rows += "</span>" + lockup_h_svg(way, c=c)
            rows += "</p></div>"
        rows += "</section>"
    page = (
        "<style>body{margin:0;background:#26292e;font:500 30px Geist,-apple-system,sans-serif;"
        "color:#f2f3ee}section{display:grid;grid-template-columns:1fr 1fr;padding:22px 30px 10px}"
        "h2{grid-column:1/-1;font-size:34px;margin:0 0 14px}i{font:400 24px ui-monospace,monospace;"
        "opacity:.6;margin-left:18px}div{display:flex;gap:44px;padding:34px;align-items:center}"
        "p{margin:0;display:grid;gap:22px}span{display:flex;align-items:end;gap:20px}</style>"
        + rows
    )
    shoot(page, SHEET / "concepts.png", 2060, 690 * len(CONCEPTS))
    print(f"brand: {len(CONCEPTS)} concepts -> docs/brand/concepts.png, docs/brand/concepts/")


def inject(path: pathlib.Path, a: str, b: str, body: str) -> None:
    text = path.read_text()
    assert text.count(a) == text.count(b) == 1, f"{path.name}: expected one {a} and one {b}"
    path.write_text(text[: text.index(a) + len(a)] + body + text[text.index(b) :])


def app_mark() -> None:
    """The mark inside the app. It is inline, because the app's policy allows no image,
    and it moves only while `data-busy` is set: a finished mark means nothing is running."""
    c = chosen()
    body = (
        '<svg class="logo" viewBox="0 0 32 32" aria-hidden="true">'
        f"{c.art('var(--violet-mark)', 'var(--mark-open)')}</svg>"
    )
    for slot in ("locked", "nav"):
        tag = f"gen:mark-{slot} -->"
        inject(APP / "workbench.html", f"<!-- {tag}", f"<!-- /{tag}", body)
    css = re.sub(r"(^|[},])\.om-", r"\1[data-busy] .logo .om-", c.css)
    css = css.replace("@keyframes", "\n@keyframes").strip()
    inject(APP / "workbench.css", "/* gen:mark */", "/* /gen:mark */", f"\n{css}\n")


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate onpar's brand files.")
    ap.add_argument("--concept", choices=CONCEPTS, help="switch the logo to this concept")
    ap.add_argument("--raster", action="store_true", help="also logo.gif and og.png")
    ap.add_argument("--sheet", action="store_true", help="the contact sheet of every concept")
    ap.add_argument("--contrast", action="store_true", help="print the contrast table")
    args = ap.parse_args()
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
    failed = [r for r in contrast_table() if r[3] < 4.5]
    assert not failed, f"below WCAG AA: {failed}"
    for theme, pal in (("dark", DARK), ("light", LIGHT)):
        for part in ("violet", "mark-open"):
            assert contrast(pal[part], pal["bg"]) >= 3, f"{theme}: {part} is too faint for a logo"
    print(f"brand: {chosen().name}, {len(out)} files -> "
          + ", ".join(str(d.relative_to(ROOT)) for d in OUTS))  # fmt: skip
    if args.contrast:
        for theme, ink, ground, ratio in contrast_table():
            print(f"  {theme:<6} {ink:<12} on {ground:<12} {ratio:5.2f}:1")
    if args.concept:  # everything else that carries the mark
        import diagrams
        import shots

        shots.main()
        diagrams.og_card()
    if args.raster:
        raster()
    if args.sheet:
        sheet()


if __name__ == "__main__":
    main()
