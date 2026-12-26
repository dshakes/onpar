"""The mark. tools/brand.py draws it everywhere. Why it looks like this: docs/brand/README.md.

`strata` is a brain cut into level sheets of silicon. It is worked out in three dimensions and
drawn as flat faces, darker or lighter by the way they face the light, so the picture needs no
filter and no script. There are four drawings, each cut from the one before: the hero, a middle
size for the app's rail, a flat cut for 32 px and a flatter one for 16.

    art(a, b, k)    the mark. `a` colours the closed model, `b` the open one, `k` hardware.
    small(a, b, k)  the same idea redrawn for 32 px and below.
    css             keyframes on the art's classes. Only `transform`, `opacity` and strokes,
                    so it runs in an <img>, costs no layout, and reduced motion is one rule.

No SMIL and no style attribute: the same markup goes into a file, a page and the app, whose
content policy refuses inline style.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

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


# --- motion -------------------------------------------------------------------------------------
# Every loop begins and ends on the finished mark, so a still renderer shows the logo.


def keys(name: str, *stops: tuple[str, str]) -> str:
    return f"@keyframes {name}{{" + "".join(f"{at}{{{rule}}}" for at, rule in stops) + "}"


TAU = 2 * math.pi


V3 = tuple[float, float, float]


# --- the kit: a very small renderer -------------------------------------------------


def rgb(c: str) -> tuple[int, ...]:
    return tuple(int(c[i : i + 2], 16) for i in (1, 3, 5))


def mix(a: str, b: str, t: float) -> str:
    """`t` of the way from a to b. Works on hex, and on a CSS variable by asking the browser."""
    t = min(1.0, max(0.0, t))
    if a[0] != "#" or b[0] != "#":
        return a if t < 0.005 else f"color-mix(in srgb,{b} {t * 100:.0f}%,{a})"
    return "#" + "".join(
        f"{round(x + (y - x) * t):02x}" for x, y in zip(rgb(a), rgb(b), strict=False)
    )


def tone(c: str, v: float, deep: str = "#050b0b") -> str:
    """A material's colour under light `v`: 0 in shadow, .55 its own colour, 1 a highlight."""
    if v < 0.55:
        return mix(deep, c, 0.10 + 0.90 * max(0, v) / 0.55)
    return mix(c, "#ffffff", min(1, (v - 0.55) / 0.45) * 0.88)


def norm(a: V3) -> V3:
    d = math.sqrt(sum(x * x for x in a)) or 1
    return (a[0] / d, a[1] / d, a[2] / d)


def dot(a: V3, b: V3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


class Cam:
    """Orthographic. x right, y away, z up; turn about z, then look down by `pitch`."""

    def __init__(self, yaw: float, pitch: float, s: float, cx: float = 256, cy: float = 256):
        y, p = math.radians(yaw), math.radians(pitch)
        self.cy_, self.sy_, self.cp, self.sp = math.cos(y), math.sin(y), math.cos(p), math.sin(p)
        self.s, self.cx, self.cy = s, cx, cy
        #: Towards the viewer, in the world.
        self.eye = (self.sy_ * self.cp, -self.cy_ * self.cp, self.sp)

    def __call__(self, p: V3) -> tuple[float, float]:
        x = p[0] * self.cy_ + p[1] * self.sy_
        y = -p[0] * self.sy_ + p[1] * self.cy_
        return self.cx + self.s * x, self.cy - self.s * (y * self.sp + p[2] * self.cp)

    def near(self, p: V3) -> float:
        return dot(p, self.eye)


KEY, RIM = norm((-0.55, -0.55, 0.9)), norm((0.9, 0.1, 0.35))


def lit(n: V3, eye: V3, gloss: float = 26, amb: float = 0.16) -> float:
    half = norm((KEY[0] + eye[0], KEY[1] + eye[1], KEY[2] + eye[2]))
    rim = norm((RIM[0] + eye[0], RIM[1] + eye[1], RIM[2] + eye[2]))
    return (
        amb
        + 0.40 * max(0, dot(n, KEY))
        + 0.14 * max(0, dot(n, RIM))
        + 0.42 * max(0, dot(n, half)) ** gloss
        + 0.22 * max(0, dot(n, rim)) ** (gloss * 0.7)
    )


def poly(p: list, fill: str, cls: str = "", more: str = "", close: bool = True) -> str:
    c = f' class="{cls}"' if cls else ""
    d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in p) + ("Z" if close else "")
    return f'<path{c} d="{d}" fill="{fill}"{more}/>'


def face(p: list, fill: str, cls: str = "") -> str:
    """A facet, with a hair of its own colour round it so no seam shows between two."""
    return poly(p, fill, cls, f' stroke="{fill}" stroke-width=".7" stroke-linejoin="round"')


def wire(p: list, ink: str, w: float, cls: str = "", more: str = "") -> str:
    return poly(
        p,
        "none",
        cls,
        f' stroke="{ink}" stroke-width="{w:g}" stroke-linecap="round" '
        f'stroke-linejoin="round"{more}',
        close=False,
    )


def stops(*s: tuple) -> str:
    return "".join(
        f'<stop offset="{o:g}" stop-color="{c}"' + (f' stop-opacity="{a[0]:g}"' if a else "") + "/>"
        for o, c, *a in s
    )


def dark(k: str) -> bool:
    """Whether this colourway is for a dark ground: its hardware ink is then light."""
    return k[0] != "#" or sum(rgb(k)) > 380


def g(body: str, cls: str = "", more: str = "") -> str:
    return f"<g{f' class={chr(34)}{cls}{chr(34)}' if cls else ''}{more}>{body}</g>"


# --- 1. strata: a mind made of memory ------------------------------------------------

ST = Cam(0, 28, 234, 256, 348)


def level(side: int, z: float, n: int, amp: float) -> list[V3]:
    """One half of a brain cut level at height z, 0 to 1. Its lobes wander as z changes, so
    a stack of cuts shows folds. Both halves are the same curve, mirrored: they are equal."""
    fat = math.sqrt(max(0.02, 1 - (max(0, z - 0.14) / 0.94) ** 2)) * (0.93 + 0.5 * min(z, 0.14))
    out = []
    for i in range(n):
        t = TAU * i / n
        lobes = 4.5 * t + 1.5 * math.sin(2.6 * z + 0.4) + 0.5 * math.sin(3 * t)
        r = 1 - amp * (1 - abs(math.sin(lobes)) ** 0.62)
        x = max(0.03, 0.20 + 0.80 * r * math.cos(t) * fat)
        out.append((side * x, 1.08 * r * math.sin(t) * fat, z))
    return out if side > 0 else out[::-1]


def wall(ring: list[V3], eye: V3) -> list[tuple[V3, V3, V3]]:
    """The edges of a cut that face the viewer, each with its normal."""
    out = []
    for i, p in enumerate(ring):
        q = ring[(i + 1) % len(ring)]
        nrm = norm((q[1] - p[1], p[0] - q[0], 0))
        if dot(nrm, eye) > 1e-6:
            out.append((p, q, nrm))
    return out


def up(p: V3, h: float) -> V3:
    return (p[0], p[1], p[2] + h)


def etched(side: int, z: float, ring: list[V3]) -> list[list[V3]]:
    """Traces on the crown: out from the seam, with one bend, stopping short of the rim."""
    reach = max(abs(p[0]) for p in ring)
    depth = max(p[1] for p in ring)
    out = []
    for i in range(7):
        y = depth * (-0.72 + 0.24 * i)
        far = reach * math.sqrt(max(0.05, 1 - (y / depth) ** 2)) * (0.80 if i % 2 else 0.62)
        bend, dy = 0.10 + 0.07 * ((i * 3) % 4), 0.10 * depth * (1 if i > 3 else -1 if i < 3 else 0)
        out.append(
            [
                (side * x, yy, z)
                for x, yy in (
                    (0.05, y),
                    (bend, y),
                    (bend + abs(dy), y + dy),
                    (max(far, bend + abs(dy) + 0.05), y + dy),
                )
            ]
        )
    return out


def strata_art(a: str, b: str, k: str, L: int, n: int, amp: float, thick: float, hero: bool) -> str:
    cam = ST
    # In the app one drawing serves both themes, so the shadow is a token there.
    deep = "var(--mark-shade)" if k[0] != "#" else "#040b0b" if dark(k) else "#0b1715"
    shade = 1.0 if dark(k) else 0.72  # on a light page the floors need less shadow to read
    out = defs = ""
    grain = 40 if hero else 12
    for i in range(L):
        z, lay = i / L, {}
        for side, c in ((-1, a), (1, b)):
            ring, h = level(side, z, n, amp), thick / L
            top = [cam(up(p, h)) for p in ring]
            edge = sorted(wall(ring, cam.eye), key=lambda e: e[0][0] + e[1][0])
            runs: list[tuple[str, list[V3]]] = []
            for p, q, nrm in edge:
                # Light also comes out of the seam in the middle, where the halves face.
                # Lit as its twin is, so neither half is favoured.
                same = (-abs(nrm[0]), nrm[1], nrm[2])
                v = 0.05 + 0.95 * lit(same, cam.eye, 5, 0.13) + 0.30 * math.exp(-abs(p[0]) * 3)
                ink = tone(c, round(v * grain) / grain, deep)
                p, q = sorted((p, q))
                if not runs or runs[-1][0] != ink:
                    runs.append((ink, [p]))
                runs[-1][1].append(q)
            body = "".join(
                face([cam(p) for p in run] + [cam(up(p, h)) for p in run[::-1]], ink)
                for ink, run in runs
            )
            if hero:
                gid = f"st{'l' if side < 0 else 'r'}{c[1:4]}"
                if not i:
                    defs += (
                        f'<radialGradient id="{gid}" cx="{0.5 - 0.5 * side:g}" cy=".55" r="1">'
                        + stops(
                            (0, mix(c, "#ffffff", 0.5)),
                            (0.12, mix(c, deep, 0.12)),
                            (0.46, mix(c, deep, 0.60 * shade)),
                            (0.9, mix(c, deep, 0.84 * shade)),
                        )
                        + "</radialGradient>"
                    )
                body += poly(top, f"url(#{gid})")
                rim = f' stroke="{mix(c, "#ffffff", 0.66)}" stroke-width="1.5"'
                body += poly(top, "none", "", rim)
                if i == L - 1:
                    for j, tr in enumerate(etched(side, z + h, ring)):
                        line, ink = [cam(p) for p in tr], mix(c, "#ffffff", 0.45)
                        x, y = line[-1]
                        body += wire(line, ink, 1.6, "", ' stroke-opacity=".55"')
                        body += wire(
                            line,
                            "#ffffff",
                            2.4,
                            f"st-t st-t{j}",
                            ' stroke-dasharray="26 300" stroke-dashoffset="27"',
                        )
                        body += (
                            f'<ellipse cx="{x:.1f}" cy="{y:.1f}" rx="4.6" ry="2.6" fill="{ink}"/>'
                        )
            else:
                rim = f' stroke="{mix(c, "#ffffff", 0.35)}" stroke-width="3"'
                body += poly(top, mix(c, deep, 0.62 * shade), "", rim)
                for far, v in ((0.52, 0.46), (0.36, 0.30), (0.2, 0.12)) if i == L - 1 else ():
                    half = [
                        (
                            side * max(0.03, far * math.sin(math.pi * j / 12)),
                            far * 0.95 * math.cos(math.pi * j / 12),
                            z + h,
                        )
                        for j in range(13)
                    ]
                    body += poly([cam(p) for p in half], mix(c, deep, v * shade))
            glint = [cam(up(e[0], h)) for e in edge] + [cam(e[0]) for e in edge][::-1]
            body += poly(glint, mix(c, "#ffffff", 0.75), f"st-g st-g{i}", ' opacity="0"')
            lay[side] = body
        out += g(lay[-1], f"st-a st-a{i}") + g(lay[1], f"st-b st-b{i}")
    # The seam between the halves. It lights when they are level.
    foot, crown = min(p[1] for p in level(1, 0.0, n, amp)), level(1, 1 - 1 / L, n, amp)
    lip = 1 - 1 / L + thick / L
    seam = [
        cam((0, foot, 0)),
        cam((0, min(p[1] for p in crown), lip)),
        cam((0, max(p[1] for p in crown), lip)),
    ]
    out += wire(seam, mix(b, "#ffffff", 0.8), 5, "st-c", ' opacity="0"')
    return (f"<defs>{defs}</defs>" if defs else "") + out


def strata(a: str, b: str, k: str) -> str:
    if a == b:
        return strata_flat(a, b, (0.02, 0.2, 0.38, 0.56, 0.74, 0.9), 0.12, 9, 7)
    return strata_art(a, b, k, 9, 76, 0.135, 0.68, True)


def strata_flat(
    a: str, b: str, cuts: tuple[float, ...], amp: float, gap: float, seam: float
) -> str:
    """The same silhouette in flat colour. Each level is what shows of it past the one
    above, less a gap, so the outline stays the whole dome."""
    n, M, out = 96, 44, ""
    rings = [[ST(p) for p in level(1, z, n, amp)] for z in cuts]
    # Every level's outline as the highest and lowest it reaches at a given x.
    lo, hi = [], []
    for r in rings:
        r = [(x - 256, y) for x, y in r]

        def span(x: float, r: list = r) -> list[float]:
            ys = []
            for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1], strict=False):
                if (x0 <= x) != (x1 <= x):
                    ys.append(y0 + (y1 - y0) * (x - x0) / (x1 - x0))
            return ys

        lo.append(span)
        hi.append(max(x for x, _ in r))
    for i, span in enumerate(lo):
        nxt = lo[i + 1] if i + 1 < len(lo) else None
        under, over = [], []
        for j in range(M + 1):
            x = seam + (hi[i] - 0.4 - seam) * (1 - (1 - j / M) ** 1.6)
            ys = span(x)
            top = min(min(s(x) or [999]) for s in lo[i:])
            if nxt and x < hi[i + 1] + gap:
                past = max(0.0, x - hi[i + 1]) / gap
                top = max(nxt(min(x, hi[i + 1] - 0.5))) + gap * math.sqrt(1 - past * past)
            if ys and max(ys) > top:
                under.append((x, max(ys)))
                over.append((x, top))
        shape = under + over[::-1]
        out += poly([(256 - x, y) for x, y in shape], a) + poly([(256 + x, y) for x, y in shape], b)
    return out


def strata_mid(a: str, b: str, k: str) -> str:
    """For 30 to 64 px, and for the app: fewer cuts, no gradient and so no id."""
    if a == b:
        return strata_small(a, b, k)
    return strata_art(a, b, k, 6, 32, 0.115, 0.66, False)


def strata_small(a: str, b: str, k: str) -> str:
    return strata_flat(a, b, (0.06, 0.32, 0.58, 0.84), 0.09, 13, 9)


def strata_tiny(a: str, b: str, k: str) -> str:
    return strata_flat(a, b, (0.04, 0.42, 0.8), 0.10, 22, 13)


# --- motion ----------------------------------------------------------------------------
# Every loop begins and ends on the finished mark, so a still renderer shows the logo.

REST, ON, OFF = "transform:none", "opacity:1", "opacity:0"


def anim(
    sel: str, name: str, secs: str, ease: str, delay: float = 0, count: str = " infinite"
) -> str:
    d = f" {delay:.2f}s" if delay else ""
    return f".{sel}{{animation:{name} {secs} {ease}{d}{count}}}"


def lift(name: str, by: float, *when: float) -> str:
    """Keyframes for level i: rise, hold, settle with a hair of give."""
    a, b, c, d = when
    return "".join(
        keys(
            f"{name}{i}",
            (f"0%,{a:g}%,{d + 6:g}%,100%", REST),
            (f"{b:g}%,{c:g}%", f"transform:translateY({-by * i:g}px)"),
            (f"{d:g}%", f"transform:translateY({by * i * 0.06:.1f}px)"),
        )
        for i in range(1, 9)
    )


#: The stack opens, light climbs it, and it closes. The paid half opens first and yours
#: reaches the same height; then the seam lights.
STRATA_LOOP = (
    lift("st-u", 7.5, 5, 20, 66, 78)
    + "".join(
        anim(f"st-{s}{i}", f"st-u{i}", f"{LOOP}s", "cubic-bezier(.5,0,.2,1)", 0.45 * (s == "b"))
        for s in "ab"
        for i in range(1, 9)
    )
    + keys("st-g", ("0%,20%,30%,42%,52%,100%", OFF), ("24%,46%", "opacity:.95"))
    + "".join(anim(f"st-g{i}", "st-g", f"{LOOP}s", "ease-in-out", 0.13 * i) for i in range(9))
    + keys("st-c", ("0%,82%,97%,100%", OFF), ("88%", ON))
    + anim("st-c", "st-c", f"{LOOP}s", "ease-in-out")
    + keys("st-t", ("0%,34%", "stroke-dashoffset:27px"), ("62%,100%", "stroke-dashoffset:-190px"))
    + "".join(anim(f"st-t{i}", "st-t", f"{LOOP}s", "ease-in-out", 0.09 * i) for i in range(7))
)


#: At work: light climbs level by level and each level rises a little as it passes.
STRATA_WORK = (
    keys("st-wg", ("0%,46%,100%", OFF), ("18%", "opacity:.9"))
    + "".join(anim(f"st-g{i}", "st-wg", "1.8s", "ease-in-out", 0.16 * i) for i in range(6))
    + keys("st-wu", ("0%,56%,100%", REST), ("24%", "transform:translateY(-16px)"))
    + "".join(
        anim(f"st-{s}{i}", "st-wu", "1.8s", "ease-in-out", 0.16 * i)
        for s in "ab"
        for i in range(1, 6)
    )
)


#: Finished: the stack opens once, settles level, and the seam lights. Then still.
STRATA_DONE = (
    lift("st-d", 9, 0, 26, 32, 58).replace("0%,0%,", "0%,")
    + "".join(
        anim(f"st-{s}{i}", f"st-d{i}", "1.1s", "cubic-bezier(.4,0,.2,1)", count="")
        for s in "ab"
        for i in range(1, 6)
    )
    + keys("st-dc", ("0%,50%,100%", OFF), ("68%", ON))
    + anim("st-c", "st-dc", "1.1s", "ease-out", count="")
)


def grid(draw: Callable[[str, str, str], str]) -> Callable[[str, str, str], str]:
    """These are drawn on 512 units; everything that places a mark counts in 32."""
    return lambda a, b, k: f'<g transform="scale(.0625)">{draw(a, b, k)}</g>'


def mono(draw: Callable[[str, str, str], str], flat: Callable[[str, str, str], str]) -> Callable:
    """`draw`, or `flat` when all there is to draw with is one colour."""
    return lambda a, b, k: flat(a, b, k) if a == b else draw(a, b, k)


STRATA = Concept(
    "strata",
    "A mind made of memory",
    "A brain cut into level sheets of silicon, like stacked memory. One half is the "
    "model you pay for, one is yours, and they are the same shape and the same height.",
    grid(mono(strata, strata_small)),
    grid(strata_small),
    STRATA_LOOP,
    grid(strata_tiny),
    STRATA_WORK,
    STRATA_DONE,
    grid(strata_mid),
    True,
)
CONCEPTS = {STRATA.name: STRATA}
