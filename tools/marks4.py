"""Round four of the logo: eight marks with depth, light and material.

`strata`, the first, is applied. docs/brand/concepts4.md says why, and what is wrong with
the rest. Each mark is worked out in three dimensions and drawn as flat faces, darker or
lighter by the way they face the light, so the picture needs no filter and no script.

A concept has up to four drawings, each cut from the one before: the hero, a middle size for
the app's rail, a flat cut for 32 px and a flatter one for 16.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable

from marks import LOOP, Concept
from marks3 import keys, rrect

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


def cross(a: V3, b: V3) -> V3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def sub(a: V3, b: V3) -> V3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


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


def lin(i: str, x1: float, y1: float, x2: float, y2: float, *s: tuple) -> str:
    return (
        f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="{x1:g}" y1="{y1:g}" '
        f'x2="{x2:g}" y2="{y2:g}">{stops(*s)}</linearGradient>'
    )


def rad(i: str, cx: float, cy: float, r: float, *s: tuple) -> str:
    return (
        f'<radialGradient id="{i}" gradientUnits="userSpaceOnUse" cx="{cx:g}" cy="{cy:g}" '
        f'r="{r:g}">{stops(*s)}</radialGradient>'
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


# --- 2. mobius ------------------------------------------------------------


#: Turn, tilt, and where along the strip violet gives way to green.
MB = (340, 34, 240)


def band(cam: Cam, u: float, v: float, R: float = 1.0) -> V3:
    q = u / 2 + 0.35
    r = R + v * math.cos(q)
    return (r * math.cos(u), r * math.sin(u), v * math.sin(q))


def mobius(a: str, b: str, k: str, yaw: float = MB[0], pitch: float = MB[1]) -> str:
    if a == b:
        return mobius_flat(a, a, a)
    cam = Cam(yaw, pitch, 172, 240, 256)
    deep = "#050d0d" if dark(k) else "#10201e"
    N, M, W = 132, 6, 0.46
    faces = []
    for i in range(N):
        u0, u1 = TAU * i / N, TAU * (i + 1) / N
        for j in range(M):
            v0 = -W + 2 * W * (j + 0.10) / M
            v1 = -W + 2 * W * (j + 0.90) / M
            q = [band(cam, u0, v0), band(cam, u1, v0), band(cam, u1, v1), band(cam, u0, v1)]
            n = norm(cross(sub(q[1], q[0]), sub(q[3], q[0])))
            s = u0
            if dot(n, cam.eye) < 0:
                n, s = (-n[0], -n[1], -n[2]), u0 + TAU
            c = mix(b, a, 0.5 + 0.9 * math.cos(s / 2 + math.radians(MB[2])))
            v = 0.08 + 0.95 * lit(n, cam.eye, 22, 0.14)
            v += 0.16 * (1 - abs(dot(n, cam.eye))) ** 3
            if (i + 3 * j) % 11 == 0:
                v *= 0.45
            mid = tuple(sum(p[x] for p in q) / 4 for x in range(3))
            faces.append(
                (cam.near(mid), face([cam(p) for p in q], tone(c, v, deep), f"mb-f mb-f{i % 12}"))
            )
    faces.sort(key=lambda f: f[0])
    return "".join(f for _, f in faces)


def mobius_flat(a: str, b: str, k: str, M: int = 3, W: float = 0.42, air: float = 0.80) -> str:
    """Tracks only, with whatever is behind the nearer side left out."""
    cam, N, faces = Cam(MB[0], MB[1], 172, 240, 256), 90, []
    for i in range(N):
        u0, u1 = TAU * i / N, TAU * (i + 1) / N
        for j in range(M):
            v0, v1 = (-W + 2 * W * (j + 0.5 + e * air / 2) / M for e in (-1, 1))
            full = [band(cam, u, v) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
            n, s = cross(sub(full[1], full[0]), sub(full[3], full[0])), u0
            if dot(n, cam.eye) < 0:
                s += TAU
            mid = tuple(sum(p[x] for p in full) / 4 for x in range(3))
            faces.append(
                (
                    cam.near(mid),
                    cam(mid),
                    [cam(p) for p in full],
                    a if math.cos(s / 2 + math.radians(MB[2])) > 0 else b,
                )
            )

    def inside(x: float, y: float, q: list) -> bool:
        side = [
            (x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)
            for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1], strict=False)
        ]
        return min(side) > 0 or max(side) < 0

    out = ""
    for z, (x, y), q, c in faces:
        if not any(
            w > z + 0.12 and inside(x + dx, y, p) for w, _, p, _ in faces for dx in (-9, 0, 9)
        ):
            out += face(q, c)
    return out


def mobius_small(a: str, b: str, k: str) -> str:
    return mobius_flat(a, b, k, 2, 0.40, 0.78)


def mobius_tiny(a: str, b: str, k: str) -> str:
    return mobius_flat(a, b, k, 1, 0.36, 1.0)


# --- 3. wafer ------------------------------------------------------------


def wafer(a: str, b: str, k: str) -> str:
    cam = Cam(24, 42, 226, 256, 262)
    d = dark(k)
    deep = "#081413" if d else "#152826"
    rnd = random.Random(4)

    def ring(r, z=0):
        return [cam((r * math.cos(TAU * i / 90), r * math.sin(TAU * i / 90), z)) for i in range(90)]

    out = "<defs>" + lin(
        "wfe",
        30,
        0,
        482,
        0,
        (0, mix(k, deep, 0.6)),
        (0.25, mix(k, "#ffffff", 0.3)),
        (0.5, mix(k, deep, 0.75)),
        (0.8, mix(b, "#ffffff", 0.3)),
        (1, deep),
    )
    out += (
        lin(
            "wfs",
            80,
            120,
            420,
            420,
            (0, mix(a, deep, 0.55)),
            (0.3, mix(a, deep, 0.1)),
            (0.46, mix(a, "#ffffff", 0.6)),
            (0.54, mix(b, "#ffffff", 0.7)),
            (0.68, mix(b, deep, 0.1)),
            (1, mix(b, deep, 0.65)),
        )
        + "</defs>"
    )
    out += poly(ring(1.0, -0.07), "url(#wfe)") + poly(ring(1.0), "url(#wfs)")
    n = 8
    for i in range(-n, n):
        for j in range(-n, n):
            s = 0.9 / n
            q = [
                (i * s + 0.008, j * s + 0.008),
                ((i + 1) * s - 0.008, j * s + 0.008),
                ((i + 1) * s - 0.008, (j + 1) * s - 0.008),
                (i * s + 0.008, (j + 1) * s - 0.008),
            ]
            if max(math.hypot(*p) for p in q) > 0.95:
                continue
            f = math.sin(3.1 * i * s + 2 * j * s) * math.cos(2.7 * j * s - i * s)
            out += poly(
                [cam((x, y, 0)) for x, y in q],
                deep,
                f"wf-d wf-d{(i + j + 2 * n) % 16}",
                f' opacity="{0.38 + 0.3 * f:.2f}"',
            )
    for t in range(11):
        th, pts = rnd.random() * TAU, []
        x, y = 0.9 * math.cos(TAU * t / 11), 0.9 * math.sin(TAU * t / 11)
        for _ in range(26):
            pts.append(cam((x, y, 0.002)))
            ang = math.atan2(-y, -x) + 0.9 * math.sin(3 * x + 4 * y + th)
            x, y = x + 0.035 * math.cos(ang), y + 0.035 * math.sin(ang)
        out += wire(pts, mix(b, "#ffffff", 0.75), 2.2, f"wf-t wf-t{t % 6}", ' stroke-opacity=".85"')
    out += poly(ring(0.11), mix(b, "#ffffff", 0.8))
    return out


# --- 4. vessel ------------------------------------------------------------


def vessel(a: str, b: str, k: str) -> str:
    d = dark(k)
    deep = "#081413" if d else "#20332f"
    o = "<defs>"
    o += lin(
        "vsg",
        100,
        40,
        420,
        480,
        (0, "#ffffff", 0.5),
        (0.3, "#ffffff", 0.08),
        (0.7, "#ffffff", 0.03),
        (1, "#ffffff", 0.3),
    )
    o += lin("vsk", 60, 60, 440, 460, (0, mix(k, deep, 0.55)), (0.5, mix(k, deep, 0.86)), (1, deep))
    for t, c, x in (("a", a, 170), ("b", b, 342)):
        o += lin(
            f"vs{t}",
            0,
            240,
            0,
            420,
            (0, mix(c, "#ffffff", 0.55)),
            (0.18, c),
            (1, mix(c, deep, 0.5)),
        )
        o += f'<clipPath id="vsc{t}"><path d="{rrect(x - 66, 116, 132, 292, 60)}"/></clipPath>'
    o += "</defs>"
    o += f'<path d="{rrect(56, 66, 400, 400, 96)}" fill="{deep}"/>'
    o += f'<path d="{rrect(56, 52, 400, 400, 96)}" fill="url(#vsk)"/>'
    o += (
        f'<path d="{rrect(58, 54, 396, 396, 94)}" fill="none" stroke="url(#vsg)" stroke-width="5"/>'
    )
    for t, c, x in (("a", a, 170), ("b", b, 342)):
        w = (
            "M"
            + "L".join(
                f"{x - 200 + i * 10} {244 + 7 * math.sin(i * TAU / 20):.1f}" for i in range(41)
            )
            + f"V460H{x - 200}Z"
        )
        o += f'<path d="{rrect(x - 66, 116, 132, 292, 60)}" fill="{deep}"/>'
        o += (
            f'<g clip-path="url(#vsc{t})">'
            + g(
                f'<path d="{w}" fill="{c}" opacity=".45" transform="translate(50 -9)"/>'
                f'<path d="{w}" fill="url(#vs{t})"/>',
                f"vs-{t}",
            )
            + "</g>"
        )
        o += f'<path d="{rrect(x - 66, 116, 132, 292, 60)}" fill="none" '
        o += 'stroke="url(#vsg)" stroke-width="4"/>'
        o += f'<path d="{rrect(x - 50, 146, 14, 200, 7)}" fill="#fff" opacity=".28"/>'
    return o


# --- 5. tide ------------------------------------------------------------


def tide(a: str, b: str, k: str) -> str:
    cam = Cam(45, 34, 196, 256, 290)
    deep = "#06100f" if dark(k) else "#122421"
    n, out = 9, ""
    cells = [(i, j) for i in range(n) for j in range(n)]
    cells.sort(key=lambda c: cam.near((c[0], c[1], 0)))
    for i, j in cells:
        x, y = (i - n / 2 + 0.5) / n * 1.72, (j - n / 2 + 0.5) / n * 1.72
        m = (i + j - n + 1) / (n - 1)  # -1 left of the picture, 1 right
        h = 0.16 + 0.62 * m * m * (0.55 + 0.45 * math.cos(2.6 * (x - y)))
        c = mix(a, b, 0.5 + 1.2 * m)
        r = 0.082

        def P(dx, dy, z, x=x, y=y, r=r):
            return cam((x + dx * r, y + dy * r, z))

        o = face([P(-1, -1, 0), P(1, -1, 0), P(1, -1, h), P(-1, -1, h)], tone(c, 0.30, deep))
        o += face([P(1, -1, 0), P(1, 1, 0), P(1, 1, h), P(1, -1, h)], tone(c, 0.16, deep))
        o += face(
            [P(-1, -1, h), P(1, -1, h), P(1, 1, h), P(-1, 1, h)], tone(c, 0.5 + 0.5 * h, deep)
        )
        out += g(o, f"td-c td-c{i + j}")
    return out


# --- 6. gyrus: a heatsink that is a mind ----------------------------------------------

GY = Cam(0, 60, 226, 256, 270)
#: Half the cleft between the two sides, in radians.
CLEFT = 0.13


def fold(t: float) -> float:
    """How far out the ring stands at angle t from the back cleft, 0 to 1: four lobes a
    side, with sharp valleys. The same on both sides, because the two are equal."""
    q = abs(math.sin(t * 3.86 + 0.10 + 0.22 * math.sin(2 * t)))
    return q**0.55


def fin_profile(t: float, n: int) -> list[tuple[float, float]]:
    """(radius, height) along one fin, from the inside foot, over the top, to the outside."""
    f = fold(t)
    r0, r1, h = 0.49 - 0.035 * f, 0.84 + 0.17 * f, 0.27 + 0.13 * f
    out = []
    for s in range(n + 1):
        q = math.pi * s / n
        out.append((r0 + (r1 - r0) * (0.5 - 0.5 * math.cos(q)), h * math.sin(q) ** 0.5))
    return out


def around(t: float, side: int) -> tuple[float, float]:
    """Unit vector on the ring. t runs from the back cleft (0) to the front one (pi)."""
    return side * math.sin(t), math.cos(t)


def fins(a: str, b: str, k: str, per: int, n: int, thick: float, glow: bool) -> list[tuple]:
    """(depth, svg) for each fin, `per` to a side, each with n facets over its top."""
    cam, deep = GY, "#040b0b" if dark(k) else "#0d1a18"
    out = []
    for side, ink in ((-1, a), (1, b)):
        for m in range(per):
            t = CLEFT + (math.pi - 2 * CLEFT) * (m + 0.5) / per
            w = (math.pi - 2 * CLEFT) / per * thick / 2
            prof = fin_profile(t, n)
            A, B = (
                [(r * around(t + d, side)[0], r * around(t + d, side)[1], z) for r, z in prof]
                for d in (-w, w)
            )
            # The broad face of the fin that the viewer can see.
            tx, ty = side * math.cos(t), -math.sin(t)
            seen, nn = (B, (tx, ty, 0.0)) if dot((tx, ty, 0), cam.eye) > 0 else (A, (-tx, -ty, 0.0))
            body = face([cam(p) for p in seen], tone(ink, 0.10 + 0.42 * lit(nn, cam.eye), deep))
            for s in range(n):
                q = [A[s], A[s + 1], B[s + 1], B[s]]
                nrm = norm(cross(sub(q[3], q[0]), sub(q[1], q[0])))
                if nrm[2] < 0:
                    nrm = (-nrm[0], -nrm[1], -nrm[2])
                v = 0.10 + 1.02 * lit(nrm, cam.eye, 9, 0.12)
                if s < n * 0.4:  # the inside of the ring faces the core and is lit by it
                    v += 0.30 * (1 - s / (n * 0.4))
                body += face([cam(p) for p in q], tone(ink, v, deep))
            if glow:
                top = A[1:n] + B[1:n][::-1]
                body += poly(
                    [cam(p) for p in top],
                    mix(ink, "#ffffff", 0.8),
                    f"gy-g gy-m{m * 24 // per}",
                    ' opacity="0"',
                )
            out.append((-around(t, side)[1], g(body, f"gy-f gy-m{m * 24 // per}")))
    return sorted(out, key=lambda f: f[0])


def die(b: str, k: str, cells: int, hero: bool) -> str:
    """The chip in the middle, lit."""
    cam, s, h = GY, 0.235, 0.05
    deep = "#040b0b" if dark(k) else "#0d1a18"

    def P(x, y, z):
        return cam((x * s, y * s, z))

    out = face(
        [P(-1.12, -1.12, 0), P(1.12, -1.12, 0), P(1.12, -1.12, h), P(-1.12, -1.12, h)],
        tone(b, 0.25, deep),
    )
    out += face(
        [P(-1.12, -1.12, h), P(1.12, -1.12, h), P(1.12, 1.12, h), P(-1.12, 1.12, h)],
        tone(b, 0.42, deep),
    )
    for i in range(cells):
        for j in range(cells):
            u, v = -1 + 2 * i / cells, -1 + 2 * j / cells
            e, o = 2 / cells, 0.05
            c = math.hypot(u + e / 2, v + e / 2) / 1.2
            q = [
                P(u + o, v + o, h),
                P(u + e - o, v + o, h),
                P(u + e - o, v + e - o, h),
                P(u + o, v + e - o, h),
            ]
            out += face(q, mix("#ffffff", b, min(1, 0.12 + 0.75 * c)), f"gy-c gy-c{(i + j) % 4}")
    return out


def gyrus(a: str, b: str, k: str) -> str:
    if a == b:
        return gyrus_flat(a, a, a)
    "#040b0b" if dark(k) else "#0d1a18"
    all_ = fins(a, b, k, 34, 9, 0.62, True)
    back = "".join(f for d, f in all_ if d < 0)
    front = "".join(f for d, f in all_ if d >= 0)
    x, y = GY((0, 0, 0))
    core = (
        "<defs>"
        + rad("gyc", x, y, 118, (0, mix(b, "#ffffff", 0.5), 0.95), (0.45, b, 0.55), (1, b, 0))
        + "</defs>"
        + f'<ellipse class="gy-h" cx="{x:g}" cy="{y:g}" rx="118" ry="93" fill="url(#gyc)"/>'
    )
    return back + g(core + die(b, k, 5, True)) + front


def outline(cleft: float) -> list[list]:
    """The silhouette of the rendered mark, worked out from the same fins: for each angle the
    nearest and the farthest the fin reaches on the picture. Two halves."""
    cx, cy = GY((0, 0, 0.12))
    out = []
    for side in (-1, 1):
        inner, outer = [], []
        for i in range(61):
            t = cleft + (math.pi - 2 * cleft) * i / 60
            x, y = around(t, side)
            pts = [GY((r * x, r * y, z)) for r, z in fin_profile(t, 12)]
            dx, dy = GY((x, y, 0))[0] - GY((0, 0, 0))[0], GY((x, y, 0))[1] - GY((0, 0, 0))[1]
            d = math.hypot(dx, dy)
            reach = sorted(((p[0] - cx) * dx / d + (p[1] - cy) * dy / d, p) for p in pts)
            inner.append(GY((0.53 * x, 0.53 * y, 0.12)))
            outer.append(reach[-1][1])
        out.append(outer + inner[::-1])
    return out


def gyrus_flat(a: str, b: str, k: str, cleft: float = 0.13, d: float = 0.27) -> str:
    left, right = outline(cleft)

    def P(x, y):
        return GY((x * d, y * d, 0.12))

    return poly(left, a) + poly(right, b) + poly([P(-1, -1), P(1, -1), P(1, 1), P(-1, 1)], b)


def gyrus_mid(a: str, b: str, k: str) -> str:
    if a == b:
        return gyrus_flat(a, b, k)
    parts = fins(a, b, k, 13, 5, 0.72, True)
    return (
        "".join(f for d, f in parts if d < 0)
        + die(b, k, 3, False)
        + "".join(f for d, f in parts if d >= 0)
    )


def gyrus_tiny(a: str, b: str, k: str) -> str:
    return gyrus_flat(a, b, k, 0.2, 0.24)


# --- 7. thread ------------------------------------------------------------


def thread(
    a: str, b: str, k: str, seed: int = 7, count: int = 34, w: float = 0, flat: bool = False
) -> str:
    cam = Cam(20, 24, 176, 256, 250)
    rnd = random.Random(seed)
    p1, p2 = rnd.random() * 6, rnd.random() * 6
    deep = "#071211" if dark(k) else "#d8e6e2"
    segs = []
    for m in range(count):
        f = m / count
        pts = []
        for i in range(97):
            t = TAU * i / 96
            r = 1 + 0.20 * math.sin(3 * t + p1 + f * 2.2) + 0.12 * math.sin(5 * t + p2 - f * 3)
            tilt = math.pi * f
            x, y, z = (
                r * math.cos(t),
                r * math.sin(t) * math.cos(tilt),
                r * math.sin(t) * math.sin(tilt),
            )
            pts.append((x * 1.1, y, z))
        for i in range(0, 96, 6):
            q = pts[i : i + 7]
            z = cam.near(q[3])
            if flat:
                segs.append((z, wire([cam(p) for p in q], a if q[3][0] < 0 else b, w)))
                continue
            segs.append(
                (
                    z,
                    wire(
                        [cam(p) for p in q],
                        tone(mix(a, b, 0.5 + 0.6 * q[3][0]), 0.28 + 0.42 * (z + 1.1) / 2.2, deep),
                        1.1 + 1.5 * (z + 1.1) / 2.2,
                        f"th-s th-s{(i // 6 + m) % 16}",
                    ),
                )
            )
    segs.sort(key=lambda s: s[0])
    return "".join(s for _, s in segs)


# --- 8. hallmark ------------------------------------------------------------


def hallmark(a: str, b: str, k: str) -> str:
    deep = "#070f0f" if dark(k) else "#1a2a27"
    metal = mix(k, "#90a4a1", 0.35)
    out = f'<circle cx="256" cy="264" r="232" fill="{deep}"/>'
    for _n, (r0, r1, ph) in enumerate(
        ((190, 230, 0.4), (150, 186, 1.3), (112, 146, 2.3), (0, 108, 0.9))
    ):
        for i in range(90):
            t0, t1 = TAU * i / 90, TAU * (i + 1) / 90
            t = (t0 + t1) / 2
            v = 0.16 + 0.75 * abs(math.cos(t - ph)) ** 14 + 0.22 * abs(math.sin(2 * (t - ph))) ** 6
            tint = mix(metal, a if math.cos(t) < 0 else b, 0.55 * abs(math.cos(t)))
            q = [
                (256 + r * math.cos(x), 256 + r * math.sin(x))
                for r, x in ((r0, t0), (r1, t0), (r1, t1), (r0, t1))
            ]
            out += face(q, tone(tint, v, deep))
        out += f'<circle cx="256" cy="256" r="{r1 - 1}" fill="none" '
        out += 'stroke="#fff" stroke-opacity=".35" stroke-width="1.4"/>'
    sweep = ""
    for i in range(24):  # a second highlight, which is the one that moves
        t0, t1, v = 0.05 * i - 0.6, 0.05 * i - 0.55, 0.5 - 0.5 * math.cos(TAU * (i + 0.5) / 24)
        q = [
            (256 + r * math.cos(x), 256 + r * math.sin(x))
            for r, x in ((112, t0), (229, t0), (229, t1), (112, t1))
        ]
        sweep += poly(q, "#ffffff", "", f' opacity="{0.34 * v:.2f}"')
    out += g(sweep, "hm-s")
    for y, c in ((222, a), (270, b)):
        out += f'<path d="{rrect(188, y - 4, 136, 30, 15)}" fill="{deep}"/>'
        out += f'<path d="{rrect(192, y, 128, 22, 11)}" fill="{c}"/>'
        out += f'<path d="{rrect(200, y + 3, 112, 6, 3)}" fill="#fff" opacity=".55"/>'
    return out


# --- the other five, small ------------------------------------------------------------


def wafer_small(a: str, b: str, k: str, n: int = 3, rim: float = 20) -> str:
    cam, out = Cam(24, 42, 226, 256, 262), ""
    ring = [cam((math.cos(TAU * i / 60), math.sin(TAU * i / 60), 0)) for i in range(60)]
    out += poly(ring, "none", "", f' stroke="{k}" stroke-width="{rim}"')
    s, e = 0.86 / n, 0.12 / n
    for i in range(-n, n):
        for j in range(-n, n):
            q = [
                (x * s + dx, y * s + dy)
                for x, y, dx, dy in (
                    (i, j, e, e),
                    (i + 1, j, -e, e),
                    (i + 1, j + 1, -e, -e),
                    (i, j + 1, e, -e),
                )
            ]
            if max(math.hypot(*p) for p in q) < 0.92:
                out += poly([cam((*p, 0)) for p in q], a if i < 0 else b)
    return out


def wafer_tiny(a: str, b: str, k: str) -> str:
    return wafer_small(a, b, k, 2, 34)


def vessel_small(a: str, b: str, k: str) -> str:
    out = (
        f'<path d="{rrect(48, 48, 416, 416, 100)}{rrect(84, 84, 344, 344, 70)}" fill="{k}" '
        'fill-rule="evenodd"/>'
    )
    for x, c in ((118, a), (268, b)):
        out += f'<path d="M{x} 250H{x + 126}V332A63 63 0 0 1 {x} 332Z" fill="{c}"/>'
        if a != b:
            out += f'<path d="{rrect(x, 118, 126, 96, 48)}" fill="{c}" opacity=".35"/>'
    return out


def tide_small(a: str, b: str, k: str, n: int = 5) -> str:
    cam, out = Cam(45, 34, 196, 256, 280), ""
    for i in range(n):
        for j in range(n):
            m = (i + j - n + 1) / (n - 1)
            x, y = ((c - n / 2 + 0.5) / n * 1.72 for c in (i, j))
            r = 0.72 / n
            z = 0.55 * m * m
            out += poly(
                [
                    cam((x + dx * r, y + dy * r, z))
                    for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
                ],
                a if m < 0 or (m == 0 and i < j) else b,
            )
    return out


def tide_tiny(a: str, b: str, k: str) -> str:
    return tide_small(a, b, k, 3)


def thread_small(a: str, b: str, k: str) -> str:
    return thread(a, b, k, 7, 9, 13, True)


def thread_tiny(a: str, b: str, k: str) -> str:
    return thread(a, b, k, 7, 4, 26, True)


def hallmark_small(a: str, b: str, k: str) -> str:
    ring = "M256 24a232 232 0 1 0 .1 0ZM256 74a182 182 0 1 1 -.1 0Z"
    out = f'<path d="{ring}" fill="{k}" fill-rule="evenodd"/>'
    return out + "".join(
        f'<path d="{rrect(140, y, 232, 62, 31)}" fill="{c}"/>' for y, c in ((176, a), (274, b))
    )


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


def wave(cls: str, n: int, name: str, secs: str, gap: float, *stops_: tuple[str, str]) -> str:
    return keys(name, *stops_) + "".join(
        anim(f"{cls}{i}", name, secs, "ease-in-out", gap * i) for i in range(n)
    )


def gyrus_css(secs: str, gap: float) -> str:
    return (
        "".join(
            anim(f"gy-f.gy-m{i}", "gy-r", secs, "ease-in-out", gap * i)
            + anim(f"gy-g.gy-m{i}", "gy-g", secs, "ease-in-out", gap * i)
            for i in range(24)
        )
        + keys("gy-r", ("0%,22%,100%", REST), ("10%", "transform:translateY(-13px)"))
        + keys("gy-g", ("0%,22%,100%", OFF), ("10%", "opacity:.8"))
        + wave("gy-c", 4, "gy-c", secs, 0.08, ("0%,50%,80%,100%", ON), ("64%", "opacity:.45"))
    )


CSS = {
    "gyrus": gyrus_css("3s", 0.055),
    "mobius": wave("mb-f", 12, "mb-f", "1.5s", 0.125, ("0%,50%,100%", ON), ("22%", "opacity:.42")),
    "wafer": wave(
        "wf-d",
        16,
        "wf-d",
        "3s",
        0.09,
        ("0%,40%,100%", "fill-opacity:1"),
        ("20%", "fill-opacity:.1"),
    )
    + wave("wf-t", 6, "wf-t", "3s", 0.2, ("0%,60%,100%", ON), ("30%", "opacity:.15")),
    "vessel": keys(
        "vs-a",
        ("0%,8%,72%,100%", REST),
        ("30%", "transform:translate(-40px,-46px)"),
        ("52%", "transform:translate(30px,16px)"),
    )
    + anim("vs-a", "vs-a", f"{LOOP}s", "ease-in-out")
    + keys(
        "vs-b",
        ("0%,8%,72%,100%", REST),
        ("30%", "transform:translate(40px,62px)"),
        ("52%", "transform:translate(-30px,-16px)"),
    )
    + anim("vs-b", "vs-b", f"{LOOP}s", "ease-in-out"),
    "tide": wave(
        "td-c",
        17,
        "td-c",
        "3s",
        0.08,
        ("0%,50%,100%", REST),
        ("25%", "transform:translateY(-26px)"),
    ),
    "thread": wave("th-s", 16, "th-s", "3s", 0.12, ("0%,50%,100%", ON), ("25%", "opacity:.3")),
    "hallmark": keys("hm-s", ("0%,8%", REST), ("70%,100%", "transform:rotate(360deg)"))
    + ".hm-s{transform-origin:256px 256px}"
    + anim("hm-s", "hm-s", f"{LOOP}s", "cubic-bezier(.5,0,.2,1)"),
}


def grid(draw: Callable[[str, str, str], str]) -> Callable[[str, str, str], str]:
    """These are drawn on 512 units; everything that places a mark counts in 32."""
    return lambda a, b, k: f'<g transform="scale(.0625)">{draw(a, b, k)}</g>'


def mono(draw: Callable[[str, str, str], str], flat: Callable[[str, str, str], str]) -> Callable:
    """`draw`, or `flat` when all there is to draw with is one colour."""
    return lambda a, b, k: flat(a, b, k) if a == b else draw(a, b, k)


CONCEPTS = {
    name: Concept(
        name,
        title,
        idea,
        grid(mono(art, small)),
        grid(small),
        css,
        grid(tiny),
        work,
        done,
        plain and grid(plain),
        name == "strata",
    )
    for name, title, idea, art, small, tiny, plain, css, work, done in (
        (
            "strata",
            "A mind made of memory",
            "A brain cut into level sheets of silicon, like stacked memory. One half is the "
            "model you pay for, one is yours, and they are the same shape and the same height.",
            strata,
            strata_small,
            strata_tiny,
            strata_mid,
            STRATA_LOOP,
            STRATA_WORK,
            STRATA_DONE,
        ),
        (
            "gyrus",
            "The heatsink that folds",
            "Cooling fins round a lit chip, rising and falling like the folds of a brain.",
            gyrus,
            gyrus_flat,
            gyrus_tiny,
            gyrus_mid,
            CSS["gyrus"],
            gyrus_css("1.5s", 0.03),
            "",
        ),
        (
            "mobius",
            "One side",
            "A strip of memory with a half turn in it. Violet runs into green, and there was only "
            "ever one side.",
            mobius,
            mobius_flat,
            mobius_tiny,
            None,
            CSS["mobius"],
            "",
            "",
        ),
        (
            "tide",
            "Two hills, one level",
            "A floor of memory cells. A wave comes from each side and they meet level.",
            tide,
            tide_small,
            tide_tiny,
            None,
            CSS["tide"],
            "",
            "",
        ),
        (
            "thread",
            "Spun",
            "Threads of tokens wound into a form that a seed decides, one for each model.",
            thread,
            thread_small,
            thread_tiny,
            None,
            CSS["thread"],
            "",
            "",
        ),
        (
            "wafer",
            "The whole wafer",
            "A silicon wafer at an angle, dies and all, with paths running to its centre.",
            wafer,
            wafer_small,
            wafer_tiny,
            None,
            CSS["wafer"],
            "",
            "",
        ),
        (
            "vessel",
            "Level",
            "Two wells in one block of sapphire glass, settling to the same height.",
            vessel,
            vessel_small,
            vessel_small,
            None,
            CSS["vessel"],
            "",
            "",
        ),
        (
            "hallmark",
            "Turned metal",
            "A machined seal with an equals sign lit in it. A highlight sweeps round on a pass.",
            hallmark,
            hallmark_small,
            hallmark_small,
            None,
            CSS["hallmark"],
            "",
            "",
        ),
    )
}
