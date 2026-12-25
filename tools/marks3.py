"""Round three: eight marks that show the machine and the mind in one picture.

Drawn on a 64-unit grid. A drawing has three inks: `a` the paid model, `b` the open one,
`k` the hardware. Everything between shapes is a real hole, so each mark works in one
colour and on any ground, with no mask and no id.

One tool does most of the work. `cut` turns a curve into a tapered groove, and `lobe`
runs an outline in and out of grooves, the way the folds of a brain or the slits of a fan
are cut. So a brain and a fan here are made the same way, which is the point of the set.

Class names carry a concept's own prefix, because a contact sheet puts all of them in one
page. A rule under `[data-done]` plays once, when work ends; the rest loop.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from marks import Concept

Pt = tuple[float, float]
TAU = 2 * math.pi


# --- the kit ----------------------------------------------------------------------


def bez(*p: float, n: int = 9) -> list[Pt]:
    """Points along one or more cubic curves: x y, then x1 y1 x2 y2 x y for each."""
    pts = [(p[0], p[1])]
    for i in range(2, len(p), 6):
        (x0, y0), (x1, y1, x2, y2, x3, y3) = pts[-1], p[i : i + 6]
        for s in range(1, n + 1):
            t = s / n
            u = 1 - t
            c = (u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t)
            pts.append(
                (
                    c[0] * x0 + c[1] * x1 + c[2] * x2 + c[3] * x3,
                    c[0] * y0 + c[1] * y1 + c[2] * y2 + c[3] * y3,
                )
            )
    return pts


def cut(line: list[Pt], w0: float, w1: float) -> list[Pt]:
    """The outline of a groove along `line`, `w0` wide at its mouth and `w1` at its tip.
    Starts and ends at the mouth, so an outline can walk in and back out."""
    left, right = [], []
    n = len(line) - 1
    for i, (x, y) in enumerate(line):
        (ax, ay), (bx, by) = line[max(0, i - 1)], line[min(n, i + 1)]
        d = math.hypot(bx - ax, by - ay) or 1
        nx, ny = -(by - ay) / d, (bx - ax) / d
        h = (w0 + (w1 - w0) * i / n) / 2
        left.append((x + nx * h, y + ny * h))
        right.append((x - nx * h, y - ny * h))
    return left + right[::-1]


def pts(p: list[Pt]) -> str:
    return "L".join(f"{x:.2f} {y:.2f}" for x, y in p)


def groove(line: list[Pt], w0: float, w1: float) -> str:
    """A groove that starts inside a shape, for an even-odd fill, with round ends."""
    o = cut(line, w0, w1)
    m = len(line)
    r0, r1 = w0 / 2, w1 / 2
    return (
        f"M{pts(o[:m])}A{r1:g} {r1:g} 0 0 0 {o[m][0]:.2f} {o[m][1]:.2f}L{pts(o[m:])}"
        f"A{r0:g} {r0:g} 0 0 0 {o[0][0]:.2f} {o[0][1]:.2f}Z"
    )


def lobe(start: str, steps: list[tuple], end: str) -> str:
    """An outline: `start`, then for each step an arc of radius r to the mouth of a groove
    (or to a point), in along one side, round the tip and out along the other, then `end`.
    Walk it clockwise."""
    d = start
    for r, line, *w in steps:
        if not w:
            d += f"A{r:g} {r:g} 0 0 1 {line[0]:g} {line[1]:g}"
            continue
        o = cut(line, w[0], w[1])
        m = len(line)
        t = w[1] / 2
        d += (
            f"A{r:g} {r:g} 0 0 1 {pts(o[:m])}A{t:g} {t:g} 0 0 0 {o[m][0]:.2f} {o[m][1]:.2f}"
            f"L{pts(o[m:])}"
        )
    return d + end


def path(d: str, fill: str, cls: str = "", more: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return f'<path{c} d="{d}" fill="{fill}" fill-rule="evenodd"{more}/>'


def rect(x: float, y: float, w: float, h: float, r: float, fill: str, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return f'<rect{c} x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{r:g}" fill="{fill}"/>'


def line(d: str, ink: str, w: float, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return (
        f'<path{c} d="{d}" fill="none" stroke="{ink}" stroke-width="{w:g}" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    )


def disc(x: float, y: float, r: float) -> str:
    """A circle as a sub-path, for a hole."""
    return f"M{x - r:g} {y:g}a{r:g} {r:g} 0 1 0 {2 * r:g} 0a{r:g} {r:g} 0 1 0 {-2 * r:g} 0Z"


def rrect(x: float, y: float, w: float, h: float, r: float) -> str:
    return (
        f"M{x + r:g} {y:g}h{w - 2 * r:g}a{r:g} {r:g} 0 0 1 {r:g} {r:g}v{h - 2 * r:g}"
        f"a{r:g} {r:g} 0 0 1 {-r:g} {r:g}h{-(w - 2 * r):g}a{r:g} {r:g} 0 0 1 {-r:g} {-r:g}"
        f"v{-(h - 2 * r):g}a{r:g} {r:g} 0 0 1 {r:g} {-r:g}Z"
    )


def g(body: str, move: str = "", cls: str = "") -> str:
    """Group. A class that turns or moves goes on its own group, inside any transform."""
    inner = f'<g class="{cls}">{body}</g>' if cls else body
    return f'<g transform="{move}">{inner}</g>' if move else inner


def fan(cx: float, cy: float, r: float, n: int, hub: float, w: float, sweep: float) -> str:
    """A fan: a disc cut into blades by curved slits, with a hole for the hub."""
    steps = []
    for i in range(n):
        t = TAU * i / n

        def at(rad: float, turn: float, t: float = t) -> Pt:
            return cx + rad * math.cos(t + turn), cy + rad * math.sin(t + turn)

        p0, p1, p2, p3 = (
            at(r, 0),
            at(r * 0.8, sweep * 0.55),
            at(r * 0.6, sweep * 0.9),
            at(hub + w * 0.9, sweep),
        )
        steps.append((r, bez(*p0, *p1, *p2, *p3, n=7), w, w * 0.55))
    first = cut(steps[0][1], w, w * 0.55)
    start = f"M{first[-1][0]:.2f} {first[-1][1]:.2f}"
    return lobe(start, steps[1:] + steps[:1], "Z") + disc(cx, cy, hub)


# --- brains -------------------------------------------------------------------------


def front(w: float = 1.7, deep: bool = True) -> str:
    """The right half of a brain seen from the front, 0 to 20 across and 0 to 25 down."""
    t = w * 0.55
    out = lobe(
        "M.8 24V4.4",
        [
            (4.1, bez(8.6, 2.2, 7.6, 4.6, 5.2, 5.0, 5.2, 8.6), w, t),
            (5.0, bez(16.4, 5.6, 14.0, 6.4, 11.4, 8.2, 11.8, 11.6), w, t),
            (5.0, bez(19.4, 13.6, 16.8, 12.8, 14.8, 14.6, 15.0, 17.2), w, t),
            (4.6, bez(15.2, 21.6, 12.8, 21.4, 11.2, 20.0, 11.2, 17.6), w, t),
            (8.4, (8.2, 25.0)),
        ],
        "H1.8A1 1 0 0 1 .8 24Z",
    )
    return out + (groove(bez(8.2, 12.4, 5.6, 13.0, 4.4, 16.0, 6.0, 19.8), t, w) if deep else "")


def lump(r: float = 6) -> str:
    """The same half for sixteen pixels: three lobes and nothing inside."""
    return f"M1 25V6A{r} {r} 0 0 1 10.6 2.4A{r} {r} 0 0 1 18 9A{r + 1} {r + 1} 0 0 1 16 25Z"


def top(w: float = 1.7, deep: bool = True) -> str:
    """The right half of a brain seen from above: 0 to 15 across, -19 to 19 down."""
    t = w * 0.55
    out = lobe(
        "M.8 17.6V-17.2A1.2 1.2 0 0 1 2.2 -18.4",
        [
            (9.9, bez(10.6, -13.8, 8.4, -13.4, 6.4, -12.0, 6.0, -9.6), w, t),
            (5.6, bez(14.4, -5.4, 12.0, -6.0, 9.6, -4.4, 9.8, -1.8), w, t),
            (5.4, bez(15.2, 4.2, 12.6, 3.2, 9.4, 4.0, 8.2, 6.8), w, t),
            (5.6, bez(11.6, 13.2, 9.6, 13.4, 7.2, 12.6, 6.4, 10.4), w, t),
            (10.5, (2.4, 18.6)),
        ],
        "A1.4 1.4 0 0 1 .8 17.2Z",
    )
    return out + (groove(bez(6.4, -5.0, 4.0, -3.4, 3.4, 0.6, 5.0, 3.2), t, w) if deep else "")


def halves(d: str, left: str, right: str, move: str, scale: float, cls: str) -> str:
    """Two mirrored halves about a point."""
    lc, rc = (f"{cls}l", f"{cls}r") if cls else ("", "")
    return g(path(d, left), f"translate({move}) scale({-scale:g} {scale:g})", lc) + g(
        path(d, right), f"translate({move}) scale({scale:g})", rc
    )


# --- 1. pal: a graphics card with a mind ------------------------------------------------

EYES = (22.6, 46.2)


def pal(a: str, b: str, k: str) -> str:
    """The brain is the open model. The two fans are its eyes: one on the paid model, one
    on the open one, the same size and level. The fingers of the edge connector are where
    tokens leave."""
    out = halves(front(), b, b, "34.4 1.6", 1.1, "pl-b pl-b")
    out += path(rrect(7.8, 30.8, 53.2, 24.4, 8.6) + "".join(disc(x, 43, 10) for x in EYES), k)
    for x, ink, turn in zip(EYES, (a, b), (-1, 1), strict=True):
        blades = g(path(fan(0, 0, 8.2, 7, 3.9, 1.5, 0.82), ink), "", "pl-fan")
        eye = g(blades, f"scale({turn} 1)") + path(disc(0, 0, 2.4), k)
        out += g(g(eye, "", "pl-look"), f"translate({x} 43)", "pl-lid")
        # The eyelid is the card itself, closed over the hole but for a curved slit: a
        # smile. Open, it is not there.
        smile = groove(bez(x - 5.6, 45.2, x - 3.4, 40.2, x + 3.4, 40.2, x + 5.6, 45.2), 2.8, 2.8)
        out += path(disc(x, 43, 10.3) + smile, k, "pl-cap", ' opacity="0"')
    out += path("M1.4 25.8H5.8V61.6H2.6V29H1.4Z", k)
    for i in range(7):
        out += rect(15 + i * 4.8 + (5.2 if i > 1 else 0), 56.8, 3.2, 4.9, 1, b, f"pl-p pl-p{i}")
    return g(out, "", "pl-all")


def pal_small(a: str, b: str, k: str) -> str:
    out = halves(front(2.6, False), b, b, "32 .4", 1.14, "")
    out += path(rrect(3, 30.6, 58, 26, 8.6) + "".join(disc(x, 43.6, 9) for x in (19, 45)), k)
    out += path(disc(19, 43.6, 5.6), a) + path(disc(45, 43.6, 5.6), b)
    return out + rect(11, 59, 10, 4.6, 1, b) + rect(25.4, 59, 27, 4.6, 1, b)


def pal_tiny(a: str, b: str, k: str) -> str:
    out = halves(lump(), b, b, "32 -1", 1.2, "")
    return out + path(rrect(0, 32, 64, 30, 9) + disc(18, 47, 8) + disc(46, 47, 8), k)


# --- 2. cortex: a die whose circuit is a brain -------------------------------------------


def cortex(a: str, b: str, k: str) -> str:
    out = path(rrect(8, 8, 48, 48, 9.5) + rrect(11, 11, 42, 42, 6.8), k)
    for i in range(5):
        c = 18 + i * 7
        for x, y, w, h in ((c - 1.6, 1.6, 3.2, 4.8), (c - 1.6, 57.6, 3.2, 4.8)):
            out += rect(x, y, w, h, 1.1, k, f"cx-p cx-p{i}")
        for x, y, w, h in ((1.6, c - 1.6, 4.8, 3.2), (57.6, c - 1.6, 4.8, 3.2)):
            out += rect(x, y, w, h, 1.1, k, f"cx-p cx-p{4 - i}")
    return out + halves(top(), a, b, "32 32", 1.03, "cx-")


def cortex_small(a: str, b: str, k: str) -> str:
    out = path(rrect(8, 8, 48, 48, 10) + rrect(12.6, 12.6, 38.8, 38.8, 6), k)
    for c in (20, 32, 44):
        for x, y, w, h in ((c - 2.4, 1, 4.8, 5), (c - 2.4, 58, 4.8, 5)):
            out += rect(x, y, w, h, 1, k)
        for x, y, w, h in ((1, c - 2.4, 5, 4.8), (58, c - 2.4, 5, 4.8)):
            out += rect(x, y, w, h, 1, k)
    return out + halves(top(2.8, False), a, b, "32 32", 0.93, "")


def cortex_tiny(a: str, b: str, k: str) -> str:
    out = halves(top(4.2, False), a, b, "32 32", 1.34, "")
    return out + "".join(rect(x, y, 6, 5, 1, k) for x in (0, 58) for y in (17, 29.5, 42))


# --- 3. dimm: memory sticks that make a brain ---------------------------------------------


def dimm(a: str, b: str, k: str) -> str:
    out, n = "", 0
    for i, y0 in enumerate((17, 8, 3, 6, 6, 3, 8, 17)):
        x = 7.2 + i * 6.2 + (2 if i > 3 else 0)
        rows = round((46 - y0) / 8.4)
        h = (46 - y0 - (rows - 1) * 1.4) / rows
        for j in range(rows):
            out += rect(x, y0 + j * (h + 1.4), 4.8, h, 1.7, b, f"dm-c dm-c{(n * 5) % 9}")
            n += 1
    out += path("M1 36H5V48H59V36H63V52.5A3.5 3.5 0 0 1 59.5 56H4.5A3.5 3.5 0 0 1 1 52.5Z", k)
    return out + "".join(rect(10.6 + i * 8.2, 58, 3.6, 4.4, 1, k) for i in range(6))


# --- 4. jar: a mind in a small server ------------------------------------------------------


def jar(a: str, b: str, k: str) -> str:
    def iso(x: float, y: float, z: float = 0) -> str:
        return f"{32 + (x - y) * 0.866:.2f} {43 + (x + y) * 0.5 - z:.2f}"

    s = 16.4
    # The lid stops where the glass begins, so nothing shows through the brain.
    lid = (
        f"M{iso(-s, s, 7)}L17.4 28.05V35A14.6 8 0 0 0 46.6 35V28.05L{iso(s, -s, 7)}L{iso(s, s, 7)}Z"
    )
    left = f"M{iso(-s, s, 5.2)}L{iso(s, s, 5.2)}L{iso(s, s, -3)}L{iso(-s, s, -3)}Z"
    right = f"M{iso(s, s, 5.2)}L{iso(s, -s, 5.2)}L{iso(s, -s, -3)}L{iso(s, s, -3)}Z"
    out = path(lid, k) + path(left, k, "", ' opacity=".7"') + path(right, k, "", ' opacity=".42"')
    out += line("M18.4 34V15.6A13.6 13.6 0 0 1 45.6 15.6V34", k, 1.8)
    out += halves(front(2.0), b, b, "32 10.5", 0.6, "jr-")
    out += path("M27 27.3H37V33A5 2.6 0 0 1 27 33Z", k)
    return out + "".join(
        rect(9.6 + i * 4.2, 42.4 + i * 2.42, 2.6, 2.6, 1.3, b, f"jr-l jr-l{i}") for i in range(3)
    )


# --- 5. lattice: a net inside a chip, its answers leaving through the pins ------------------

NODES = ((16.6, 22), (16.6, 42), (29, 15.6), (29, 32), (29, 48.4), (41.4, 23.6), (41.4, 40.4))
WIRES = ((0, 2), (0, 3), (1, 3), (1, 4), (2, 5), (3, 5), (3, 6), (4, 6))


def lattice(a: str, b: str, k: str) -> str:
    out = path(rrect(5, 6, 48, 52, 10) + rrect(8.2, 9.2, 41.6, 45.6, 7), k)
    for i, (p, q) in enumerate(WIRES):
        (x0, y0), (x1, y1) = NODES[p], NODES[q]
        out += line(f"M{x0} {y0}L{x1} {y1}", b, 1.8, f"lt-w lt-w{i % 5}")
    for i, (x, y) in enumerate(NODES):
        out += path(disc(x, y, 4.3), b, f"lt-n lt-n{i}")
    for i, y in enumerate((18, 25, 32, 39, 46)):
        out += rect(54.6, y - 1.7, (8, 5, 9, 4, 6)[i], 3.4, 1.2, b, f"lt-t lt-t{i}")
        out += rect(0, y - 1.7, 3.4, 3.4, 1.2, k)
    return out


# --- 6. turbine: an o that is a fan, over a line of copper ------------------------------------


def turbine(a: str, b: str, k: str) -> str:
    ring = path(fan(0, 0, 25, 9, 13.4, 2.4, 0.62), k)
    out = g(ring, "translate(32 26.6)", "tb-fan")
    out += halves(front(2.2), b, b, "32 18.2", 0.62, "tb-")
    return out + line("M3 60.4H19L22.6 57H41.4L45 60.4H61", b, 3, "tb-t")


# --- 7. dock: two halves that plug together ----------------------------------------------------


def dock(a: str, b: str, k: str) -> str:
    pins = "".join(rect(-1.4, y, 7.4, 3.2, 1, k) for y in (-11.6, -1.6, 8.4))
    left = g(path(top(), a), "scale(-1.2 1.2)")
    slots = "".join(f"M.8 {y}H5.4v2.9H.8Z" for y in (-9.6, -1.3, 7.0))
    right = g(path(top(1.7, False) + slots, b), "scale(1.2)")
    cable = "M-9 23V28A5 5 0 0 1 -14 33H-25.6"
    out = g(left + pins + line(cable, k, 3), "translate(27.6 26)", "dk-a")
    return out + g(right + g(line(cable, k, 3), "scale(-1 1)"), "translate(35.6 26)", "dk-b")


# --- 8. slot: a brain that is an expansion card -------------------------------------------------


def slot(a: str, b: str, k: str) -> str:
    """From the side, facing left. The small brain at the back is striped in life; here the
    stripes are heatsink fins. The stem is an edge connector, in its slot."""
    w, t = 1.8, 1.0
    big = lobe(
        "M7.4 27.6",
        [
            (8.5, bez(9.0, 13.2, 11.6, 14.6, 13.6, 17.0, 13.0, 20.4), w, t),
            (9.4, bez(23.6, 4.2, 23.6, 7.8, 20.6, 10.4, 22.4, 14.6), w, t),
            (10.0, bez(40.4, 3.8, 38.6, 7.6, 33.0, 9.8, 33.4, 15.6), w, t),
            (9.6, bez(54.4, 11.2, 50.8, 12.4, 47.2, 11.6, 44.2, 15.4), w, t),
            (9.6, (58.4, 27.4)),
        ],
        "A3 3 0 0 1 55.4 30.4H41C37 30.4 37.6 38.6 31 38.6H20A8.5 8.5 0 0 1 14.2 33.6A6.2 6.2 0 0 "
        "1 7.4 27.6Z",
    )
    big += groove(bez(19.6, 25.2, 24.6, 28.6, 30.6, 27.6, 35.6, 22.4), t, w)
    big += groove(bez(43.4, 22.8, 46.4, 20.2, 49.6, 20.4, 51.6, 22.6), t, w)
    out = path(big, b, "sl-b")
    for i, h in enumerate((8.4, 10.6, 10.6, 8.4)):
        out += rect(41.4 + i * 4.2, 32.6, 2.8, h, 1.4, b, f"sl-f sl-f{i}")
    for i in range(3):
        out += rect(28.4 + i * 4, 41, 2.6, 11, 0.8, b, f"sl-p sl-p{i}")
    return out + path("M4 49.6H25.6V55H41.4V49.6H60V57A3 3 0 0 1 57 60H7A3 3 0 0 1 4 57Z", k)


# --- the other six at 32 px and below -----------------------------------------------------------


def dimm_small(a: str, b: str, k: str) -> str:
    out = ""
    for i, y in enumerate((16, 4, 8, 8, 4, 16)):
        out += rect(8.6 + i * 8 + (0.8 if i > 2 else 0), y, 6, 42 - y, 2.4, b)
    return out + path("M0 34H5V46H59V34H64V52A5 5 0 0 1 59 57H5A5 5 0 0 1 0 52Z", k)


def jar_small(a: str, b: str, k: str) -> str:
    out = halves(lump(), b, b, "32 10", 0.62, "")
    out += line("M16.5 34V17A15.5 15.5 0 0 1 47.5 17V34", k, 3.4)
    return out + path("M2 38L12 33V36A20 9 0 0 0 52 36V33L62 38V48L32 63L2 48Z", k)


def lattice_small(a: str, b: str, k: str) -> str:
    out = path(rrect(4, 6, 48, 52, 10) + rrect(9, 11, 38, 42, 6), k)
    out += line("M18 24L32 32L18 41M32 32L39 21M32 32L39 43", b, 3)
    for x, y in ((18, 23), (18, 41), (38, 21), (38, 43), (30, 32)):
        out += path(disc(x, y, 5), b)
    return out + "".join(rect(55, y, 9, 5, 1.5, b) for y in (17, 29.5, 42))


def turbine_small(a: str, b: str, k: str) -> str:
    out = g(path(fan(0, 0, 26, 6, 13, 4, 0.7), k), "translate(32 27)")
    return out + path(disc(32, 27, 8.6), b) + line("M4 60H60", b, 4)


def dock_small(a: str, b: str, k: str) -> str:
    out = g(path(top(2.8, False), a), "translate(27 32) scale(-1.5 1.5)")
    out += g(path(top(2.8, False), b), "translate(37 32) scale(1.5)")
    return out + "".join(rect(27.5, y, 9, 5, 0, k) for y in (18, 40))


def slot_small(a: str, b: str, k: str) -> str:
    big = (
        "M5 27A9 9 0 0 1 12 14A10 10 0 0 1 28 6A11 11 0 0 1 46 9A10 10 0 0 1 60 25A7 7 0 0 1 53 "
        "33H42C38 33 38 38 32 38V47H24V38H19A9 9 0 0 1 12 34A7 7 0 0 1 5 27Z"
    )
    big += groove(bez(20, 25, 27, 29, 34, 27, 39, 20), 1.8, 3)
    return path(big, b) + path("M3 44H19V52H37V44H61V60H3Z", k)


# --- motion -------------------------------------------------------------------------------------
# Every loop begins and ends on the finished mark, so a still renderer shows the logo.


def keys(name: str, *stops: tuple[str, str]) -> str:
    return f"@keyframes {name}{{" + "".join(f"{at}{{{rule}}}" for at, rule in stops) + "}"


def run(cls: str, name: str, secs: str, ease: str = "ease-in-out", delay: str = "") -> str:
    d = f" {delay}" if delay else ""
    return f".{cls}{{animation:{name} {secs} {ease}{d} infinite}}"


def steps(cls: str, name: str, n: int, secs: str, gap: float) -> str:
    """The same loop on numbered parts, one after another."""
    return "".join(run(f"{cls}{i}", name, secs, "linear", f"{i * gap - 6:.2f}s") for i in range(n))


OM = "var(--om,6s)"
STILL, OPEN, SHUT = "transform:none", "opacity:1", "opacity:0"

#: It wakes: the fans spin up, it looks at one model, then the other, blinks and nods.
PAL_LOOP = (
    keys("pl-spin", ("0%", STILL), ("88%,100%", "transform:rotate(1080deg)"))
    + run("pl-fan", "pl-spin", OM, "cubic-bezier(.4,0,.25,1)")
    + keys(
        "pl-look",
        ("0%,14%", STILL),
        ("18%,32%", "transform:translateX(-1.5px)"),
        ("37%,53%", "transform:translateX(1.5px)"),
        ("58%,100%", STILL),
    )
    + run("pl-look", "pl-look", OM)
    + keys("pl-lid", ("0%,7%,12%,60%,66%,100%", OPEN), ("8%,11%,61%,65%", SHUT))
    + run("pl-lid", "pl-lid", OM)
    + keys("pl-cap", ("0%,7%,12%,60%,66%,100%", SHUT), ("8%,11%,61%,65%", OPEN))
    + run("pl-cap", "pl-cap", OM)
    + keys(
        "pl-nod",
        ("0%,74%,100%", STILL),
        ("79%", "transform:translateY(1.6px)"),
        ("85%", "transform:translateY(-.6px)"),
        ("91%", STILL),
    )
    + run("pl-all", "pl-nod", OM)
    + keys("pl-b", ("0%,50%,100%", STILL), ("25%", "transform:scale(1.035)"))
    + ".pl-bl,.pl-br{transform-origin:.8px 25px}"
    + run("pl-bl", "pl-b", "2s")
    + run("pl-br", "pl-b", "2s", delay="-1s")
    + keys("pl-p", ("0%,45%,100%", "opacity:1"), ("15%,25%", "opacity:.25"))
    + steps("pl-p", "pl-p", 7, "1.5s", 0.13)
)
#: At work: the fans turn steadily, thought passes from side to side, tokens go out.
PAL_WORK = (
    keys("pl-w", ("to", "transform:rotate(360deg)"))
    + run("pl-fan", "pl-w", "1.1s", "linear")
    + keys("pl-wl", ("0%,46%,54%,100%", OPEN), ("48%,52%", SHUT))
    + run("pl-lid", "pl-wl", "3.4s")
    + keys("pl-wc", ("0%,46%,54%,100%", SHUT), ("48%,52%", OPEN))
    + run("pl-cap", "pl-wc", "3.4s")
    + keys("pl-wb", ("0%,60%,100%", "opacity:1;transform:none"), ("30%", "opacity:.62"))
    + run("pl-bl", "pl-wb", "1.2s")
    + run("pl-br", "pl-wb", "1.2s", delay="-.6s")
    + keys("pl-wp", ("0%,70%,100%", "opacity:.25"), ("30%", "opacity:1"))
    + steps("pl-p", "pl-wp", 7, ".9s", 0.11)
)
#: Finished: it shuts its eyes, smiling, and nods once. Then still.
PAL_DONE = (
    keys("pl-dl", ("0%,8%,72%,100%", OPEN), ("14%,64%", SHUT))
    + ".pl-lid{animation:pl-dl 1.1s ease-in-out}"
    + keys("pl-dc", ("0%,8%,72%,100%", SHUT), ("14%,64%", OPEN))
    + ".pl-cap{animation:pl-dc 1.1s ease-in-out}"
    + keys("pl-dn", ("0%,100%", STILL), ("40%", "transform:translateY(2.6px)"))
    + ".pl-all{animation:pl-dn 1.1s cubic-bezier(.3,0,.2,1)}"
)

DIM = keys("DM", ("0%,60%,100%", "opacity:1"), ("20%,30%", "opacity:.2"))


def dim(name: str) -> str:
    return DIM.replace("DM", name)


def bump(name: str, origin: str, *classes: str) -> str:
    out = keys(name, ("0%,50%,100%", STILL), ("25%", "transform:scale(1.05)"))
    for i, c in enumerate(classes):
        out += f".{c}{{transform-origin:{origin}}}" + run(c, name, "2s", delay=f"-{i}s")
    return out


CSS = {
    "cortex": dim("cx-p")
    + steps("cx-p", "cx-p", 5, "1.5s", 0.2)
    + bump("cx-b", "0 0", "cx-l", "cx-r"),
    "dimm": dim("dm-c") + steps("dm-c", "dm-c", 9, "2s", 0.22),
    "jar": dim("jr-l")
    + steps("jr-l", "jr-l", 3, "1.5s", 0.3)
    + keys("jr-b", ("0%,100%", STILL), ("50%", "transform:translateY(-3px)"))
    + run("jr-l", "jr-b", "3s")
    + run("jr-r", "jr-b", "3s"),
    "lattice": dim("lt-n")
    + steps("lt-n", "lt-n", 7, "2s", 0.2)
    + steps("lt-w", "lt-n", 5, "2s", 0.25)
    + keys("lt-t", ("0%,100%", STILL), ("50%", "transform:translateX(1.5px)"))
    + steps("lt-t", "lt-t", 5, "1s", 0.17),
    "turbine": keys("tb-s", ("to", "transform:rotate(720deg)"))
    + run("tb-fan", "tb-s", OM, "cubic-bezier(.45,0,.3,1)")
    + bump("tb-b", "0 12px", "tb-l", "tb-r"),
    "dock": keys("dk-a", ("0%,10%,90%,100%", STILL), ("28%,70%", "transform:translateX(3.4px)"))
    + keys("dk-b", ("0%,10%,90%,100%", STILL), ("28%,70%", "transform:translateX(-3.4px)"))
    + run("dk-a", "dk-a", OM, "cubic-bezier(.5,0,.2,1.2)")
    + run("dk-b", "dk-b", OM, "cubic-bezier(.5,0,.2,1.2)"),
    "slot": dim("sl-p")
    + steps("sl-p", "sl-p", 3, "1.2s", 0.25)
    + dim("sl-f")
    + steps("sl-f", "sl-f", 4, "1.6s", 0.2),
}


def grid(draw: Callable[[str, str, str], str]) -> Callable[[str, str, str], str]:
    """These are drawn on 64 units; everything that places a mark counts in 32."""
    return lambda a, b, k: g(draw(a, b, k), "scale(.5)")


CONCEPTS = {
    name: Concept(name, title, idea, grid(art), grid(small), css, tiny and grid(tiny), work, done)
    for name, title, idea, art, small, tiny, css, work, done in (
        ("pal", "The card with a mind",
         "A graphics card that thinks. Its brain is the open model, living on hardware you own. "
         "Its two fans are eyes, one on the paid model and one on yours, the same size and level.",
         pal, pal_small, pal_tiny, PAL_LOOP, PAL_WORK, PAL_DONE),
        ("cortex", "Brain on a die",
         "A chip whose circuit is a brain: one half the paid model, one half yours, meeting on "
         "the centre line.", cortex, cortex_small, cortex_tiny, CSS["cortex"], "", ""),
        ("dimm", "Memory that thinks",
         "Memory sticks in a socket, cut to the outline of a brain. The cells light as it works.",
         dimm, dimm_small, None, CSS["dimm"], "", ""),
        ("jar", "Mind in a box",
         "A small server with a brain alive under the glass.",
         jar, jar_small, None, CSS["jar"], "", ""),
        ("lattice", "Net on a chip",
         "A network inside a chip. Pulses pass from node to node and leave as tokens.",
         lattice, lattice_small, None, CSS["lattice"], "", ""),
        ("turbine", "The o that spins",
         "The o of onpar as a graphics card's fan with a brain in the hub, over a copper trace.",
         turbine, turbine_small, None, CSS["turbine"], "", ""),
        ("dock", "Two halves, one plug",
         "The paid half and the open half of a brain, made to the same plug, clicking together.",
         dock, dock_small, None, CSS["dock"], "", ""),
        ("slot", "Expansion card",
         "A brain whose stem is an edge connector, pushed into your own machine's slot.",
         slot, slot_small, None, CSS["slot"], "", ""),
    )
}  # fmt: skip
