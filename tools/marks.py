"""The mark, twenty-four ways. tools/brand.py draws whichever one is chosen, everywhere.

The eight here are round two, which is abstract. Round three, in tools/marks3.py, draws
the hardware and the mind on it. Round four, in tools/marks4.py, has depth and light, and
one of those is applied.

A concept is two drawings on a 32-unit grid and the CSS that moves the first:

    art(a, b, k)    the mark. `a` colours the closed model, `b` the open one, `k` hardware.
    small(a, b, k)  the same idea redrawn for 32 px and below.
    css             keyframes on the art's classes. Only `transform` and `opacity`, so
                    it runs in an <img>, costs no layout, and reduced motion is one rule.

No concept uses SMIL or a style attribute: the same markup goes into a file, a page and the
app, whose content policy refuses inline style. The app's drawing has no ids either. What
each one is for, and why the rest were not chosen: docs/brand/concepts.md, concepts3.md and
concepts4.md.
"""

from __future__ import annotations

import json
import math
import pathlib
from collections.abc import Callable
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parents[1]
#: Every loop is this long, in seconds, so one frame-grabber serves them all.
LOOP = 6


@dataclass(frozen=True)
class Concept:
    name: str
    title: str
    idea: str
    art: Callable[[str, str, str], str]
    small: Callable[[str, str, str], str]
    css: str
    #: `small` again for a 16 px tile, where there are ten pixels left for the mark.
    tiny: Callable[[str, str, str], str] | None = None
    #: The app's two states: while something works, if not `css`, and once when it ends.
    work: str = ""
    done: str = ""
    #: The mark for 30 to 64 px and for the app: no gradient, so no id. If not `art`.
    plain: Callable[[str, str, str], str] | None = None
    #: Whether the o of the name is cut down the middle, as the mark is.
    cleft: bool = False


def p(d: str, fill: str, cls: str = "") -> str:
    return f'<path{f" class={chr(34)}{cls}{chr(34)}" if cls else ""} d="{d}" fill="{fill}"/>'


def r(x: float, y: float, w: float, h: float, fill: str, rx: float = 0, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return f'<rect{c} x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{fill}"/>'


def o(cx: float, cy: float, rad: float, stroke: str, w: float, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    ink = f'fill="none" stroke="{stroke}" stroke-width="{w:g}"'
    return f'<circle{c} cx="{cx:g}" cy="{cy:g}" r="{rad:g}" {ink}/>'


# --- 1. halves: one disc, half closed, half open -----------------------------------

#: The open half, line by line: where each token starts. Four lines, one per agent;
#: seven tokens, one per step of the loop. A token runs to the next one, less a gap,
#: and the last on a line ends on the circle.
TOKENS = ((16.0,), (16.0, 22.8), (16.0, 20.5, 26.3), (16.0,))
GAP = 1.3


def _half(a: str, b: str, live: bool, R: float = 14, bar: float = 4, whole: int = 0) -> str:
    """A solid half and a written half with one outline.

    The written half sits in a nested <svg>, which clips at the seam without needing an
    id, so a token can come out from behind the closed half."""
    top = 16 - R
    lines = ((16.0,),) * whole if whole else TOKENS
    step = (2 * R - bar) / (len(lines) - 1)
    out, n = "", 0
    for i, starts in enumerate(lines):
        y0 = top + i * step
        y1 = y0 + bar
        x0, x1 = (16 + math.sqrt(max(0.0, R * R - (y - 16) ** 2)) for y in (y0, y1))
        for j, x in enumerate(starts):
            cls = f"om-tk om-k{n}" if live else ""
            n += 1
            if j < len(starts) - 1:
                out += r(x, y0, starts[j + 1] - GAP - x, bar, b, 0, cls)
            else:
                d = f"M{x:g} {y0:g}H{x0:.2f}A{R:g} {R:g} 0 0 1 {x1:.2f} {y1:g}H{x:g}Z"
                out += p(d, b, cls)
    shut = p(f"M16 {top:g}A{R:g} {R:g} 0 0 0 16 {16 + R:g}Z", a)
    if not live:
        return shut + out
    return (
        shut + f'<svg class="om-page" x="16" y="{top:g}" width="16" height="{2 * R:g}" '
        f'viewBox="16 {top:g} 16 {2 * R:g}">{out}</svg>'
    )


def _halves_css() -> str:
    """Tokens leave to the right in reading order, new ones are written from the seam, and
    the outline closes on the seventh. The loop opens and ends on the finished mark, so a
    renderer that ignores CSS, or a still frame, shows the logo."""
    out = ".om-page{overflow:hidden}"
    for i in range(7):
        go, come = 8 + i * 1.6, 27 + i * 5.2
        out += (
            f"@keyframes om-k{i}{{0%,{go:g}%{{transform:none;opacity:1;"
            "animation-timing-function:cubic-bezier(.6,0,.9,.4)}"
            f"{go + 9:g}%{{transform:translateX(17px);opacity:0}}"
            f"{go + 9.1:g}%,{come:g}%{{transform:translateX(-17px);opacity:0;"
            "animation-timing-function:cubic-bezier(.1,.8,.2,1)}"
            f"{come + 0.1:g}%{{opacity:1}}{come + 8:g}%,100%{{transform:none;opacity:1}}}}"
            f".om-k{i}{{animation:om-k{i} var(--om,{LOOP}s) infinite}}"
        )
    return out


# --- 2. parity: what is left when equal areas are taken from each other -------------


def _parity(R: float, a: str, b: str, live: bool, core: float = 0.0) -> str:
    """A circle and a square of the same area, overlaid. The overlap is taken out (that is
    XOR, the parity function). Same area means the caps left over weigh exactly what the
    corners do."""
    h = R * math.sqrt(math.pi) / 2
    k = math.sqrt(R * R - h * h)
    caps = corners = ""
    for c, s in ((1, 0), (0, 1), (-1, 0), (0, -1)):

        def at(x: float, y: float, c: int = c, s: int = s) -> str:
            return f"{16 + x * c - y * s:.2f} {16 + x * s + y * c:.2f}"

        caps += f"M{at(h, -k)}A{R:g} {R:g} 0 0 1 {at(h, k)}Z"
        corners += f"M{at(h, k)}L{at(h, h)}L{at(k, h)}A{R:g} {R:g} 0 0 0 {at(h, k)}Z"
    turn = '<g transform="rotate(45 16 16)">'
    return (
        f"{turn}{p(caps, a, 'om-caps' if live else '')}"
        f"{p(corners, b, 'om-corners' if live else '')}</g>"
        + o(16, 16, core, a, 3.2, "")
    )


PARITY_CSS = (
    ".om-corners,.om-caps{transform-origin:16px 16px}"
    "@keyframes om-co{0%,100%{transform:none}12%{transform:rotate(18deg) scale(.72)}"
    "26%{transform:rotate(64deg) scale(1.1)}38%{transform:rotate(84deg) scale(.95)}"
    "48%,96%{transform:rotate(90deg)}}"
    "@keyframes om-ca{0%,100%{transform:none}14%{transform:scale(1.1)}"
    "28%{transform:scale(.86)}46%,96%{transform:none}}"
    f".om-corners{{animation:om-co {LOOP}s cubic-bezier(.45,0,.2,1) infinite}}"
    f".om-caps{{animation:om-ca {LOOP}s cubic-bezier(.45,0,.2,1) infinite}}"
)


# --- 3. cells: memory filling round the thing that uses it --------------------------

RING = [(0, 0), (1, 0), (2, 0), (3, 0), (3, 1), (3, 2)]
RING += [(3, 3), (2, 3), (1, 3), (0, 3), (0, 2), (0, 1)]


def _cells(a: str, b: str, live: bool) -> str:
    out = "".join(
        r(2 + x * 7.5, 2 + y * 7.5, 5.5, 5.5, a, 1.2, f"om-c om-c{i}" if live else "")
        for i, (x, y) in enumerate(RING)
    )
    return out + r(9.5, 9.5, 13, 13, b, 2.2, "om-core" if live else "")


CELLS_CSS = (
    "@keyframes om-c{0%{opacity:.14}6%,88%{opacity:1}100%{opacity:.14}}"
    "@keyframes om-core{0%,46%{transform:scale(.2);opacity:.2}56%{transform:scale(1.06);opacity:1}"
    "60%,92%{transform:none;opacity:1}100%{transform:scale(.2);opacity:.2}}"
    ".om-core{transform-origin:16px 16px;"
    f"animation:om-core {LOOP}s cubic-bezier(.2,.7,.2,1) infinite}}"
    + "".join(
        f".om-c{i}{{animation:om-c {LOOP}s linear {i * 0.2:.1f}s infinite backwards}}"
        for i in range(12)
    )
)


# --- 4. orbits: two paths that lock into one ----------------------------------------


def _orbits(a: str, b: str, live: bool, w: float = 3.2, tilt: int = 34) -> str:
    def ring(turn: int, col: str, cls: str) -> str:
        c = f' class="{cls}"' if live else ""
        return (
            f'<g transform="rotate({turn} 16 16)"><ellipse{c} cx="16" cy="16" rx="14" ry="7.6" '
            f'fill="none" stroke="{col}" stroke-width="{w:g}"/></g>'
        )

    return ring(-tilt, a, "om-oa") + ring(tilt, b, "om-ob")


ORBITS_CSS = (
    ".om-oa,.om-ob{transform-origin:16px 16px}"
    "@keyframes om-oa{0%,100%{transform:none}20%{transform:rotate(60deg)}"
    "46%,92%{transform:rotate(34deg)}}"
    "@keyframes om-ob{0%,100%{transform:none}20%{transform:rotate(-100deg)}"
    "46%,92%{transform:rotate(-34deg)}}"
    f".om-oa{{animation:om-oa {LOOP}s cubic-bezier(.45,0,.2,1) infinite}}"
    f".om-ob{{animation:om-ob {LOOP}s cubic-bezier(.45,0,.2,1) infinite}}"
)


# --- 5. die: a chip whose lanes light in turn ---------------------------------------


def _die(a: str, b: str, live: bool) -> str:
    def iso(x: float, y: float, z: float = 0) -> str:
        return f"{16 + (x - y) * 0.866:.2f} {17 + (x + y) * 0.5 - z:.2f}"

    def tile(h: float, z: float) -> str:
        return f"M{iso(-h, -h, z)}L{iso(h, -h, z)}L{iso(h, h, z)}L{iso(-h, h, z)}Z"

    out = p(tile(8.2, 5), b, "om-top" if live else "")
    n = 0
    for k in (-5.6, 0, 5.6):  # pins on the two near sides
        for flip in (False, True):
            q = [(k - 1.6, 10.4), (k + 1.6, 10.4), (k + 1.6, 15.4), (k - 1.6, 15.4)]
            pts = [iso(y, x) if flip else iso(x, y) for x, y in q]
            out += p("M" + "L".join(pts) + "Z", a, f"om-p om-p{n}" if live else "")
            n += 1
    side = (
        f"M{iso(-8.2, 8.2, 3)}L{iso(8.2, 8.2, 3)}L{iso(8.2, -8.2, 3)}"
        f"L{iso(8.2, -8.2, 0)}L{iso(8.2, 8.2, 0)}L{iso(-8.2, 8.2, 0)}Z"
    )
    return out + p(side, a)


DIE_CSS = (
    "@keyframes om-p{0%,30%,100%{opacity:.2}8%,18%{opacity:1}}"
    "@keyframes om-top{0%,100%{transform:none}50%{transform:translateY(-1.6px)}}"
    ".om-top{animation:om-top 3s ease-in-out infinite}"
    + "".join(
        f".om-p{i}{{animation:om-p 1.5s linear {i * 0.25 - 1.5:.2f}s infinite}}" for i in range(6)
    )
)


# --- 6. seal: the recorded proof, drawn ---------------------------------------------


def _seal(a: str, b: str, live: bool, w: float = 3.0) -> str:
    """Seven spokes, one per task in the recorded run, from the low end of its interval to
    the high end. The one that proved itself takes the open model's colour."""
    tasks = json.loads((ROOT / "site/assets/data/proof.json").read_text())["tasks"]
    out = ""
    for i, t in enumerate(tasks):
        x = math.radians(-90 + 360 * i / len(tasks))
        lo, hi = (2 + 12.4 * v / 100 for v in (t["low"], t["high"]))
        hi = max(hi, lo + 0.1)
        cls = f' class="om-s om-s{i}"' if live else ""
        out += (
            f'<path{cls} d="M{16 + lo * math.cos(x):.2f} {16 + lo * math.sin(x):.2f}'
            f'L{16 + hi * math.cos(x):.2f} {16 + hi * math.sin(x):.2f}" fill="none" '
            f'stroke="{b if t["proven"] else a}" stroke-width="{w:g}" stroke-linecap="round"/>'
        )
    return out


SEAL_CSS = (
    ".om-s{transform-origin:16px 16px}"
    "@keyframes om-s{0%{transform:scale(.1);opacity:0}14%{transform:scale(1.12);opacity:1}"
    "24%,90%{transform:none;opacity:1}100%{transform:scale(.1);opacity:0}}"
    + "".join(
        f".om-s{i}{{animation:om-s {LOOP}s cubic-bezier(.2,.7,.2,1) {i * 0.16:.2f}s infinite "
        "backwards}"
        for i in range(7)
    )
)


# --- 7. ligature: an o that becomes a p ----------------------------------------------


def _ligature(a: str, b: str, live: bool) -> str:
    # The stem is cut by a circle 1.6 units outside the ring, so the two never touch.
    ring = o(18.5, 12.5, 7.5, a, 6, "om-o" if live else "")
    bite = 12.1
    x0, x1 = 3.0, 9.4
    y0, y1 = (math.sqrt(bite * bite - (18.5 - x) ** 2) if 18.5 - x < bite else 0 for x in (x0, x1))
    d = (
        f"M{x0:g} 1H{x1:g}V{12.5 - y1:.2f}A{bite:g} {bite:g} 0 0 0 {x1:g} {12.5 + y1:.2f}"
        f"V31H{x0:g}Z"
    )
    return ring + p(d, b, "om-stem" if live else "")


LIGATURE_CSS = (
    "@keyframes om-stem{0%,8%{transform:translateY(-34px)}30%{transform:translateY(1.500px)}"
    "36%,90%{transform:none}100%{transform:translateY(34px)}}"
    "@keyframes om-o{0%,8%{transform:translateX(-2.500px)}30%,90%{transform:none}"
    "100%{transform:translateX(-2.500px)}}"
    f".om-stem{{animation:om-stem {LOOP}s cubic-bezier(.3,0,.2,1) infinite}}"
    f".om-o{{animation:om-o {LOOP}s cubic-bezier(.3,0,.2,1) infinite}}"
)


# --- 8. pennant: the marker you play to ----------------------------------------------


def _pennant(a: str, b: str, live: bool) -> str:
    out = r(4, 2, 4, 28, a, 1)
    for i, (x, w) in enumerate(((10, 18), (10, 13), (10, 8))):
        y = 2 + i * 6
        d = f"M{x} {y}H{x + w}L{x + w - 2.6:g} {y + 4}H{x}Z"
        out += p(d, b, f"om-f om-f{i}" if live else "")
    return out


PENNANT_CSS = (
    ".om-f{transform-origin:10px 0}"
    "@keyframes om-f{0%,100%{transform:none}25%{transform:scaleX(.72) skewY(5deg)}"
    "60%{transform:scaleX(1.08) skewY(-4deg)}}"
    + "".join(
        f".om-f{i}{{animation:om-f 2s ease-in-out {-i * 0.35:.2f}s infinite}}" for i in range(3)
    )
)


CONCEPTS = {
    c.name: c
    for c in (
        Concept(
            "halves",
            "Closed half, open half",
            "One disc. The left half is solid: the closed model, with nothing to see inside. "
            "The right half is written token by token: the open one. They are made "
            "differently and have the same outline, which is what on par means.",
            lambda a, b, k: _half(a, b, True),
            lambda a, b, k: _half(a, b, False, whole=4),
            _halves_css(),
            lambda a, b, k: _half(a, b, False, whole=3),
        ),
        Concept(
            "parity",
            "Equal areas",
            "A circle and a square with exactly the same area, with the overlap taken away. "
            "The caps and the corners that remain weigh the same.",
            lambda a, b, k: _parity(12.4, a, b, True, 6),
            lambda a, b, k: _parity(12.4, a, b, False, 5.4),
            PARITY_CSS,
        ),
        Concept(
            "cells",
            "Memory, filling",
            "Twelve memory cells fill round a die, and the die lights when the model fits.",
            lambda a, b, k: _cells(a, b, True),
            lambda a, b, k: _cells(a, b, False),
            CELLS_CSS,
        ),
        Concept(
            "orbits",
            "Two orbits",
            "Two paths, one per model, precess until they are the same path.",
            lambda a, b, k: _orbits(a, b, True),
            lambda a, b, k: _orbits(a, b, False, 4),
            ORBITS_CSS,
        ),
        Concept(
            "die",
            "Lit die",
            "A chip on its package. Its lanes light in turn as it works.",
            lambda a, b, k: _die(a, b, True),
            lambda a, b, k: _die(a, b, False),
            DIE_CSS,
        ),
        Concept(
            "seal",
            "The receipt, drawn",
            "Seven spokes, one per task in the recorded proof, each as long as its interval. "
            "The one that passed is green. Another receipt draws another seal.",
            lambda a, b, k: _seal(a, b, True),
            lambda a, b, k: _seal(a, b, False, 3.6),
            SEAL_CSS,
        ),
        Concept(
            "ligature",
            "o becomes p",
            "The first letter of each word in one form: an o, and the stem that makes it a p.",
            lambda a, b, k: _ligature(a, b, True),
            lambda a, b, k: _ligature(a, b, False),
            LIGATURE_CSS,
        ),
        Concept(
            "pennant",
            "Par marker",
            "A marker on a pole. Three tasks, three lengths, moving in the same wind.",
            lambda a, b, k: _pennant(a, b, True),
            lambda a, b, k: _pennant(a, b, False),
            PENNANT_CSS,
        ),
    )
}
