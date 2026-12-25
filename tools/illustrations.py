#!/usr/bin/env python3
"""Generate onpar's illustration set: the machines, the inference parts, the agents.

    python3 tools/illustrations.py

One grid (96 units), one stroke (3), one corner radius (6), so a card drawn at
48 px and the same card drawn at hero size are the same drawing. Every shape is
original and generic: no vendor's product, no vendor's mark. Vendors are named
in text beside a drawing, never inside it.

Colour carries the brand's fixed meaning. Lines are ink. Green is the open model
at work or something proven, violet the closed model, amber an estimate, red a
refusal. A drawing uses one of them at most twice.

Motion says what the part does: fans turn, tokens leave, memory fills. It is CSS,
so `prefers-reduced-motion` stops it, and a drawing at rest is complete.

Writes docs/assets/illus/*.svg and site/assets/illus/*.svg (standalone files, for
the README and the docs) and the same symbols as one inline sprite in
site/index.html, between the `sprite` markers, where they take the page's theme.
"""

from __future__ import annotations

import math
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import brand

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTS = (ROOT / "docs" / "assets" / "illus", ROOT / "site" / "assets" / "illus")
PAGE = ROOT / "site" / "index.html"


def box(x: float, y: float, w: float, h: float, r: float = 6, cls: str = "l") -> str:
    return f'<rect class="{cls}" x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{r:g}"/>'


def ln(d: str, cls: str = "l") -> str:
    return f'<path class="{cls}" d="{d}"/>'


def dot(x: float, y: float, r: float = 2.5, cls: str = "f") -> str:
    return f'<circle class="{cls}" cx="{x:g}" cy="{y:g}" r="{r:g}"/>'


def fan(cx: float, cy: float, r: float) -> str:
    """A ring and five swept blades. The blades turn; the ring does not."""
    blades = ""
    for i in range(5):
        a = 2 * math.pi * i / 5
        b = a + 0.85
        x1, y1 = cx + 0.26 * r * math.cos(a), cy + 0.26 * r * math.sin(a)
        x2, y2 = cx + 0.76 * r * math.cos(b), cy + 0.76 * r * math.sin(b)
        qx, qy = cx + 0.62 * r * math.cos(a), cy + 0.62 * r * math.sin(a)
        blades += f"M{x1:.1f} {y1:.1f}Q{qx:.1f} {qy:.1f} {x2:.1f} {y2:.1f}"
    return (
        f'<circle class="l" cx="{cx:g}" cy="{cy:g}" r="{r:g}"/>'
        f'<g class="a-spin" style="transform-origin:{cx:g}px {cy:g}px">'
        # The invisible disc keeps the turning box centred on the hub.
        f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="none"/>{ln(blades)}</g>'
        + dot(cx, cy, 2.2)
    )


def fill_bar(x: float, y: float, w: float, h: float, share: float, cls: str = "g") -> str:
    """A memory bar: its frame, and the part in use, which fills from the left."""
    return (
        box(x, y, w, h, min(4, h / 2)) + f'<rect class="{cls} a-fill" x="{x + 3:g}" y="{y + 3:g}" '
        f'width="{(w - 6) * share:.1f}" height="{h - 6:g}" rx="1.5"/>'
    )


def card(x: float, y: float, w: float, h: float, fans: int) -> str:
    """A GPU card: bracket, shroud, fans, edge connector."""
    r = min(h * 0.33, (w - 10) / fans / 2 - 3)
    step = (w - 8) / fans
    return (
        ln(f"M{x - 7:g} {y - 5:g}V{y + h + 7:g}")
        + box(x, y, w, h)
        + "".join(fan(x + 4 + step * (i + 0.5), y + h / 2, r) for i in range(fans))
        + ln(f"M{x + 10:g} {y + h:g}v6h{w * 0.42:g}v-6")
    )


def gpu() -> str:
    return card(15, 22, 72, 38, 2) + fill_bar(15, 74, 72, 11, 0.68)


def gpus() -> str:
    """Several cards in one machine, joined by a bridge."""
    out = box(8, 12, 80, 72, 8)
    for i in range(4):
        x = 17 + i * 17
        out += box(x, 30, 11, 42, 3) + ln(f"M{x + 5.5:g} 30v-7")
        out += (
            f'<rect class="g a-rise" style="animation-delay:{-i * 0.35:g}s" '
            f'x="{x + 3:g}" y="{40 - i % 2 * 4:g}" width="5" height="{29 + i % 2 * 4:g}" rx="1.5"/>'
        )
    return out + ln("M22.5 23H73.5")


def rack() -> str:
    out = box(20, 6, 56, 84, 7)
    for i in range(4):
        y = 14 + i * 18
        out += box(27, y, 42, 13, 3) + ln(f"M46 {y + 6.5:g}h16", "l thin")
        out += dot(34, y + 6.5, 2.4, "g a-blink" if i != 2 else "f")
    return out


def laptop() -> str:
    """One pool of memory shared by everything on the chip."""
    return (
        box(18, 16, 60, 44, 6)
        + ln("M8 74H88L82 66H14Z")
        + box(38, 27, 20, 20, 4)
        + ln("M43 27v-4M53 27v-4M43 51v-4M53 51v-4M38 32h-4M38 42h-4M62 32h-4M62 42h-4", "l thin")
        + '<rect class="g a-pulse" x="44" y="33" width="8" height="8" rx="2"/>'
    )


def minipc() -> str:
    return (
        box(14, 34, 68, 34, 8)
        + ln("M24 68v6M72 68v6")
        + ln("M50 45h20M50 51h20M50 57h20", "l thin")
        + dot(26, 51, 3, "g a-blink")
        + box(35, 46, 7, 10, 2)
    )


def tower() -> str:
    return (
        box(28, 8, 40, 80, 7)
        + ln("M36 20h24M36 28h24", "l thin")
        + dot(48, 42, 2.8, "g a-blink")
        + fan(48, 66, 12)
    )


def board() -> str:
    """A small module on a carrier board."""
    return (
        box(10, 18, 76, 60, 6)
        + box(30, 32, 30, 30, 5)
        + '<rect class="g a-pulse" x="39" y="41" width="12" height="12" rx="2.5"/>'
        + ln("M30 40H18M30 54H18M60 40h16M60 54h16", "l thin")
        + dot(18, 40)
        + dot(18, 54)
        + dot(76, 40)
        + dot(76, 54)
        + ln("M22 78v6M34 78v6M46 78v6M58 78v6M70 78v6", "l thin")
    )


def chip() -> str:
    """A die with a memory stack on each side and traffic on the lanes."""
    out = box(32, 32, 32, 32, 5)
    out += '<rect class="g a-pulse" x="42" y="42" width="12" height="12" rx="2.5"/>'
    for x in (7, 75):
        for y in (22, 52):
            out += box(x, y, 14, 22, 3) + ln(f"M{x + 4} {y + 8}h6M{x + 4} {y + 14}h6", "l thin")
    for i, y in enumerate((38, 58)):
        out += ln(f"M21 {y}H32", "g-l a-flow")
        out += ln(f"M75 {y}H64", "g-l a-flow")
        del i
    return out + ln("M40 32V20M56 32V20M40 64V76M56 64V76", "l thin")


def tpu() -> str:
    """A pod slice: chips on a torus mesh."""
    out = ln("M24 24H72V72H24ZM48 24V72M24 48H72", "l thin")
    for i, (x, y) in enumerate((x, y) for y in (24, 48, 72) for x in (24, 48, 72)):
        hot = i in (0, 4, 8)
        out += f'<rect class="bgf" x="{x - 9}" y="{y - 9}" width="18" height="18" rx="4"/>'
        out += box(x - 8, y - 8, 16, 16, 4)
        out += dot(x, y, 2.8, f"g a-blink d{i % 4}" if hot else "f")
    return out


def tokens() -> str:
    """Text leaving a model one piece at a time."""
    out = box(6, 30, 26, 36, 6) + ln("M13 42h12M13 48h8M13 54h12", "l thin")
    for i, w in enumerate((12, 18, 10)):
        x = 40 + sum((12, 18, 10)[:i]) + i * 5
        out += (
            f'<rect class="g a-token" style="animation-delay:{i * 0.32:g}s" x="{x}" y="42" '
            f'width="{w}" height="12" rx="3.5"/>'
        )
    return out + ln("M40 66H86", "l thin") + ln("M40 30H70", "l thin")


def tensor() -> str:
    """A grid of weights. Darker means larger."""
    out = box(12, 12, 72, 72, 8)
    shade = (0.9, 0.2, 0.55, 0.3, 0.25, 0.75, 0.15, 0.6, 0.5, 0.35, 1.0, 0.2, 0.15, 0.6, 0.3, 0.8)
    for i, o in enumerate(shade):
        x, y = 20 + (i % 4) * 14.6, 20 + (i // 4) * 14.6
        out += (
            f'<rect class="g a-shim d{i % 4}" style="--o:{o:g}" x="{x:g}" y="{y:g}" '
            'width="12" height="12" rx="2.5"/>'
        )
    return out


def kv() -> str:
    """Conversation memory: a stack that grows with every token."""
    out = ""
    for i in range(4):
        y = 66 - i * 14
        out += f'<path class="bgf" d="M48 {y - 12}L84 {y}L48 {y + 12}L12 {y}Z"/>'
        out += ln(f"M48 {y - 12}L84 {y}L48 {y + 12}L12 {y}Z", "g-l a-drop" if i == 3 else "l")
    return out


def batch() -> str:
    """Requests of different lengths sharing the same step."""
    out = ln("M14 12V84")
    for i, w in enumerate((56, 30, 66, 42)):
        y = 17 + i * 17
        out += box(22, y, w, 11, 4)
        out += f'<rect class="g a-grow d{i}" x="25" y="{y + 3}" width="{w - 6}" height="5" rx="2"/>'
    return out


def gateway() -> str:
    """Traffic in, split between the paid model and the open one."""
    return (
        ln("M6 48H34")
        + '<path class="l" d="M48 34L62 48L48 62L34 48Z"/>'
        + ln("M55 41C64 30 68 26 74 26", "v-l a-flow")
        + ln("M55 55C64 66 68 70 74 70", "g-l a-flow")
        + box(74, 17, 16, 18, 5, "v-l")
        + box(74, 61, 16, 18, 5, "g-l")
    )


def pods() -> str:
    """A cluster: machines, and the containers scheduled onto them."""
    out = ""
    for i, (x, y) in enumerate(((8, 10), (52, 10), (30, 52))):
        out += box(x, y, 36, 34, 6)
        for j in range(2):
            hot = (i, j) in ((0, 0), (1, 1), (2, 0))
            cx = x + 12 + j * 13
            hexa = "".join(
                f"{'M' if not k else 'L'}{cx + 5.4 * math.cos(math.pi / 3 * k):.1f} "
                f"{y + 17 + 5.4 * math.sin(math.pi / 3 * k):.1f}"
                for k in range(6)
            )
            out += f'<path class="{"g a-blink" if hot else "l thin"} d{i}" d="{hexa}Z"/>'
    return out


# --- the four agents ----------------------------------------------------------


def profiler() -> str:
    """Listens to a goal and writes down what it means."""
    return (
        '<path class="l" d="M16 14H80A6 6 0 0 1 86 20V56A6 6 0 0 1 80 62H46L30 78V62H16'
        'A6 6 0 0 1 10 56V20A6 6 0 0 1 16 14Z"/>'
        + "".join(
            f'<path class="g-l a-voice d{i}" d="M{26 + i * 11} {38 - h}V{38 + h}"/>'
            for i, h in enumerate((5, 11, 7, 13, 6))
        )
    )


def scout() -> str:
    """Sweeps the catalogue for what fits."""
    return (
        '<circle class="l" cx="44" cy="44" r="30"/><circle class="l thin" cx="44" cy="44" r="16"/>'
        + '<g class="a-sweep" style="transform-origin:44px 44px">'
        + '<circle cx="44" cy="44" r="30" fill="none"/>'
        + ln("M44 44L65 23", "g-l")
        + "</g>"
        + dot(44, 44, 3, "g")
        + dot(34, 30, 3)
        + dot(58, 54, 3)
        + ln("M66 66L86 86")
    )


def tuner() -> str:
    out = ""
    for i, (y, k) in enumerate(((24, 62), (48, 32), (72, 52))):
        out += ln(f"M10 {y}H86")
        out += f'<g class="a-slide d{i}"><circle class="bgf" cx="{k}" cy="{y}" r="9"/>'
        out += f'<circle class="{"g-l" if i == 1 else "l"}" cx="{k}" cy="{y}" r="8"/></g>'
    return out


def critic() -> str:
    """The logo's two halves, sheet beside sheet, and a judgement: are they level?"""
    return (
        box(12, 10, 72, 76, 8)
        + ln("M27 28H43M27 41H43", "v-l")
        + ln("M53 28H69M53 41H69", "g-l")
        + ln("M32 67l8 8L62 60")
    )


# --- the loop -----------------------------------------------------------------


def capture() -> str:
    """Requests pass through; a copy is kept with the private parts struck out."""
    return (
        ln("M4 26H92", "v-l a-flow")
        + ln("M48 26V40M42 35L48 41L54 35")
        + box(20, 46, 56, 42, 6)
        + ln("M30 58h14M30 67h36M30 76h10M50 76h12", "l thin")
        + '<rect class="f" x="48" y="54.5" width="18" height="7" rx="2"/>'
    )


def sort() -> str:
    out = dot(16, 48, 5)
    for i, y in enumerate((18, 48, 78)):
        out += ln(f"M21 48C34 48 32 {y} 46 {y}", "l thin")
        out += box(46, y - 9, 40, 18, 5, "g-l" if i == 1 else "l")
        out += "".join(dot(56 + k * 10, y, 2.5, "g" if i == 1 else "f") for k in range(3 - i % 2))
    return out


def size() -> str:
    """Three parts of memory measured against what the machine has."""
    return (
        box(8, 34, 80, 26, 6)
        + '<rect class="g a-fill" x="13" y="39" width="34" height="16" rx="2.5"/>'
        + '<rect class="g half" x="49" y="39" width="16" height="16" rx="2.5"/>'
        + ln("M8 72v8M88 72v8M8 76H88", "l thin")
        + ln("M28 22v6M48 18v10M68 22v6", "l thin")
    )


def prove() -> str:
    """Intervals against a bar. Only the one wholly past it counts."""
    out = ln("M58 10V86", "v-l dash")
    for i, (a, m, b) in enumerate(((20, 40, 66), (64, 76, 88), (30, 52, 78))):
        y = 26 + i * 22
        cls = "g-l" if i == 1 else "l"
        out += ln(f"M{a} {y}H{b}", cls) + dot(m, y, 5, "g" if i == 1 else "f")
    return out


def run() -> str:
    return card(17, 16, 68, 34, 2) + tokens_row(17, 68)


def tokens_row(x: float, y: float) -> str:
    out, cx = "", x
    for i, w in enumerate((12, 20, 9, 15)):
        out += (
            f'<rect class="g a-token" style="animation-delay:{i * 0.28:g}s" x="{cx:g}" y="{y:g}" '
            f'width="{w}" height="11" rx="3.5"/>'
        )
        cx += w + 4
    return out


def guard() -> str:
    return (
        '<path class="l" d="M48 8L80 20V46C80 66 66 80 48 88C30 80 16 66 16 46V20Z"/>'
        + ln("M30 33H43M30 46H43M35 59H43", "v-l")
        + ln("M53 33H66M53 46H66M53 59H61", "g-l")
    )


#: name -> (drawing, what it shows). The order is the contact sheet's.
SET = {
    "gpu": (gpu, "A GPU card with two fans above a memory bar"),
    "gpus": (gpus, "Four GPUs in one machine"),
    "rack": (rack, "A server rack"),
    "laptop": (laptop, "A laptop with one shared pool of memory"),
    "minipc": (minipc, "A small desktop computer"),
    "tower": (tower, "A desktop tower"),
    "board": (board, "A compute module on a carrier board"),
    "chip": (chip, "A processor die fed by four memory stacks"),
    "tpu": (tpu, "Nine accelerator chips on a mesh"),
    "tokens": (tokens, "Tokens leaving a model one at a time"),
    "tensor": (tensor, "A grid of model weights"),
    "kv": (kv, "Conversation memory growing layer by layer"),
    "batch": (batch, "Four requests of different lengths in one batch"),
    "gateway": (gateway, "Traffic split between the paid model and the open model"),
    "pods": (pods, "Pods on three cluster nodes"),
    "profiler": (profiler, "The Profiler agent: listening to a goal"),
    "scout": (scout, "The Scout agent: sweeping for a model that fits"),
    "tuner": (tuner, "The Tuner agent: setting the engine's controls"),
    "critic": (critic, "The Critic agent: checking whether two halves are level"),
    "capture": (capture, "Requests copied with private parts struck out"),
    "sort": (sort, "Requests sorted into tasks"),
    "size": (size, "Memory parts measured against a machine"),
    "prove": (prove, "Score intervals against a passing bar"),
    "run": (run, "A GPU producing tokens"),
    "guard": (guard, "A shield holding two level halves"),
}


def inference(w: int = 1200) -> str:
    """The whole job in one picture, 200 tall: requests in, a GPU holding the model
    and the conversations, tokens out. The memory bar is to scale for the recorded
    L40S run (RECORDED below), so the picture is a chart as well."""
    mid = w / 2
    left, right = mid - 170, mid + 170
    out = ""
    for i in range(6):
        y = 18 + i * 32
        out += ln(f"M{30 + i % 3 * 26} {y + 9:g}H{left - 34:g}", "l thin dash")
        for j in range(2):
            x = 44 + i * 53 % 80 + j * 190
            width = 44 + (i * 29 + j * 17) % 46
            out += (
                f'<g class="a-in" style="animation-delay:{-i * 1.7 % 5.4 - 5.4:.1f}s">'
                f'<rect class="bgl" x="{x:g}" y="{y:g}" width="{width}" height="18" rx="6"/>'
                + ln(f"M{x + 10:g} {y + 9:g}h{width - 20}", "l thin")
                + "</g>"
            )
    out += card(left, 14, 340, 112, 3)
    r = RECORDED
    a, b = 340 * r["weights"] / r["total"], 340 * r["kv"] / r["total"]
    out += box(left - 4, 152, 348, 34, 8)
    out += f'<rect class="g" x="{left:g}" y="156" width="{a - 2:.1f}" height="26" rx="5"/>'
    out += (
        f'<rect class="g a-grow half" x="{left + a:.1f}" y="156" width="{b:.1f}" '
        'height="26" rx="4"/>'
    )
    for i in range(8):
        y, x = 12 + i * 24, right + 40
        for j in range(12):
            width = 12 + (i * 7 + j * 11) % 26
            if x + width > w - 24 - i % 3 * 22:
                break
            out += (
                f'<rect class="g a-out" style="animation-delay:{j * 0.16 + i * 0.27 - 5:.2f}s" '
                f'x="{x:g}" y="{y}" width="{width}" height="12" rx="4"/>'
            )
            x += width + 6
    return out


#: docs/guide/_runs/aws-l40s-2026-12-25, files 07 (GiB) and 10 (tokens a second).
RECORDED = {"weights": 17.57, "kv": 5.19, "total": 44.39, "streams": 32, "tps": 1005.9}


def check_recorded() -> None:
    run = ROOT / "docs" / "guide" / "_runs" / "aws-l40s-2026-12-25"
    memory, load = (run / "07-vllm-memory.txt").read_text(), (run / "10-load.txt").read_text()
    r = RECORDED
    assert f"Model loading took {r['weights']} GiB" in memory
    assert f"({r['kv']} GiB)" in memory and f"/{r['total']} GiB) on startup" in memory
    assert f"aggregate   {r['tps']} output tok/s" in load.split(f"concurrency {r['streams']}:")[1]


# --- the node: the landing page's hero, in isometric ------------------------------


def node() -> str:
    """Two GPU cards on a board, their memory in blocks in front, tokens leaving.

    Drawn in the page's own classes (`n-*` in site.css), so it takes the theme. At rest
    the lit blocks are the recorded L40S run, one shade for the model and one for the
    conversations; the simulator relights them for the machine and job a reader picks."""
    cx, cy = 0.866, 0.5

    def at(x: float, y: float, z: float = 0) -> str:
        return f"{(x - y) * cx:.1f} {(x + y) * cy - z:.1f}"

    def slab(
        x: float, y: float, z: float, w: float, d: float, h: float, cls: str, more: str = ""
    ) -> str:
        """A box: top, the side facing left, the side facing right."""
        x1, y1, top = x + w, y + d, z + h
        faces = (
            ("n-l", ((x, y1, top), (x1, y1, top), (x1, y1, z), (x, y1, z))),
            ("n-r", ((x1, y, top), (x1, y1, top), (x1, y1, z), (x1, y, z))),
            ("n-t", ((x, y, top), (x1, y, top), (x1, y1, top), (x, y1, top))),
        )
        body = "".join(
            f'<path class="{c}" d="M{"L".join(at(*q) for q in pts)}Z"/>' for c, pts in faces
        )
        return f'<g class="{cls}"{more}>{body}</g>'

    def on_top(x: float, y: float, z: float, body: str) -> str:
        """Put a flat drawing on a horizontal plane, so its circles are true ellipses."""
        px, py = at(x, y, z).split()
        return f'<g transform="matrix({cx} {cy} {-cx} {cy} {px} {py})">{body}</g>'

    def blades(r: float, n: int = 9) -> str:
        def pt(rad: float, a: float) -> str:
            return f"{rad * r * math.cos(a):.1f} {rad * r * math.sin(a):.1f}"

        d = ""
        for i in range(n):
            a = 2 * math.pi * i / n
            d += (
                f"M{pt(0.24, a)}Q{pt(0.66, a + 0.05)} {pt(0.9, a + 0.55)}"
                f"L{pt(0.9, a + 0.95)}Q{pt(0.6, a + 0.62)} {pt(0.24, a + 0.5)}Z"
            )
        return d

    w, d = 330, 268
    lanes = (44, 74, 146, 176)
    out = '<g class="n-back">'
    for i, x in enumerate((60, 120, 210, 270)):  # requests, along the far axis
        out += f'<path class="n-rail" d="M{at(x, -250)}L{at(x, 0)}"/>'
        out += "".join(
            slab(x - 7, -250, 0, 14, 34, 7, f"n-req n-q{(i * 3 + j * 4) % 8}") for j in range(2)
        )
    out += '</g><g class="n-body">' + slab(0, 0, -16, w, d, 16, "n-board")
    out += "".join(f'<path class="n-trace" d="M{at(292, y)}L{at(w, y)}"/>' for y in lanes)
    for x in range(32, 312, 24):
        out += f'<path class="n-pin" d="M{at(x, 196)}L{at(x, 206)}"/>'
    for k, y in enumerate((18, 108)):
        out += slab(18, y, 6, 274, 78, 24, "n-card")
        body = "".join(f'<path class="n-fin" d="M{196 + q * 7} 8V70"/>' for q in range(11))
        body += "".join(
            f'<g transform="translate({fx} 39)"><circle class="n-well" r="31"/>'
            f'<g class="n-fan n-f{k}"><circle r="28.5" fill="none"/><path d="{blades(31)}"/></g>'
            '<circle class="n-hub" r="6.2"/></g>'
            for fx in (42, 118)
        )
        out += on_top(18, y, 30, body)
    r, n = RECORDED, 24
    model = round(n * r["weights"] / r["total"])
    lit = round(n * (r["weights"] + r["kv"]) / r["total"])
    for row in (1, 0):  # the far row first, so the near one covers it
        for c in range(12):
            i = (1 - row) * 12 + c
            x, y = 24 + c * 24, 212 + (1 - row) * 25
            state = (" on" if i < lit else "") + (" kv" if model <= i < lit else "")
            out += slab(x, y, 0, 19, 20, 2, "n-slot")
            more = f' data-i="{i}" style="--i:{i}"'
            out += slab(x, y, 2, 19, 20, 15, f"n-cell{state}", more)
    out += '</g><g class="n-out">'
    for i, y in enumerate(lanes):
        out += f'<path class="n-rail" d="M{at(w, y)}L{at(720, y)}"/>'
        for j in range(4):
            long = (30, 18, 40, 24)[(i + j) % 4]
            out += slab(w, y - 6, 0, long, 12, 8, f"n-tok n-q{(i * 3 + j * 2) % 8}")
    return out + "</g>"


#: Shared by the standalone files and, unprefixed, by site/assets/site.css.
CSS = (
    ".l,.g-l,.v-l{fill:none;stroke:var(--ink);stroke-width:3;stroke-linecap:round;"
    "stroke-linejoin:round}.thin{stroke-width:2.2;opacity:.6}"
    ".g-l{stroke:var(--accent-text)}.v-l{stroke:var(--violet)}.dash{stroke-dasharray:1 7}"
    ".f{fill:var(--ink)}.g{fill:var(--accent-text)}.half{opacity:.45}.bgf{fill:var(--ib,var(--bg))}"
    ".a-shim{opacity:var(--o)}.bgl{fill:var(--ib,var(--bg));stroke:var(--ink);stroke-width:2.4}"
    "@media (prefers-reduced-motion:no-preference){"
    ".a-spin{animation:i-spin 2.6s linear infinite}"
    ".a-sweep{animation:i-spin 5s linear infinite}"
    ".a-fill{transform-box:fill-box;transform-origin:0 50%;"
    "animation:i-fill 4.5s cubic-bezier(.2,.7,.2,1) infinite}"
    ".a-grow{transform-box:fill-box;transform-origin:0 50%;animation:i-grow 3.2s linear infinite}"
    ".a-rise{transform-box:fill-box;transform-origin:50% 100%;"
    "animation:i-rise 2.4s ease-in-out infinite alternate}"
    ".a-blink{animation:i-blink 2.4s ease-in-out infinite}"
    ".a-pulse{animation:i-blink 2.8s ease-in-out infinite}"
    ".a-token{animation:i-token 2.8s ease-out infinite}"
    ".a-shim{animation:i-shim 4s ease-in-out infinite}"
    ".a-in{animation:i-in 5.4s linear infinite}.a-out{animation:i-out 5s linear infinite}"
    ".a-flow{stroke-dasharray:5 7;animation:i-flow 1s linear infinite}"
    ".a-drop{animation:i-drop 2.8s cubic-bezier(.2,.7,.2,1) infinite}"
    ".a-voice{transform-box:fill-box;transform-origin:50% 50%;"
    "animation:i-voice 1.1s ease-in-out infinite alternate}"
    ".a-slide{animation:i-slide 3.4s ease-in-out infinite alternate}"
    ".d1{animation-delay:-.7s}.d2{animation-delay:-1.5s}.d3{animation-delay:-2.2s}"
    ".d4{animation-delay:-.4s}}"
    "@keyframes i-spin{to{transform:rotate(360deg)}}"
    "@keyframes i-fill{0%{transform:scaleX(.12)}60%,100%{transform:none}}"
    "@keyframes i-grow{0%{transform:scaleX(.08)}85%,100%{transform:none}}"
    "@keyframes i-rise{from{transform:scaleY(.55)}to{transform:none}}"
    "@keyframes i-blink{0%,100%{opacity:1}50%{opacity:.35}}"
    "@keyframes i-token{0%{opacity:.12;transform:translateX(-6px)}18%,82%{opacity:1;transform:none}"
    "100%{opacity:.12}}"
    "@keyframes i-in{0%{opacity:0;transform:translateX(-60px)}20%,75%{opacity:1}"
    "100%{opacity:0;transform:translateX(150px)}}"
    "@keyframes i-out{0%{opacity:.1}4%,70%{opacity:1}90%,100%{opacity:.1}}"
    "@keyframes i-shim{0%,100%{opacity:var(--o)}50%{opacity:calc(1.1 - var(--o))}}"
    "@keyframes i-flow{to{stroke-dashoffset:-24}}"
    "@keyframes i-drop{0%{opacity:0;transform:translateY(-12px)}40%,100%{opacity:1;transform:none}}"
    "@keyframes i-voice{from{transform:scaleY(.4)}to{transform:none}}"
    "@keyframes i-slide{from{transform:translateX(-7px)}to{transform:translateX(9px)}}"
)


def _vars(p: dict[str, str]) -> str:
    return "".join(f"--{k}:{p[k]};" for k in ("bg", "ink", "accent-text", "violet", "amber", "red"))


def standalone(name: str) -> str:
    draw, label = SET[name]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" width="96" height="96" '
        f'role="img" aria-label="{label}"><style>:root{{{_vars(brand.DARK)}}}'
        f"@media (prefers-color-scheme:light){{:root{{{_vars(brand.LIGHT)}}}}}{CSS}</style>"
        f"{draw()}</svg>\n"
    )


def sprite() -> str:
    return (
        '<svg class="sprite" aria-hidden="true" width="0" height="0">'
        + "".join(
            f'<symbol id="i-{n}" viewBox="0 0 96 96">{d()}</symbol>' for n, (d, _) in SET.items()
        )
        + "</svg>"
    )


def inject(page: pathlib.Path, marker: str, body: str) -> None:
    """Replace what sits between `<!-- gen:marker -->` and `<!-- /gen:marker -->`."""
    text = page.read_text()
    a, b = f"<!-- gen:{marker} -->", f"<!-- /gen:{marker} -->"
    if text.count(a) != 1 or text.count(b) != 1:
        raise SystemExit(f"{page.name}: expected exactly one {a} … {b}")
    head, rest = text.split(a)
    _, tail = rest.split(b)
    page.write_text(f"{head}{a}\n{body}\n{b}{tail}")


def main() -> None:
    import xml.etree.ElementTree as ET

    for out in OUTS:
        out.mkdir(parents=True, exist_ok=True)
        for name in SET:
            text = standalone(name)
            ET.fromstring(text)
            used = set(re.findall(r'class="([^"]*)"', text))
            for cls in {c for u in used for c in u.split()} - {"d0"}:
                assert f".{cls}{{" in CSS or f".{cls}," in CSS, f"{name}: no rule for .{cls}"
            (out / f"{name}.svg").write_text(text)
    (ROOT / "site" / "assets" / "illus.css").write_text(
        "/* GENERATED by tools/illustrations.py; edit there. The illustration set's classes. */\n"
        + CSS
        + "\n"
    )
    if PAGE.exists() and "<!-- gen:sprite -->" in PAGE.read_text():
        inject(PAGE, "sprite", sprite())
        check_recorded()
        r = RECORDED
        used = r["weights"] + r["kv"]
        inject(
            PAGE,
            "node",
            f'<svg id="node" viewBox="-250 -140 640 460" role="img" aria-label="A machine with '
            f"two graphics cards. {used:.1f} of {r['total']:.1f} GiB of memory is filled, and "
            f'tokens are streaming out">{node()}</svg>',
        )
    print(f"illustrations: {len(SET)} drawings -> docs/assets/illus, site/assets/illus")


if __name__ == "__main__":
    main()
