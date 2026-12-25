#!/usr/bin/env python3
"""Generate the learning-module diagrams.

One generator rather than eight hand-drawn files, because consistency across a
teaching set matters more than any individual picture: the same hue must mean the
same thing in every diagram, or the reader has to relearn the legend each time.

## The palette is the brand's

Colours come from tools/brand.py, so a diagram, the site and the logo cannot
drift apart. Slot 0 is the open model or something proven, slot 1 the paid model,
slot 2 an estimate, slot 3 a refusal. A teaching diagram with no models in it uses
the same four as plain categories and labels each one directly. Every pair is
checked for contrast by `python3 tools/brand.py --contrast`.

Four slots, not five: anything beyond that is faceted.

Run: `python tools/diagrams.py` — writes into docs/assets/.
"""

from __future__ import annotations

import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import brand
import illustrations as art

ROOT = pathlib.Path(__file__).resolve().parents[1]
# Both trees, because they are served by different things: docs/assets/ is what
# the repo markdown links to, site/assets/ is what the published page fetches.
# Writing to only one is how a diagram exists and still 404s.
OUTS = (ROOT / "docs" / "assets", ROOT / "site" / "assets")

# --- the design system, in one place ------------------------------------------

SERIES, SERIES_LIGHT = (
    tuple(p[k] for k in ("accent-text", "violet", "amber", "red"))
    for p in (brand.DARK, brand.LIGHT)
)
FONT = "Geist,ui-sans-serif,-apple-system,'Segoe UI',Inter,system-ui,sans-serif"
MONO = "'Geist Mono',ui-monospace,'SF Mono',Menlo,monospace"


def surfaces(p: dict[str, str]) -> str:
    return (
        f"--bg:{p['bg']};--panel:{p['surface']};--ink:{p['ink']};--ink2:{p['ink2']};"
        f"--muted:{p['ink2']};--grid:{p['line-strong']};--on:{p['bg']};"
    )


def head(w: int, h: int, title: str, desc: str) -> list[str]:
    """Open an SVG with the theme block and an accessible title.

    Dark is the designed mode (the site is dark-first); the light block is a
    *selected* set of steps from the same hues, validated separately — never an
    automatic inversion, which would put unvalidated colours on a surface nobody
    checked.
    """
    light = "".join(f"--s{i}:{c};" for i, c in enumerate(SERIES_LIGHT))
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="{w}" height="{h}" role="img" '
        f'aria-labelledby="t d" font-family="{FONT}">',
        f"<title id='t'>{title}</title><desc id='d'>{desc}</desc>",
        "<style>",
        ":root{"
        + "".join(f"--s{i}:{c};" for i, c in enumerate(SERIES))
        + surfaces(brand.DARK)
        + "}",
        "@media (prefers-color-scheme:light){:root:not([data-theme=dark]){"
        + light
        + surfaces(brand.LIGHT)
        + "}}",
        ":root[data-theme=light]{" + light + surfaces(brand.LIGHT) + "}",
        ".t{fill:var(--ink);font-size:15px;font-weight:650}"
        ".sub{fill:var(--ink2);font-size:11.5px}"
        ".lb{fill:var(--ink2);font-size:11px}"
        ".ax{fill:var(--muted);font-size:10.5px}"
        f".m{{font-family:{MONO};font-size:10.5px;fill:var(--ink2)}}"
        ".g{stroke:var(--grid);stroke-width:1}"
        ".note{fill:var(--muted);font-size:10.5px;font-style:italic}"
        # --- motion -------------------------------------------------------
        # Animation is used only where the thing being taught IS a process over
        # time — a token stream, a slot refilling, a saturated pipe. On a static
        # magnitude it would be decoration competing with the data, so most of
        # these diagrams stay still on purpose.
        #
        # CSS keyframes rather than SMIL, for one reason that matters: a media
        # query can switch them off. Motion a reader cannot stop is an
        # accessibility failure, and `prefers-reduced-motion` is honoured here
        # in the shared header so no individual diagram can forget it.
        "@keyframes clkpulse{0%,100%{opacity:.45}50%{opacity:1}}"
        "@keyframes clkflow{to{stroke-dashoffset:-28}}"
        "@keyframes clkpop{0%{opacity:0}3%{opacity:1}92%{opacity:1}100%{opacity:0}}"
        ".pulse{animation:clkpulse 2.4s ease-in-out infinite}"
        ".flow{animation:clkflow 1.1s linear infinite}"
        # No `opacity:0` on the class itself. The hidden-until-my-turn state
        # comes from the backwards fill of `both`, so a renderer that ignores
        # CSS animation entirely leaves these marks VISIBLE rather than blanking
        # them — the difference between "not animated" and "half the diagram is
        # missing" in whatever strips CSS from an <img> next.
        ".pop{animation:clkpop 6s linear infinite both}"
        # Weights streaming from memory onto the die, and the die lighting as
        # they land. SVG needs transform-box:fill-box or the transform origin is
        # the viewport, not the element.
        "@keyframes clkstream{from{transform:translateX(0)}to{transform:translateX(46px)}}"
        "@keyframes clklight{0%,12%{opacity:.10}26%,68%{opacity:1}84%,100%{opacity:.10}}"
        ".stream{transform-box:fill-box;animation:clkstream 1.15s linear infinite}"
        ".light{animation:clklight 3.45s ease-in-out infinite}"
        "@media (prefers-reduced-motion:reduce){"
        ".pulse,.flow,.pop,.stream,.light{animation:none;opacity:1;transform:none}}",
        "</style>",
        f'<rect width="{w}" height="{h}" fill="var(--bg)"/>',
        f'<text x="28" y="30" class="t">{title}</text>',
    ]


def legend(x: int, y: int, items: list[tuple[int, str]]) -> str:
    """Legend swatches. Always present for >=2 series — identity is never colour
    alone, and every diagram here also direct-labels."""
    out, dx = [], 0
    for slot, label in items:
        out.append(
            f'<rect x="{x + dx}" y="{y - 7}" width="9" height="9" rx="2.5" '
            f'fill="var(--s{slot})"/>'
            f'<text x="{x + dx + 14}" y="{y + 1}" class="lb">{label}</text>'
        )
        dx += 26 + int(len(label) * 6.6)
    return "".join(out)


def bar(x: float, y: float, w: float, h: float, slot: int, r: float = 4) -> str:
    """A data mark. 4px rounded end, 2px surface gap handled by the caller."""
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{max(h, 0.1):.1f}" '
        f'rx="{r}" fill="var(--s{slot})"/>'
    )


def chip(
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    pins_per_side: int = 4,
    accent: int | None = None,
    net: bool = True,
    proven: bool = False,
    anim: bool = False,
) -> str:
    """A silicon package with a neural graph on the die.

    The motif for this product in one object: a chip that visibly has a *model*
    on it. Pins on all four sides and a pin-1 notch are what make a rounded
    rectangle read as hardware; the node graph on the die is what makes it read
    as an LLM rather than any old processor.

    ``proven=True`` adds the check badge, which is not decoration — it is the
    one claim this product exists to make about a piece of silicon: that what
    runs on it was measured, not assumed.
    """
    body = f"var(--s{accent})" if accent is not None else "var(--grid)"
    out: list[str] = []

    # Contacts on every side, drawn first so the body covers their inner ends.
    for i in range(1, pins_per_side + 1):
        fx = x + i * w / (pins_per_side + 1) - 2.5
        fy = y + i * h / (pins_per_side + 1) - 2.5
        for px, py, pw, ph in (
            (fx, y - 8, 5, 11),  # top
            (fx, y + h - 3, 5, 11),  # bottom
            (x - 8, fy, 11, 5),  # left
            (x + w - 3, fy, 11, 5),  # right
        ):
            out.append(
                f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw}" height="{ph}" rx="2" '
                f'fill="{body}" opacity="0.55"/>'
            )

    out.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{min(w, h) * 0.17:.0f}" '
        f'fill="{body}" opacity="0.30"/>'
    )
    out.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{min(w, h) * 0.17:.0f}" '
        f'fill="none" stroke="{body}" stroke-width="1.5" opacity="0.9"/>'
    )

    # The die: an inset panel, where the model actually sits.
    inset = min(w, h) * 0.19
    dx, dy = x + inset, y + inset
    dw, dh = w - 2 * inset, h - 2 * inset
    out.append(
        f'<rect x="{dx:.1f}" y="{dy:.1f}" width="{dw:.1f}" height="{dh:.1f}" '
        f'rx="{min(dw, dh) * 0.16:.0f}" fill="var(--bg)" opacity="0.55"/>'
    )

    if net:
        # Centre node plus a ring of six: enough to read as a network, few
        # enough to stay legible when this is 40px wide in a heading.
        cx, cy = dx + dw / 2, dy + dh / 2
        r = min(dw, dh) * 0.30
        pts = [
            (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
            for a in range(-90, 270, 60)
        ]
        nr = max(1.8, min(dw, dh) * 0.055)
        for i, (px, py) in enumerate(pts):
            qx, qy = pts[(i + 1) % len(pts)]
            out.append(
                f'<path d="M {cx:.1f} {cy:.1f} L {px:.1f} {py:.1f}" '
                f'stroke="{body}" stroke-width="1.1" opacity="0.75"/>'
                f'<path d="M {px:.1f} {py:.1f} L {qx:.1f} {qy:.1f}" '
                f'stroke="{body}" stroke-width="1.1" opacity="0.45"/>'
            )
        # Not a decorative graph in one colour. The ring runs through this
        # product's own two poles — violet for the incumbent you are paying for,
        # green for the candidate you are proving — so the die shows a migration
        # *happening on it* rather than a generic neural-network sticker. The
        # centre node is the gate the traffic crosses.
        for i, (px, py) in enumerate(pts):
            moved = i >= len(pts) // 2
            paint = "var(--s0)" if moved else "var(--s1)"
            a = f' class="light" style="animation-delay:{0.9 + i * 0.12:.2f}s"' if anim else ""
            out.append(f'<circle{a} cx="{px:.1f}" cy="{py:.1f}" r="{nr:.1f}" fill="{paint}"/>')
        ac = ' class="light" style="animation-delay:1.6s"' if anim else ""
        out.append(f'<circle{ac} cx="{cx:.1f}" cy="{cy:.1f}" r="{nr * 1.5:.1f}" fill="var(--s0)"/>')

    if proven:
        bx, by, br = x + w - 4, y + h - 4, min(w, h) * 0.19
        out.append(
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{br:.1f}" fill="var(--bg)"/>'
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{br - 2:.1f}" fill="var(--s0)"/>'
            f'<path d="M {bx - br * 0.42:.1f} {by:.1f} l {br * 0.28:.1f} {br * 0.30:.1f} '
            f'l {br * 0.58:.1f} {-br * 0.62:.1f}" fill="none" stroke="#fff" '
            f'stroke-width="{max(1.6, br * 0.17):.1f}" stroke-linecap="round" '
            f'stroke-linejoin="round"/>'
        )
    return "".join(out)


def note(parts: list[str], x: int, y: int, text: str, per_line: int = 116) -> None:
    """Wrap a footnote to the canvas width.

    Every overflow bug in the first pass was a long note running off the right
    edge, so wrapping lives here rather than in each caller's head.
    """
    words, line, lines = text.split(), "", []
    for w in words:
        if len(line) + len(w) + 1 > per_line:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    lines.append(line)
    for i, ln in enumerate(lines):
        parts.append(f'<text x="{x}" y="{y + i * 16}" class="note">{ln}</text>')


def save(name: str, parts: list[str], outs: tuple[pathlib.Path, ...] = OUTS) -> None:
    parts.append("</svg>")
    body = "\n".join(parts)
    for out in outs:
        out.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(body)
    print(f"  {name}  {len(body) / 1024:.1f} KB  →  {len(outs)} trees")


# --- 1. where the memory goes --------------------------------------------------


def memory_breakdown() -> None:
    """Stacked bars: the KV cache is the term that surprises people.

    Magnitude across a few categories at four concurrency levels — a stacked bar
    is the right form because the *total* crossing the ceiling is the point, and
    the composition explains why.
    """
    W, H = 860, 452
    p = head(
        W,
        H,
        "Where the memory goes",
        "Stacked memory use for a 32B model at 32k context as concurrency rises "
        "from 1 to 32. Weights stay constant; the KV cache grows linearly and is "
        "what eventually exceeds the 80 GB ceiling.",
    )
    p.append(
        '<text x="28" y="50" class="sub">32B model · 8-bit weights · 32k context '
        "· the KV cache is the term that moves</text>"
    )

    weights, overhead = 32.0, 4.0
    kv_per = 2.0  # GiB per concurrent stream at 32k, GQA
    levels = [1, 4, 16, 32]
    ceiling = 80.0

    x0, y0, plot_h, bw, gap = 90, 92, 232, 74, 46
    scale = plot_h / 96.0

    def ypx(gib: float) -> float:
        return y0 + plot_h - gib * scale

    for gib in range(0, 97, 24):
        y = ypx(gib)
        p.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{W - 250}" y2="{y:.1f}" class="g"/>')
        p.append(f'<text x="{x0 - 10}" y="{y + 3.5:.1f}" class="ax" text-anchor="end">{gib}</text>')
    p.append(f'<text x="{x0 - 30}" y="{y0 - 14}" class="ax" text-anchor="start">GiB</text>')

    yc = ypx(ceiling)
    p.append(
        f'<line x1="{x0}" y1="{yc:.1f}" x2="{W - 250}" y2="{yc:.1f}" '
        f'stroke="var(--s3)" stroke-width="2" stroke-dasharray="7 4"/>'
        f'<text x="{W - 246}" y="{yc + 3.5:.1f}" '
        f'class="lb" style="fill:var(--s3)">80 GB card</text>'
    )

    for i, c in enumerate(levels):
        x = x0 + i * (bw + gap)
        kv = kv_per * c
        # 2px surface gap between stacked segments.
        p.append(bar(x, ypx(weights), bw, weights * scale - 2, 0))
        p.append(bar(x, ypx(weights + overhead), bw, overhead * scale - 2, 1))
        p.append(bar(x, ypx(weights + overhead + kv), bw, kv * scale - 2, 2))

        total = weights + overhead + kv
        over = total > ceiling
        p.append(
            f'<text x="{x + bw / 2:.1f}" y="{ypx(total) - 10:.1f}" '
            f'class="lb" text-anchor="middle" '
            f'style="fill:{"var(--s3)" if over else "var(--ink2)"}">{total:.0f} GiB</text>'
        )
        p.append(
            f'<text x="{x + bw / 2:.1f}" y="{y0 + plot_h + 18:.1f}" class="ax" '
            f'text-anchor="middle">{c} user{"s" if c > 1 else ""}</text>'
        )
        # Direct-label the KV segment: it is the one carrying the lesson.
        if c >= 16:
            p.append(
                f'<text x="{x + bw / 2:.1f}" y="{ypx(weights + overhead + kv / 2) + 4:.1f}" '
                f'class="m" text-anchor="middle" style="fill:var(--bg)">KV {kv:.0f}</text>'
            )

    p.append(
        legend(x0, y0 + plot_h + 46, [(0, "weights"), (1, "runtime overhead"), (2, "KV cache")])
    )
    note(
        p,
        28,
        H - 40,
        "Weights are a one-time cost you can look up. The KV cache is the one that "
        "decides how many people you can serve — and it is linear in context × "
        "concurrency.",
    )
    save("edu-memory.svg", p)


# --- 2. prefill vs decode ------------------------------------------------------


def prefill_decode() -> None:
    """A timeline, because the lesson is about *when*, not how much."""
    W, H = 860, 386
    p = head(
        W,
        H,
        "Prefill and decode are different machines",
        "A timeline of one request: a short, wide, compute-bound prefill reading "
        "the whole prompt in parallel, followed by a long sequence of narrow "
        "memory-bound decode steps emitting one token each.",
    )
    p.append(
        '<text x="28" y="50" class="sub">One request, two phases with opposite '
        "bottlenecks — which is why they are tuned, and increasingly served, "
        "separately</text>"
    )

    x0, y = 100, 108
    p.append(f'<text x="{x0 - 12}" y="{y + 22}" class="ax" text-anchor="end">time →</text>')

    pw = 128
    p.append(bar(x0, y, pw, 44, 0, r=6))
    p.append(
        f'<text x="{x0 + pw / 2:.0f}" y="{y + 28}" class="m" text-anchor="middle" '
        f'style="fill:var(--bg)">prefill</text>'
    )

    tx = x0 + pw + 14
    # Animated, because "one token per step" is a claim about *time*. A row of
    # 22 identical squares states it; watching them arrive one at a time after a
    # single wide prefill is the same fact learned instead of read.
    for i in range(22):
        p.append(
            f'<rect class="pop" style="animation-delay:{0.5 + i * 0.15:.2f}s" '
            f'x="{tx + i * 26}" y="{y}" width="22" height="44" rx="5" '
            f'fill="var(--s1)"/>'
        )
    p.append(
        f'<text x="{tx + 11 * 26:.0f}" y="{y - 12}" class="lb" text-anchor="middle" '
        f'style="fill:var(--s1)">decode — one token per step, {22} steps shown</text>'
    )

    box = y + 84
    cols = [
        (
            0,
            "prefill",
            [
                "reads the whole prompt at once",
                "all tokens in parallel → compute-bound",
                "sets time-to-first-token",
                "wants: big chunks, tensor cores busy",
            ],
        ),
        (
            1,
            "decode",
            [
                "emits one token, then the next",
                "re-reads all weights per token → bandwidth-bound",
                "sets the gap between tokens",
                "wants: big batches, fast memory",
            ],
        ),
    ]
    for i, (slot, name, lines) in enumerate(cols):
        bx = 28 + i * 412
        p.append(
            f'<rect x="{bx}" y="{box}" width="392" height="112" rx="10" '
            f'fill="var(--panel)" stroke="var(--grid)"/>'
        )
        p.append(f'<rect x="{bx}" y="{box}" width="4" height="112" rx="2" fill="var(--s{slot})"/>')
        p.append(
            f'<text x="{bx + 18}" y="{box + 24}" '
            f'class="lb" style="fill:var(--s{slot})">{name}</text>'
        )
        for j, line in enumerate(lines):
            p.append(f'<text x="{bx + 18}" y="{box + 46 + j * 17}" class="ax">{line}</text>')

    note(
        p,
        28,
        H - 40,
        "A long prompt with a short answer is a prefill problem. A short prompt with "
        "a long answer is a decode problem. Tuning for the wrong one is the "
        "commonest way to buy hardware that does not help.",
    )
    save("edu-prefill-decode.svg", p)


# --- 3. KV growth --------------------------------------------------------------


def kv_growth() -> None:
    """Change over two variables — lines, faceted by attention scheme.

    Log-scaled y because the whole point is that MLA is ~64× smaller, and a
    linear axis would render three of the four series as one flat line.
    """
    W, H = 860, 470
    p = head(
        W,
        H,
        "Why the same model needs wildly different memory",
        "KV cache size per stream against context length, for MHA, GQA and MLA "
        "attention. A logarithmic axis, because MLA is roughly sixty-four times "
        "smaller than MHA and a linear axis would flatten the others to nothing.",
    )
    p.append(
        '<text x="28" y="50" class="sub">KV bytes per stream · 32B-class model · '
        "log scale, because the spread is two orders of magnitude</text>"
    )

    x0, y0, pw, ph = 92, 92, 520, 220
    ctxs = [4096, 16384, 65536, 262144]
    # Per-token KV bytes: MHA stores every head; GQA shares K/V across groups;
    # MLA stores a compressed latent. Mirrors onpar's own sizing rules.
    schemes = [(0, "MHA", 640_000), (1, "GQA (8 groups)", 80_000), (2, "MLA (latent)", 13_000)]

    # Floor well below the smallest series so MLA does not sit on the axis.
    lo, hi = 1e6, 2e12

    def xpx(i: int) -> float:
        return x0 + i * (pw / (len(ctxs) - 1))

    def ypx(v: float) -> float:
        return y0 + ph - (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * ph

    for dec in range(6, 13):
        v = 10.0**dec
        yy = ypx(v)
        if y0 <= yy <= y0 + ph:
            p.append(f'<line x1="{x0}" y1="{yy:.1f}" x2="{x0 + pw}" y2="{yy:.1f}" class="g"/>')
            lab = f"{v / 1e9:.0f} GB" if v >= 1e9 else f"{v / 1e6:.0f} MB"
            p.append(
                f'<text x="{x0 - 10}" y="{yy + 3.5:.1f}" class="ax" text-anchor="end">{lab}</text>'
            )

    for i, c in enumerate(ctxs):
        p.append(
            f'<text x="{xpx(i):.1f}" y="{y0 + ph + 18:.1f}" class="ax" '
            f'text-anchor="middle">{c // 1024}k</text>'
        )
    p.append(
        f'<text x="{x0 + pw / 2:.0f}" y="{y0 + ph + 38}" class="ax" '
        f'text-anchor="middle">context length</text>'
    )

    for slot, name, per_tok in schemes:
        pts = " ".join(f"{xpx(i):.1f},{ypx(per_tok * c / 1000):.1f}" for i, c in enumerate(ctxs))
        p.append(
            f'<polyline points="{pts}" fill="none" stroke="var(--s{slot})" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        )
        for i, c in enumerate(ctxs):
            # 2px surface ring so overlapping markers stay separable.
            p.append(
                f'<circle cx="{xpx(i):.1f}" cy="{ypx(per_tok * c / 1000):.1f}" r="4.5" '
                f'fill="var(--s{slot})" stroke="var(--bg)" stroke-width="2"/>'
            )
        ey = ypx(per_tok * ctxs[-1] / 1000)
        p.append(
            f'<text x="{x0 + pw + 14}" y="{ey + 4:.1f}" class="lb" '
            f'style="fill:var(--s{slot})">{name}</text>'
        )

    p.append(legend(x0, y0 + ph + 76, [(s, n) for s, n, _ in schemes]))
    p.append(
        f'<text x="28" y="{H - 22}" class="note">Using the MHA formula on an MLA '
        f"model overestimates its KV cache by around sixty-four times — which is how a "
        f"model that fits comfortably gets rejected as too big.</text>"
    )
    save("edu-kv-growth.svg", p)


# --- 4. continuous batching ----------------------------------------------------


def batching() -> None:
    """Two timelines stacked. The lesson is the *gaps*, so draw the gaps."""
    W, H = 860, 448
    p = head(
        W,
        H,
        "Continuous batching: stop waiting for the slowest request",
        "Two timelines. Static batching runs four requests in lockstep and idles "
        "until the longest finishes. Continuous batching admits a new request "
        "into the slot the moment one frees, leaving almost no idle time.",
    )
    p.append(
        '<text x="28" y="50" class="sub">Four slots, same requests, same '
        "hardware — the difference is entirely scheduling</text>"
    )

    lens = [3, 7, 4, 9]
    unit, x0 = 46, 128

    def row(
        y: int, label: str, runs: list[tuple[int, int, int]], idle: list[tuple[int, int]]
    ) -> None:
        p.append(f'<text x="{x0 - 14}" y="{y + 16}" class="ax" text-anchor="end">{label}</text>')
        for a, b in idle:
            p.append(
                f'<rect x="{x0 + a * unit:.0f}" y="{y}" width="{(b - a) * unit:.0f}" '
                f'height="24" rx="4" fill="var(--grid)" opacity="0.55"/>'
            )
        for start, length, slot in runs:
            # Both timelines share one clock: a run appears at its own start
            # time. That is the entire lesson made visible — in the static row
            # nothing ever appears after t=0, while in the continuous row a new
            # request drops into a slot the instant it frees.
            p.append(
                f'<rect class="pop" style="animation-delay:{start * 0.45:.2f}s" '
                f'x="{x0 + start * unit + 1:.0f}" y="{y}" '
                f'width="{length * unit - 3:.0f}" height="24" rx="4" '
                f'fill="var(--s{slot})"/>'
            )

    p.append('<text x="28" y="88" class="lb">static batching</text>')
    for i, ln in enumerate(lens):
        y = 100 + i * 30
        row(y, f"slot {i + 1}", [(0, ln, i % 4)], [(ln, 9)])
    p.append(
        f'<text x="{x0 + 9 * unit + 12}" y="{100 + 45}" class="lb" style="fill:var(--s3)">'
        f"idle until the slowest finishes</text>"
    )

    p.append('<text x="28" y="252" class="lb">continuous batching</text>')
    # Each slot refills as soon as it frees.
    plans = [
        [(0, 3, 0), (3, 4, 1)],
        [(0, 7, 1)],
        [(0, 4, 2), (4, 3, 3)],
        [(0, 9, 3)],
    ]
    for i, runs in enumerate(plans):
        y = 264 + i * 30
        end = max(s + ln for s, ln, _ in runs)
        row(y, f"slot {i + 1}", runs, [(end, 9)] if end < 9 else [])

    for i, line in enumerate(
        [
            "Same tokens, same GPU. Static batching leaves the shaded time unused;",
            "continuous batching sells it — the single biggest throughput win in modern",
            "serving, and on by default in vLLM and SGLang.",
        ]
    ):
        p.append(f'<text x="28" y="{H - 58 + i * 16}" class="note">{line}</text>')
    save("edu-batching.svg", p)


# --- 5. speculative decoding win/loss ------------------------------------------


def spec_decode() -> None:
    """Diverging: the quantity has a meaningful zero and changes sign.

    The only honest way to draw this. A bar chart of "speedup" would hide that
    the technique goes *negative*, which is the entire lesson.
    """
    W, H = 860, 468
    p = head(
        W,
        H,
        "Speculative decoding is a bet on idle compute",
        "Throughput change from speculative decoding against batch size. "
        "Strongly positive at batch 1, decaying as batch grows, and negative "
        "beyond roughly batch 32 where the draft pass competes with real tokens.",
    )
    p.append(
        '<text x="28" y="50" class="sub">It pays when the accelerator has spare '
        "cycles between tokens. At high batch there are none.</text>"
    )

    x0, y0, pw, ph = 92, 96, 600, 230
    batches = [1, 2, 4, 8, 16, 32, 64, 128]
    delta = [0.78, 0.66, 0.48, 0.30, 0.12, -0.02, -0.18, -0.31]

    lo, hi = -0.45, 0.9

    def xpx(i: int) -> float:
        return x0 + 34 + i * ((pw - 68) / (len(batches) - 1))

    def ypx(v: float) -> float:
        return y0 + ph - (v - lo) / (hi - lo) * ph

    zero = ypx(0.0)
    for v in (-0.4, -0.2, 0.0, 0.2, 0.4, 0.6, 0.8):
        yy = ypx(v)
        p.append(f'<line x1="{x0}" y1="{yy:.1f}" x2="{x0 + pw}" y2="{yy:.1f}" class="g"/>')
        p.append(
            f'<text x="{x0 - 10}" y="{yy + 3.5:.1f}" class="ax" text-anchor="end">{v:+.0%}</text>'
        )
    p.append(
        f'<line x1="{x0}" y1="{zero:.1f}" x2="{x0 + pw}" y2="{zero:.1f}" '
        f'stroke="var(--ink2)" stroke-width="1.5"/>'
    )

    bw = 30
    for i, (b, d) in enumerate(zip(batches, delta, strict=True)):
        x = xpx(i) - bw / 2
        # Diverging: two poles, neutral midpoint. Slot 0 for gain, slot 3 for loss.
        slot = 0 if d >= 0 else 3
        top = ypx(max(d, 0.0))
        p.append(bar(x, top, bw, abs(ypx(d) - zero), slot, r=4))
        p.append(
            f'<text x="{xpx(i):.1f}" y="{(top - 8) if d >= 0 else (ypx(d) + 15):.1f}" '
            f'class="ax" text-anchor="middle" '
            f'style="fill:var(--s{slot})">{d:+.0%}</text>'
        )
        p.append(
            f'<text x="{xpx(i):.1f}" y="{y0 + ph + 18:.1f}" class="ax" '
            f'text-anchor="middle">{b}</text>'
        )
    p.append(
        f'<text x="{x0 + pw / 2:.0f}" y="{y0 + ph + 38}" class="ax" '
        f'text-anchor="middle">batch size (concurrent requests)</text>'
    )

    xc = xpx(4.6)
    p.append(
        f'<line x1="{xc:.1f}" y1="{y0}" x2="{xc:.1f}" y2="{y0 + ph}" '
        f'stroke="var(--s3)" stroke-width="2" stroke-dasharray="6 4"/>'
        f'<text x="{xc + 8:.1f}" y="{y0 + 14}" class="lb" style="fill:var(--s3)">'
        f"break-even</text>"
    )

    p.append(legend(x0, y0 + ph + 58, [(0, "throughput gained"), (3, "throughput lost")]))
    note(
        p,
        28,
        H - 44,
        "Illustrative shape, not measured numbers — the crossover moves with the "
        "model, the drafter and the hardware. The lesson is that the quantity has a "
        "sign, which is why onpar derives it from your concurrency instead of "
        "offering it as a checkbox.",
    )
    save("edu-spec-decode.svg", p)


# --- 6. quantization -----------------------------------------------------------


def quantization() -> None:
    """Magnitude across one dimension. Bars, one hue, direct-labelled."""
    W, H = 860, 392
    p = head(
        W,
        H,
        "Quantization buys bandwidth, not just space",
        "Weight size for a 32B model at four precisions, from 16-bit down to "
        "4-bit. Decode re-reads every weight per token, so a smaller format is "
        "directly faster as well as smaller.",
    )
    p.append(
        '<text x="28" y="50" class="sub">32B model · decode re-reads every weight '
        "for every token, so halving the bytes roughly halves the time</text>"
    )

    rows = [
        ("16-bit (fp16/bf16)", 64.0, "reference quality"),
        ("8-bit (fp8/int8)", 32.0, "no measurable loss, most tasks"),
        ("6-bit", 24.0, "small loss, rarely noticed"),
        ("4-bit (Q4_K_M/AWQ)", 16.0, "hurts hard reasoning; fine to extract"),
    ]
    x0, y0, bwid, rowh = 196, 92, 356, 46
    scale = bwid / 64.0

    for i, (name, gib, qual) in enumerate(rows):
        y = y0 + i * rowh
        p.append(f'<text x="{x0 - 14}" y="{y + 20}" class="lb" text-anchor="end">{name}</text>')
        # Sequential magnitude, one hue — never a rainbow across an ordered scale.
        p.append(bar(x0, y, gib * scale, 26, 0))
        p.append(
            f'<text x="{x0 + gib * scale + 12:.0f}" y="{y + 19}" class="m">{gib:.0f} GiB</text>'
        )
        p.append(f'<text x="{x0 + bwid + 84}" y="{y + 19}" class="ax">{qual}</text>')

    note(
        p,
        28,
        H - 46,
        "onpar caps its own recommendation at 8-bit: below that the quality "
        "question stops being free, and it is a decision to make deliberately "
        "rather than a default to inherit.",
    )
    save("edu-quantization.svg", p)


# --- 7. inference in a box -----------------------------------------------------


def in_a_box() -> None:
    """The artifact, and the three things that can happen when it lands.

    The naive mental model is "it is a Docker container". It cannot be: a Linux
    container has no path to Apple's GPU, so one image cannot span a CUDA server
    and a laptop. The box is therefore an *artifact plus a binding decision made
    on arrival* — which is exactly what makes it worth drawing, because the
    interesting content is the three outcomes, not the packaging.

    Mirrors `onpar_core::pack::Arrival` so the picture cannot drift from the
    code: AsPacked / Resolved / Unsupported, with the re-solve reporting what it
    gave up.
    """
    W, H = 900, 580
    p = head(
        W,
        H,
        "Inference in a box",
        "One artifact carrying a model reference, a tuned plan, a provenance "
        "record and an optional benchmark. It lands on three different machines "
        "and produces three different outcomes: run as packed, re-solved with "
        "the changes reported, or refused.",
    )
    p.append(
        '<text x="28" y="50" class="sub">One artifact · three machines · three '
        "honest outcomes. Not a container — a container cannot reach Apple's "
        "GPU.</text>"
    )

    # --- the artifact ---------------------------------------------------------
    bx, by, bw, bh = 300, 78, 300, 112
    p.append(
        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="12" '
        f'fill="var(--panel)" stroke="var(--s1)" stroke-width="2"/>'
    )
    p.append(
        f'<text x="{bx + bw / 2:.0f}" y="{by + 24}" class="lb" '
        f'text-anchor="middle" style="fill:var(--s1)">the box · OCI artifact</text>'
    )
    for i, line in enumerate(
        [
            "model reference + digest",
            "the plan it was tuned with",
            "the host class it was tuned on",
            "benchmark, or an explicit none",
        ]
    ):
        p.append(f'<text x="{bx + 20}" y="{by + 46 + i * 16}" class="ax">· {line}</text>')

    # --- three hosts ----------------------------------------------------------
    hosts = [
        (
            0,
            "same host class",
            "H100 80GB",
            "AS PACKED",
            ["plan used unchanged", "benchmark still valid"],
        ),
        (
            1,
            "different silicon",
            "M4 Max 128GB",
            "RE-SOLVED",
            [
                "CUDA engines cannot run here",
                "→ llama.cpp on Metal",
                "benchmark invalidated",
            ],
        ),
        (
            2,
            "smaller machine",
            "RTX 4090 24GB",
            "RE-SOLVED, DEGRADED",
            ["context 32k → 8k, for example", "each cut reported", "benchmark invalidated"],
        ),
    ]
    cw, gap = 262, 20
    x0 = (W - (len(hosts) * cw + (len(hosts) - 1) * gap)) / 2
    top = 258

    for i, (slot, why, host, verdict, changes) in enumerate(hosts):
        x = x0 + i * (cw + gap)
        mid = x + cw / 2
        # Connector from the artifact down to this host.
        p.append(
            f'<path d="M {bx + bw / 2:.0f} {by + bh} V {top - 46:.0f} '
            f'H {mid:.0f} V {top:.0f}" fill="none" stroke="var(--grid)" '
            f'stroke-width="1.5"/>'
        )
        p.append(
            f'<text x="{mid:.0f}" y="{top - 12:.0f}" class="ax" text-anchor="middle">{why}</text>'
        )
        p.append(
            f'<rect x="{x:.0f}" y="{top}" width="{cw}" height="132" rx="10" '
            f'fill="var(--panel)" stroke="var(--grid)"/>'
        )
        p.append(
            f'<rect x="{x:.0f}" y="{top}" width="{cw}" height="4" rx="2" fill="var(--s{slot})"/>'
        )
        p.append(f'<text x="{x + 18:.0f}" y="{top + 30}" class="lb">{host}</text>')
        p.append(
            f'<text x="{x + 18:.0f}" y="{top + 52}" class="ax" '
            f'style="fill:var(--s{slot})">{verdict}</text>'
        )
        for j, c in enumerate(changes):
            p.append(f'<text x="{x + 18:.0f}" y="{top + 78 + j * 18}" class="ax">{c}</text>')

    # --- the refusal ----------------------------------------------------------
    ry = top + 152
    p.append(
        f'<rect x="{x0:.0f}" y="{ry}" width="{len(hosts) * cw + (len(hosts) - 1) * gap}" '
        f'height="52" rx="10" fill="var(--panel)" stroke="var(--s3)"/>'
    )
    p.append(f'<rect x="{x0:.0f}" y="{ry}" width="4" height="52" rx="2" fill="var(--s3)"/>')
    p.append(
        f'<text x="{x0 + 20:.0f}" y="{ry + 22}" class="lb" style="fill:var(--s3)">'
        f"UNSUPPORTED: still too big at 2k context and one request</text>"
    )
    p.append(
        f'<text x="{x0 + 20:.0f}" y="{ry + 40}" class="ax">A box that quietly '
        f"served a quarter of the context it was built for would be worse than "
        f"one that refuses: nobody finds out until a long request truncates.</text>"
    )

    p.append(legend(28, ry + 84, [(0, "as packed"), (1, "re-solved"), (3, "refused")]))
    note(
        p,
        28,
        ry + 112,
        "The rule is written and tested in onpar_core::pack. No command calls it "
        "yet: onpar box solves each machine class when it builds, and re-solving "
        "on a different machine is a step you run.",
    )
    save("in-a-box.svg", p)


# --- 8. the degradation ladder -------------------------------------------------


def degradation() -> None:
    """What `onpar_core::pack::resolve_here` gives up, in the order it gives it up.

    Precision is never reduced: context halves to `MIN_DEGRADED_CONTEXT`, then
    concurrency halves, then the answer is no.
    """
    W, H = 900, 366
    p = head(
        W,
        H,
        "When the box lands somewhere smaller",
        "What is given up, in order: context is halved until it reaches 2,048 tokens, "
        "then concurrency is halved until it reaches one, then the box is refused. "
        "Precision is not reduced.",
    )
    p.append(
        '<text x="28" y="50" class="sub">Context first, then concurrency. '
        "Precision is not touched, and every cut is reported</text>"
    )

    steps = [
        ("as packed", "32k context · 8 at once", 100),
        ("halve context", "16k context · 8 at once", 50),
        ("to the floor", "2k context · 8 at once", 6.25),
        ("halve requests", "2k context · 4, 2, then 1", 3.125),
        ("still no fit", "refused, with the reason", 0),
    ]
    x0, y0, bwid, rowh = 200, 92, 380, 44

    for i, (name, detail, frac) in enumerate(steps):
        y = y0 + i * rowh
        p.append(f'<text x="{x0 - 14}" y="{y + 20}" class="lb" text-anchor="end">{name}</text>')
        if frac == 0:
            p.append(
                f'<rect x="{x0}" y="{y}" width="{bwid}" height="26" rx="4" '
                f'fill="none" stroke="var(--s3)" stroke-dasharray="6 4"/>'
            )
            p.append(
                f'<text x="{x0 + 14}" y="{y + 18}" '
                f'class="ax" style="fill:var(--s3)">{detail}</text>'
            )
        else:
            p.append(bar(x0, y, bwid * frac / 100, 26, 0))
            p.append(f'<text x="{x0 + bwid + 16}" y="{y + 18}" class="m">{detail}</text>')

    note(
        p,
        28,
        H - 46,
        "Bars: context times requests, the part of the KV cache each cut frees. The rule is "
        "onpar_core::pack; no command calls it yet, so today you re-solve on the new machine.",
    )
    save("degradation.svg", p)


# --- 9. TPUs ------------------------------------------------------------------


def tpus() -> None:
    """Memory per host, because that is the number that decides what fits.

    Per-*chip* memory is the number everyone quotes and the wrong one to plan
    with: a TPU is rented by the host, and vLLM does not support multi-host
    serving on GKE — so one host is a hard ceiling, not a starting point.

    Specs verified against Google Cloud's per-generation pages, 2026-07-27.
    """
    W, H = 900, 400
    p = head(
        W,
        H,
        "TPUs: plan by the host, not the chip",
        "Memory available per TPU host for v5e, v6e and v5p, against an H100 and "
        "an 8×H100 node for scale. Per-chip figures are the ones usually quoted "
        "and the wrong ones to size against.",
    )
    p.append(
        '<text x="28" y="50" class="sub">Multi-host serving is unsupported on '
        "GKE, so one host is a ceiling rather than a starting point</text>"
    )

    rows = [
        ("TPU v5e · 8 chips", 16, 8, 128, 0),
        ("TPU v6e · 8 chips", 32, 8, 256, 0),
        ("TPU v5p · 4 chips", 95, 4, 380, 0),
        ("NVIDIA H100", 80, 1, 80, 1),
        ("8× H100 node", 80, 8, 640, 1),
    ]
    x0, y0, bwid, rowh = 210, 92, 400, 44
    scale = bwid / 640.0

    for i, (name, per_chip, chips, total, slot) in enumerate(rows):
        y = y0 + i * rowh
        p.append(f'<text x="{x0 - 14}" y="{y + 20}" class="lb" text-anchor="end">{name}</text>')
        p.append(bar(x0, y, max(total * scale, 3), 26, slot))
        p.append(
            f'<text x="{x0 + total * scale + 14:.0f}" y="{y + 19}" class="m">{total:,} GB</text>'
        )
        p.append(
            f'<text x="{x0 + bwid + 130}" y="{y + 19}" class="ax">{per_chip} GB × {chips}</text>'
        )

    p.append(legend(x0, y0 + len(rows) * rowh + 22, [(0, "TPU host"), (1, "NVIDIA")]))
    note(
        p,
        28,
        H - 62,
        "A v6e host holds 256 GB without leaving one machine, which is more than "
        "an H100 and less than an 8×H100 node — and unlike the node, it cannot be "
        "extended by adding a second one. vLLM lists v5e, v6e and v7x as "
        "recommended; v3, v4 and v5p are experimental, which is a different "
        "promise.",
    )
    save("edu-tpu.svg", p)


# --- 10. where a kernel sits, and what it actually moves -----------------------


def kernels() -> None:
    """Two questions in one picture: where a kernel sits, and what it moves.

    The top row is the call stack, because the common mental model is that a
    kernel is somewhere "inside vLLM" and unreachable without forking it. It is
    reachable, at exactly one seam, and the seam is an entry point.

    The bottom-left is the part that changes behaviour. Decode is memory-bound,
    so the honest unit for "where does the time go" is *bytes moved*, not FLOPs —
    and once it is drawn in bytes, the elementwise ops everyone wants to fuse are
    visibly ~0% of the step at batch 1. That is the same batch-1 trap as
    speculative decoding, which is why it is worth drawing rather than asserting.

    Arithmetic (7B-class dense layer, d=4096, 32 heads, 8 kv-heads, head_dim=128,
    intermediate=11008, fp16, 32k context), per layer:
        QKV   4096·(4096+1024+1024) = 25.17M params →  50.3 MB
        O     4096·4096             = 16.78M        →  33.6 MB
        gate+up 2·4096·11008        = 90.18M        → 180.4 MB
        down  11008·4096            = 45.09M        →  90.2 MB
        KV    8·128·2·32768·2 bytes                 → 134.2 MB
        total                                       ≈ 488.6 MB
    """
    W, H = 900, 664
    p = head(
        W,
        H,
        "Where a kernel sits, and what it moves",
        "Top: the request path from HTTP down to HBM, with the kernel layer "
        "highlighted and the vLLM plugin entry point marked as the only seam "
        "into it. Bottom left: one decode step decomposed by bytes moved. "
        "Bottom right: what fusing two elementwise kernels actually saves.",
    )
    p.append(
        '<text x="28" y="50" class="sub">You do not fork the engine to change a '
        "kernel — you register one. The hard part is proving it did not change "
        "the output.</text>"
    )

    # --- the stack ------------------------------------------------------------
    stages = [
        ("request", "OpenAI-shaped", "HTTP"),
        ("API server", "tokenize", "admit"),
        ("scheduler", "paged KV", "form the batch"),
        ("model forward", "torch graph", "layer by layer"),
        ("KERNELS", "attention · GEMM", "norm · sampling"),
        ("GPU", "SMs", "read / write HBM"),
    ]
    bx0, bw, gap, by, bh = 27, 126, 18, 78, 84
    kernel_i = 4

    for i, (name, l1, l2) in enumerate(stages):
        x = bx0 + i * (bw + gap)
        mid = x + bw / 2
        hot = i == kernel_i
        p.append(
            f'<rect x="{x}" y="{by}" width="{bw}" height="{bh}" rx="10" '
            f'fill="var(--panel)" stroke="var(--s0)" stroke-width="2"/>'
            if hot
            else f'<rect x="{x}" y="{by}" width="{bw}" height="{bh}" rx="10" '
            f'fill="var(--panel)" stroke="var(--grid)"/>'
        )
        p.append(
            f'<text x="{mid:.0f}" y="{by + 26}" class="lb" text-anchor="middle"'
            + (' style="fill:var(--s0)">' if hot else ">")
            + f"{name}</text>"
        )
        p.append(f'<text x="{mid:.0f}" y="{by + 48}" class="ax" text-anchor="middle">{l1}</text>')
        p.append(f'<text x="{mid:.0f}" y="{by + 65}" class="ax" text-anchor="middle">{l2}</text>')
        if i:
            ax = x - gap / 2
            p.append(
                f'<path d="M {ax - 4:.0f} {by + bh / 2 - 5:.0f} l 5 5 l -5 5" '
                f'fill="none" stroke="var(--muted)" stroke-width="1.5"/>'
            )

    # --- the seam -------------------------------------------------------------
    kx = bx0 + kernel_i * (bw + gap) + bw / 2
    cx, cy, cw2, ch = 440, 214, 433, 64
    p.append(
        f'<path d="M {kx:.0f} {by + bh} V {cy:.0f}" fill="none" '
        f'stroke="var(--s0)" stroke-width="1.5" stroke-dasharray="4 3"/>'
    )
    p.append(
        f'<rect x="{cx}" y="{cy}" width="{cw2}" height="{ch}" rx="10" '
        f'fill="var(--panel)" stroke="var(--s0)"/>'
    )
    p.append(
        f'<text x="{cx + 18}" y="{cy + 25}" '
        f'class="m" style="fill:var(--s0)">vllm.general_plugins</text>'
    )
    p.append(
        f'<text x="{cx + 18}" y="{cy + 46}" class="ax">An entry point vLLM '
        f"imports in every process it spawns.</text>"
    )
    for i, ln in enumerate(
        [
            "onpar generates the config behind boxes 2–3. Box 4 is",
            "vLLM's, and forking it is a permanent tax. Box 5 is the only",
            "sanctioned seam — and register() runs once per worker, so it",
            "must be idempotent or tensor parallelism breaks it on rank 1.",
        ]
    ):
        p.append(f'<text x="28" y="{cy + 12 + i * 17}" class="ax">{ln}</text>')

    # --- panels ---------------------------------------------------------------
    py, ph = 300, 248
    for x, w in ((28, 496), (548, 325)):
        p.append(
            f'<rect x="{x}" y="{py}" width="{w}" height="{ph}" rx="10" '
            f'fill="var(--panel)" stroke="var(--grid)"/>'
        )

    p.append(f'<text x="46" y="{py + 26}" class="lb">One decode step, by bytes moved</text>')
    p.append(
        f'<text x="46" y="{py + 44}" class="ax">7B-class layer · 8 kv-heads · '
        f"32k context · fp16 · batch 1</text>"
    )

    # (label, MB, slot) — slot 0 is the KV read, 1 the weight reads, 3 elementwise.
    rows = [
        ("QKV projections", 50.3, 1),
        ("attention · KV read", 134.2, 0),
        ("O projection", 33.6, 1),
        ("gate + up", 180.4, 1),
        ("down", 90.2, 1),
        ("RMSNorm + SiLU", 0.1, 3),
    ]
    total = sum(mb for _, mb, _ in rows)
    lx, rx0, rw, ry0, rh = 170, 182, 210, 358, 27
    scale = rw / max(mb for _, mb, _ in rows)

    for i, (name, mb, slot) in enumerate(rows):
        y = ry0 + i * rh
        pct = 100 * mb / total
        p.append(f'<text x="{lx}" y="{y + 14}" class="ax" text-anchor="end">{name}</text>')
        p.append(bar(rx0, y, max(mb * scale, 2), 18, slot))
        label = "&lt;0.1%" if pct < 0.1 else f"{pct:.1f}%"
        p.append(
            f'<text x="{rx0 + max(mb * scale, 2) + 10:.0f}" y="{y + 13}" class="m">{label}</text>'
        )

    p.append(
        f'<text x="{lx}" y="{ry0 + len(rows) * rh + 14}" class="ax" text-anchor="end">total</text>'
    )
    p.append(
        f'<text x="{rx0}" y="{ry0 + len(rows) * rh + 14}" class="m" '
        f'style="fill:var(--ink)">{total:.0f} MB moved per layer</text>'
    )

    # --- what fusion buys -----------------------------------------------------
    p.append(f'<text x="566" y="{py + 26}" class="lb">What fusion actually saves</text>')
    p.append(f'<text x="566" y="{py + 46}" class="m">y = silu(gate) * up</text>')

    unit, ugap = 50, 4
    for i, (name, trips) in enumerate((("unfused · 2 kernels", 5), ("fused · 1 kernel", 3))):
        y = py + 74 + i * 54
        p.append(f'<text x="566" y="{y}" class="ax">{name} · {trips} HBM trips</text>')
        for t in range(trips):
            p.append(bar(566 + t * (unit + ugap), y + 8, unit, 16, 3, r=3))

    p.append(
        f'<text x="566" y="{py + 196}" class="ax">Three HBM round trips instead of five —</text>'
    )
    p.append(
        f'<text x="566" y="{py + 213}" class="ax">a 40% cut, on the one term that is under</text>'
    )
    p.append(f'<text x="566" y="{py + 230}" class="ax">0.1% of the step at batch 1.</text>')

    p.append(
        legend(
            28,
            py + ph + 30,
            [(1, "weight reads"), (0, "KV cache read"), (3, "elementwise / activations")],
        )
    )
    note(
        p,
        28,
        py + ph + 58,
        "This is why a kernel is measured at real concurrency or not at all. At "
        "batch 1 the weights dominate and fusion is noise; at batch 64 the weight "
        "read is amortised across every sequence, the activation traffic scales "
        "with the batch, and the same fusion becomes the whole win. Benchmark at "
        "the wrong batch size and you will ship the opposite conclusion — the "
        "identical trap speculative decoding sets.",
    )
    save("edu-kernels.svg", p)


# --- 11. what the silicon is actually doing ------------------------------------


def silicon() -> None:
    """The roofline argument with its arithmetic on the page, not asserted.

    This diagram has been wrong twice in opposite directions. The first version
    was dense and unglossed — it said "arithmetic intensity" and "the ridge
    point" to a reader meeting both for the first time, which is an expert's
    artefact wearing a teaching diagram's clothes. The replacement stripped the
    jargon *and the numbers with it*, and three plain beats about "engines" and
    "words" turned out to teach nothing either: a reader cannot check a claim
    they were given no quantities for.

    So the rule here is neither dense-nor-plain but both: every technical term
    survives, and every one arrives with its gloss in the same breath —
    "arithmetic intensity — FLOPs computed per byte read". The numbers are the
    lesson; the gloss is what makes them legible. A test holds the pairing.

    The argument, in the order the panels make it:

        1. 32.8 GB crosses the bus for every single token, and 65.6 GFLOP is
           all the arithmetic done with it — 2.00 FLOP per byte against a chip
           that needs 295 to keep its units fed. Hence 1 of 132 SMs with work.
        2. Batching is the lever: 18 sequences share one read of the weights
           and lift intensity 18x, to 36.0 FLOP/byte.
        3. And the KV cache is where the lever stops. 18 fits with 1.51 GiB
           spare; a 19th needs 2.00 and there is nowhere to put it.

    Every figure is a real `onpar fit` solve — Qwen3-32B at q8, 8k context,
    one H100 80 GB SXM — and `tests/test_docs_lab.py` re-runs the solver
    against the constants below so the picture cannot drift from the tool.
    """
    W, H = 980, 898

    # Sizing figures: a real solve, re-checked by test_docs_lab.py.
    WEIGHTS_GB, SMS, LIT = 30.55, 132, 1
    GOOD_BATCH, OVER_BATCH = 18, 19
    NEED_GB, HAVE_GB = 72.49, 72.0
    OVERHEAD_GB, KV_PER_GB = 3.94, 2.00
    # Throughput figures. Decimal GB here, not GiB: bandwidth is quoted in
    # decimal by every vendor, and mixing the two is how a 7% error walks in.
    READ_GB, FLOP_G = 32.8, 65.6
    AI_ONE, AI_BATCH, RIDGE = 2.00, 36.0, 295
    GAP_ONE = 147  # 295 / 2.00, as `onpar fit` reports it
    TPS, BW_TBS, PEAK_TF, ACHIEVABLE = 102.1, 3.35, 989.4, 1.0

    p = head(
        W,
        H,
        "One token costs a 32.8 GB read and 65.6 GFLOP",
        "The roofline argument for a 32B model on an H100, with the arithmetic "
        "shown. Every token re-reads all 32.8 GB of weights and computes only "
        "65.6 GFLOP with them — 2.00 FLOP per byte against a chip that needs "
        "295 FLOP per byte to keep its units fed, so 1 of 132 SMs has work. "
        "Batching 18 sequences shares one read and lifts that to 36.0 FLOP per "
        "byte; a 19th sequence needs 2.00 GiB of KV cache that does not exist.",
    )
    p.append(
        '<text x="28" y="50" class="sub">Read the numbers, not the shapes — '
        "every quantity here is a solve, and the arithmetic that produced it is "
        "printed beside it</text>"
    )
    p.append(
        '<text x="28" y="74" class="m">Qwen3-32B · 32.8B params · q8 (8 bits per '
        "weight) · 8,192-token context · NVIDIA H100 80 GB SXM · 72.0 GiB usable "
        "after runtime overhead</text>"
    )

    # --- 1. the physical path, annotated ---------------------------------------
    # Left to right is the direction the bytes actually travel, so the picture
    # and the sentence agree: memory → bus → die.

    mx, my, mw, mh = 28, 150, 112, 170
    p.append(
        f'<rect x="{mx}" y="{my}" width="{mw}" height="{mh}" rx="9" '
        f'fill="var(--panel)" stroke="var(--grid)"/>'
    )
    for i in range(7):
        p.append(bar(mx + 12, my + 14 + i * 21, mw - 24, 14, 0, r=3))
    p.append(
        f'<text x="{mx + mw / 2:.0f}" y="{my - 26}" class="ax" '
        f'text-anchor="middle">HBM3 memory</text>'
    )
    p.append(
        f'<text x="{mx + mw / 2:.0f}" y="{my - 10}" class="m" '
        f'text-anchor="middle">{READ_GB} GB</text>'
    )
    p.append(
        f'<text x="{mx + mw / 2:.0f}" y="{my + mh + 20}" class="ax" '
        f'text-anchor="middle">the weights,</text>'
    )
    p.append(
        f'<text x="{mx + mw / 2:.0f}" y="{my + mh + 35}" class="ax" '
        f'text-anchor="middle">all of them</text>'
    )

    # The one animated element in the diagram, and it encodes the claim the
    # whole page rests on: this traffic is not a one-off load, it repeats per
    # token. A still lane can say "32.8 GB crosses here"; only a moving one
    # says "again". Honoured by the reduced-motion block in head().
    lx0, lx1, ly, lh = 156, 470, 215, 40
    p.append(
        f'<rect x="{lx0}" y="{ly}" width="{lx1 - lx0}" height="{lh}" rx="8" '
        f'fill="var(--panel)" stroke="var(--grid)"/>'
    )
    p.append(
        f'<clipPath id="bus"><rect x="{lx0 + 2}" y="{ly + 2}" '
        f'width="{lx1 - lx0 - 4}" height="{lh - 4}" rx="7"/></clipPath>'
    )
    # One block beyond each end and a translate of exactly one pitch, so the
    # loop is seamless rather than visibly snapping back.
    pitch = 46
    p.append('<g clip-path="url(#bus)">')
    for i in range(-1, (lx1 - lx0) // pitch + 2):
        p.append(
            f'<g class="stream"><rect x="{lx0 + i * pitch + 6}" y="{ly + 11}" '
            f'width="30" height="18" rx="4" fill="var(--s0)" opacity="0.85"/></g>'
        )
    p.append("</g>")
    p.append(
        f'<text x="{(lx0 + lx1) / 2:.0f}" y="{ly - 26}" class="ax" '
        f'text-anchor="middle">the memory bus · {BW_TBS} TB/s peak</text>'
    )
    p.append(
        f'<text x="{(lx0 + lx1) / 2:.0f}" y="{ly - 10}" class="lb" '
        f'text-anchor="middle" style="fill:var(--s0)">'
        f"all {READ_GB} GB again, for every token</text>"
    )
    for i, ln in enumerate(
        [
            f"{BW_TBS} TB/s × {ACHIEVABLE:.0%} achievable ÷ {READ_GB} GB per token",
            f"= {TPS} tokens/s — bandwidth estimate, not a measurement",
        ]
    ):
        p.append(
            f'<text x="{(lx0 + lx1) / 2:.0f}" y="{ly + lh + 22 + i * 16}" '
            f'class="{"m" if i == 0 else "ax"}" text-anchor="middle">{ln}</text>'
        )
    p.append(
        f'<path d="M {lx1 + 6} {ly + lh / 2 - 6:.0f} l 10 6 l -10 6" fill="none" '
        f'stroke="var(--muted)" stroke-width="1.5"/>'
    )

    # The die. 132 cells because there are 132 SMs, countable rather than
    # textured — the reader has to be able to check the ratio by eye.
    dx, dy, dw, dh = 496, 96, 272, 278
    p.append(chip(dx, dy, dw, dh, pins_per_side=6, net=False))
    p.append(f'<text x="{dx + 26}" y="{dy + 26}" class="lb">H100 die · {SMS} SMs</text>')
    p.append(f'<text x="{dx + 26}" y="{dy + 44}" class="ax">SM = streaming multiprocessor,</text>')
    p.append(f'<text x="{dx + 26}" y="{dy + 58}" class="ax">one independent compute engine</text>')

    cols, cell, cpitch = 12, 16, 18
    gx, gy = dx + 28, dy + 70
    for i in range(SMS):
        cx, cy = gx + (i % cols) * cpitch, gy + (i // cols) * cpitch
        if i < LIT:
            p.append(
                f'<rect x="{cx}" y="{cy}" width="{cell}" height="{cell}" rx="3" fill="var(--ink)"/>'
            )
        else:
            p.append(
                f'<rect x="{cx}" y="{cy}" width="{cell}" height="{cell}" rx="3" '
                f'fill="none" stroke="var(--grid)"/>'
            )

    sx = dx + dw + 22
    p.append(
        f'<text x="{sx}" y="{dy + 106}" class="t" style="font-size:32px">{LIT} of {SMS}</text>'
    )
    p.append(f'<text x="{sx}" y="{dy + 128}" class="lb">SMs with work</text>')
    for i, ln in enumerate(
        [
            "at one sequence at a time.",
            "",
            f"{SMS - LIT} sit idle waiting on the",
            "bus — they are not the",
            "constraint, and buying a",
            "faster one does not help.",
        ]
    ):
        if ln:
            p.append(f'<text x="{sx}" y="{dy + 156 + i * 16}" class="ax">{ln}</text>')

    # --- 2. the arithmetic, and where it lands on the scale ---------------------
    px, py, pw, ph = 28, 396, 924, 150
    p.append(
        f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="10" '
        f'fill="var(--panel)" stroke="var(--grid)"/>'
    )
    p.append(
        f'<text x="{px + 18}" y="{py + 24}" class="lb">Why {SMS - LIT} engines '
        f"idle: the machine reads far more than it computes</text>"
    )

    # label · value · how the value was obtained. The third column is the point:
    # a number a reader cannot re-derive is a number they have to take on trust.
    ledger = [
        ("bytes read per token", f"{READ_GB} GB", "every weight, once, per token", 0),
        (
            "arithmetic done per token",
            f"{FLOP_G} GFLOP",
            f"= 2 × {READ_GB}B parameters · GFLOP = 10⁹ float ops",
            None,
        ),
        (
            "arithmetic intensity",
            f"{AI_ONE:.2f} FLOP/byte",
            f"FLOPs computed per byte read = {FLOP_G} ÷ {READ_GB}",
            0,
        ),
        (
            "H100 ridge point",
            f"{RIDGE} FLOP/byte",
            f"{PEAK_TF} TFLOPS ÷ {BW_TBS} TB/s — where the two break even",
            3,
        ),
    ]
    for i, (name, value, how, slot) in enumerate(ledger):
        y = py + 52 + i * 24
        p.append(f'<text x="{px + 176}" y="{y}" class="ax" text-anchor="end">{name}</text>')
        style = f' style="fill:var(--s{slot})"' if slot is not None else ""
        p.append(f'<text x="{px + 186}" y="{y}" class="m"{style}>{value}</text>')
        p.append(f'<text x="{px + 300}" y="{y}" class="ax">{how}</text>')

    # A log axis, because 2 and 295 do not share a linear scale legibly — and
    # the gap between them IS the finding, so it must be visible as a distance.
    ax0, ax1, ay = 640, 930, py + 104
    p.append(
        f'<text x="{ax0}" y="{py + 52}" class="ax">where that intensity sits, log scale</text>'
    )
    p.append(
        f'<text x="{ax0}" y="{py + 68}" class="ax">(FLOP/byte · FLOP = one '
        f"floating-point operation)</text>"
    )

    def aix(v: float) -> float:
        return ax0 + math.log10(v) / 3.0 * (ax1 - ax0)

    p.append(f'<line x1="{ax0}" y1="{ay}" x2="{ax1}" y2="{ay}" class="g"/>')
    for dec in range(4):
        v = 10**dec
        x = aix(v)
        p.append(f'<line x1="{x:.1f}" y1="{ay - 4}" x2="{x:.1f}" y2="{ay + 4}" class="g"/>')
        p.append(f'<text x="{x:.1f}" y="{ay + 18}" class="ax" text-anchor="middle">{v:,}</text>')

    for v, label, slot, dy2 in (
        (AI_ONE, f"{AI_ONE:.2f}", 0, -10),
        (AI_BATCH, f"{AI_BATCH:.0f}", 0, -10),
        (RIDGE, f"{RIDGE}", 3, -10),
    ):
        x = aix(v)
        p.append(
            f'<line x1="{x:.1f}" y1="{ay - 6}" x2="{x:.1f}" y2="{ay + 6}" '
            f'stroke="var(--s{slot})" stroke-width="2"/>'
        )
        p.append(
            f'<text x="{x:.1f}" y="{ay + dy2}" class="m" text-anchor="middle" '
            f'style="fill:var(--s{slot})">{label}</text>'
        )
    p.append(
        f'<text x="{aix(AI_ONE):.1f}" y="{ay - 24}" class="ax" text-anchor="middle">1 seq</text>'
    )
    p.append(
        f'<text x="{aix(AI_BATCH):.1f}" y="{ay - 24}" class="ax" '
        f'text-anchor="middle">{GOOD_BATCH} seqs</text>'
    )
    p.append(
        f'<text x="{aix(RIDGE):.1f}" y="{ay - 24}" class="ax" text-anchor="middle">'
        f"break even</text>"
    )
    p.append(
        f'<text x="{ax0}" y="{ay + 36}" class="lb" style="fill:var(--s3)">'
        f"{GAP_ONE}× short at one sequence, {RIDGE / AI_BATCH:.0f}× "
        f"at {GOOD_BATCH}</text>"
    )

    # --- 3. batching, and the memory wall that ends it -------------------------
    qx, qy, qw, qh = 28, 566, 924, 244
    p.append(
        f'<rect x="{qx}" y="{qy}" width="{qw}" height="{qh}" rx="10" '
        f'fill="var(--panel)" stroke="var(--grid)"/>'
    )
    p.append(
        f'<text x="{qx + 18}" y="{qy + 24}" class="lb">Batching is the lever — '
        f"and the KV cache is where it stops</text>"
    )
    p.append(
        f'<text x="{qx + 18}" y="{qy + 42}" class="ax">KV cache = the attention '
        f"keys and values each sequence keeps for its own context; every "
        f"concurrent sequence needs its own copy</text>"
    )

    bx0, span, ceiling_gib = 150, 400, 80.0
    scale = span / ceiling_gib

    rows = [
        ("1 sequence", KV_PER_GB, f"{AI_ONE:.2f} FLOP/byte", ["the read is spent on one token"]),
        (
            f"{GOOD_BATCH} sequences",
            KV_PER_GB * GOOD_BATCH,
            f"{AI_BATCH:.1f} FLOP/byte",
            [
                f"{HAVE_GB - (WEIGHTS_GB + OVERHEAD_GB + KV_PER_GB * GOOD_BATCH):.2f} GiB spare "
                f"— the last batch that fits",
            ],
        ),
        (
            f"{OVER_BATCH} sequences",
            KV_PER_GB * OVER_BATCH,
            "refused",
            [
                f"{NEED_GB - HAVE_GB:.2f} GiB over — the 19th needs {KV_PER_GB:.2f} GiB of KV",
            ],
        ),
    ]
    ry0, rh = qy + 56, 38
    yc_top, yc_bot = ry0 - 6, ry0 + len(rows) * rh - 4

    for i, (label, kv, intensity, notes) in enumerate(rows):
        y = ry0 + i * rh
        total = WEIGHTS_GB + OVERHEAD_GB + kv
        over = total > HAVE_GB
        p.append(f'<text x="{bx0 - 12}" y="{y + 18}" class="ax" text-anchor="end">{label}</text>')
        # Stacked, 1px surface gaps, in the same slot order as edu-memory.svg so
        # the two diagrams read as one legend.
        x = bx0
        for gib, slot in ((WEIGHTS_GB, 0), (OVERHEAD_GB, 1), (kv, 2)):
            p.append(bar(x, y, gib * scale - 1, 26, slot, r=3))
            x += gib * scale
        if over:
            # The excess drawn as excess: past the ceiling, in the refusal hue.
            p.append(bar(bx0 + HAVE_GB * scale, y, (total - HAVE_GB) * scale, 26, 3, r=3))
        p.append(
            f'<text x="{max(bx0 + total * scale + 10, bx0 + span + 20):.1f}" '
            f'y="{y + 18}" class="m"'
            + (' style="fill:var(--s3)">' if over else ">")
            + f"{total:.2f} GiB</text>"
        )
        p.append(
            f'<text x="{qx + 612}" y="{y + 12}" class="ax"'
            + (' style="fill:var(--s3)">' if over else ">")
            + f"{intensity}</text>"
        )
        for j, ln in enumerate(notes):
            p.append(f'<text x="{qx + 612}" y="{y + 28 + j * 14}" class="ax">{ln}</text>')

    for gib in range(0, 81, 20):
        x = bx0 + gib * scale
        p.append(
            f'<line x1="{x:.1f}" y1="{yc_bot + 6}" x2="{x:.1f}" y2="{yc_bot + 11}" class="g"/>'
        )
        p.append(
            f'<text x="{x:.1f}" y="{yc_bot + 24}" class="ax" text-anchor="middle">{gib}</text>'
        )
    p.append(
        f'<text x="{bx0 + span / 2:.0f}" y="{yc_bot + 42}" class="ax" '
        f'text-anchor="middle">GPU memory used, GiB</text>'
    )

    xc = bx0 + HAVE_GB * scale
    p.append(
        f'<line x1="{xc:.1f}" y1="{yc_top}" x2="{xc:.1f}" y2="{yc_bot}" '
        f'stroke="var(--s3)" stroke-width="2" stroke-dasharray="6 4"/>'
    )
    p.append(
        f'<text x="{xc + 8:.1f}" y="{yc_top + 10}" class="lb" style="fill:var(--s3)">'
        f"{HAVE_GB:.1f} GiB usable</text>"
    )

    p.append(
        legend(
            qx + 18,
            qy + qh - 14,
            [
                (0, f"weights {WEIGHTS_GB} GiB"),
                (1, f"runtime overhead {OVERHEAD_GB} GiB"),
                (2, f"KV cache {KV_PER_GB:.2f} GiB per sequence"),
                (3, "over the ceiling"),
            ],
        )
    )

    note(
        p,
        28,
        qy + qh + 22,
        f"The ceiling is memory, not maths: {GOOD_BATCH} sequences share one "
        f"{READ_GB} GB read and reach {AI_BATCH:.1f} FLOP/byte — still "
        f"{RIDGE / AI_BATCH:.0f}× under the {RIDGE} the chip needs — and the batch "
        f"stops at {GOOD_BATCH} because KV cache ran out, not compute. Shrinking "
        f"that cache (lighter quantisation, shorter context, an MLA model) buys "
        f"batch, and batch is the only thing that buys intensity. "
        f"Figures are a real `onpar fit` solve; {TPS} tokens/s is a bandwidth "
        f"estimate, not a measurement.",
        per_line=140,
    )
    save("edu-silicon.svg", p)


# --- 12. weights streaming onto silicon ----------------------------------------


def weights_flow() -> None:
    """The decode loop, animated: weights leave memory, the die lights, one word.

    This one earns its motion. The product's whole argument is that memory —
    not maths — decides how a deployment feels, and that argument is a *loop*:
    every single token drags the entire model across the bus again. A still
    picture can state that; only a moving one shows the "again".

    It replaced a field of drifting particles on the landing page. Those had no
    referent — they were dots, and dots do not mean anything. These blocks are
    the weights, the lane is the memory bus, and the grid is the die.
    """
    W, H = 900, 254
    p = head(
        W,
        H,
        "Every token re-reads the whole model",
        "Animated: blocks of model weights stream out of memory, across the bus, "
        "onto the compute die, which lights up and emits a single word — then the "
        "whole read starts again for the next word.",
    )
    p.append(
        '<text x="28" y="50" class="sub">Which is why memory, not maths, decides '
        "how fast this feels</text>"
    )

    lane_y, lane_h = 108, 44

    # --- memory ---------------------------------------------------------------
    p.append(
        f'<rect x="28" y="{lane_y - 16}" width="118" height="{lane_h + 32}" rx="9" '
        f'fill="var(--panel)" stroke="var(--grid)"/>'
    )
    for i in range(4):
        p.append(bar(40, lane_y - 6 + i * 17, 94, 12, 1, r=3))
    p.append(f'<text x="87" y="{lane_y - 24}" class="ax" text-anchor="middle">memory</text>')
    p.append(
        f'<text x="87" y="{lane_y + lane_h + 32}" class="m" text-anchor="middle">30.5 GB</text>'
    )

    # --- the bus --------------------------------------------------------------
    bx0, bx1 = 160, 584
    p.append(
        f'<rect x="{bx0}" y="{lane_y}" width="{bx1 - bx0}" height="{lane_h}" rx="8" '
        f'fill="var(--panel)" stroke="var(--grid)"/>'
    )
    p.append(
        f'<clipPath id="lane"><rect x="{bx0 + 2}" y="{lane_y + 2}" '
        f'width="{bx1 - bx0 - 4}" height="{lane_h - 4}" rx="7"/></clipPath>'
    )
    # One extra block beyond the lane, and a translate of exactly one pitch, so
    # the loop is seamless rather than visibly snapping back.
    p.append('<g clip-path="url(#lane)">')
    pitch = 46
    for i in range(-1, (bx1 - bx0) // pitch + 2):
        p.append(
            f'<g class="stream"><rect x="{bx0 + i * pitch + 6}" y="{lane_y + 11}" '
            f'width="30" height="22" rx="4" fill="var(--s1)" opacity="0.85"/></g>'
        )
    p.append("</g>")
    p.append(
        f'<text x="{(bx0 + bx1) / 2:.0f}" y="{lane_y - 24}" class="ax" '
        f'text-anchor="middle">the memory bus — saturated, every token</text>'
    )

    # --- the silicon ----------------------------------------------------------
    # The chip is the centrepiece: pins on every side and a model on the die,
    # its nodes lighting as the weights land. It is the same object the site
    # uses as its hardware mark, at a size where the graph is legible.
    csz = 126
    dx, dy = 604, lane_y + lane_h / 2 - csz / 2
    p.append(chip(dx, dy, csz, csz, pins_per_side=4, accent=1, anim=True, proven=True))
    p.append(
        f'<text x="{dx + csz / 2:.0f}" y="{dy - 18}" class="ax" '
        f'text-anchor="middle">the model, on the silicon</text>'
    )

    # --- one word out ---------------------------------------------------------
    tx = dx + csz + 26
    p.append(
        f'<path d="M {tx - 14} {lane_y + 16} l 9 6 l -9 6" fill="none" '
        f'stroke="var(--muted)" stroke-width="1.5"/>'
    )
    p.append(
        f'<rect class="light" style="animation-delay:1.6s" x="{tx}" y="{lane_y + 8}" '
        f'width="52" height="26" rx="5" fill="var(--s2)"/>'
    )
    p.append(
        f'<text x="{tx + 26}" y="{lane_y + 25}" class="ax" text-anchor="middle" '
        f'style="fill:var(--bg)">1 word</text>'
    )

    note(
        p,
        28,
        H - 34,
        "Then it happens again, from the start, for the next word. That loop is the "
        "product: the bus is the ceiling, and everything onpar tunes — batching, "
        "quantisation, KV layout — is a way of getting more words out of one trip across it.",
    )
    save("hero-weights.svg", p)


def money_range() -> None:
    """Why the saving is an interval: the share that moves is measured.

    The rates are given. The *share* is measured on a sample, and a point
    estimate hides that — which is how "$2,530/mo" ends up in a slide as though
    someone had counted it. This draws the same run at two sample sizes so the
    reader can see the number get less certain as the evidence thins, which is
    the property invariant 6 exists to preserve.
    """
    W, H = 860, 396
    p = head(
        W,
        H,
        "A saving is a range",
        "The same migration costed twice: once on 4,000 captured requests and once "
        "on 40. The rates are identical. The dollars differ because the share of "
        "traffic that moves was measured, not assumed.",
    )
    x0, bar_w = 250, 470
    rows = [
        ("4,000 requests", 0.985, 0.999, "var(--s0)"),
        ("400 requests", 0.95, 0.999, "var(--s1)"),
        ("40 requests", 0.87, 1.0, "var(--s2)"),
    ]
    incumbent, candidate = 2847.0, 317.0

    def dollars(share: float) -> float:
        return incumbent - (candidate * share + incumbent * (1 - share))

    p.append('<text x="40" y="86" class="t">$2,847/mo today · $317/mo self-hosted</text>')
    for i, (label, lo, hi, colour) in enumerate(rows):
        y = 132 + i * 74
        p.append(f'<text x="40" y="{y + 5}" class="lb">{label}</text>')
        p.append(
            f'<rect x="{x0}" y="{y - 10}" width="{bar_w}" height="18" rx="4" fill="var(--panel)"/>'
        )

        # The interval, drawn to scale across the bar: 0.85 to 1.0 of the traffic.
        def px(share: float) -> float:
            return x0 + (share - 0.85) / 0.15 * bar_w

        p.append(
            f'<rect x="{px(lo):.1f}" y="{y - 10}" width="{max(3, px(hi) - px(lo)):.1f}" '
            f'height="18" rx="4" fill="{colour}" opacity="0.85"/>'
        )
        p.append(
            f'<text x="{x0}" y="{y + 30}" class="sub">'
            f"${dollars(lo):,.0f} – ${dollars(hi):,.0f} per month</text>"
        )
    p.append(
        f'<text x="40" y="{H - 40}" class="note">Less evidence is a wider claim, not a '
        f"rounder number. Under a week of traffic, or with no rate at all, it refuses "
        f"rather than extrapolating.</text>"
    )
    save("money-range.svg", p)


def looks() -> None:
    """Why an advance pays for every look (ADR-0021).

    Every bar is measured here, by the shipped `wilson` and `look_z`, on one
    seeded experiment — so the picture cannot quote a rate the code does not
    produce. A candidate sitting exactly at the bar has not cleared it; the
    question drawn is how often a loop says it has.
    """
    import random
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from onpar.prove.stats import Z_95, look_z, wilson

    bar_at, n, trials, marks = 0.90, 200, 4000, (1, 7, 30)

    def clears_at(z: float) -> int:
        """Fewest passes of `n` whose lower bound clears the bar at `z`."""
        return next((k for k in range(n + 1) if wilson(k, n, z).low > bar_at), n + 1)

    once = clears_at(Z_95)
    each = [clears_at(look_z(k)) for k in range(1, marks[-1] + 1)]
    rng = random.Random(20261215)
    plain = dict.fromkeys(marks, 0)
    spent = dict.fromkeys(marks, 0)
    for _ in range(trials):
        first_plain = first_spent = None
        for i in range(marks[-1]):
            passed = sum(rng.random() < bar_at for _ in range(n))
            if first_plain is None and passed >= once:
                first_plain = i + 1
            if first_spent is None and passed >= each[i]:
                first_spent = i + 1
        for m in marks:
            plain[m] += first_plain is not None and first_plain <= m
            spent[m] += first_spent is not None and first_spent <= m

    W, H = 860, 404
    p = head(
        W,
        H,
        "Looking again is not a second chance",
        f"How often a migration loop falsely proposes an advance for a candidate "
        f"sitting exactly at a 90% bar, after 1, 7 and 30 looks of {n} items. With the "
        f"same 95% interval on every look: "
        + ", ".join(f"{plain[m] / trials:.1%} at {m}" for m in marks)
        + ". With an interval that widens each look: "
        + ", ".join(f"{spent[m] / trials:.1%} at {m}" for m in marks)
        + f". Measured over {trials:,} simulated migrations.",
    )
    p.append(
        '<text x="28" y="50" class="sub">A candidate exactly at the 90% bar has not '
        "cleared it. How often does the loop say it has?</text>"
    )
    p.append(legend(28, 74, [(2, "same 95% interval every look"), (0, "stricter each look")]))

    x0, bar_w, top = 150, 470, 0.45

    def px(rate: float) -> float:
        return x0 + rate / top * bar_w

    for tick in (0.0, 0.10, 0.20, 0.30, 0.40):
        p.append(f'<line x1="{px(tick):.1f}" y1="98" x2="{px(tick):.1f}" y2="{H - 86}" class="g"/>')
        p.append(
            f'<text x="{px(tick):.1f}" y="{H - 70}" class="ax" text-anchor="middle">'
            f"{tick:.0%}</text>"
        )
    for i, m in enumerate(marks):
        y = 112 + i * 70
        label = "1 look" if m == 1 else f"{m} looks"
        p.append(f'<text x="28" y="{y + 16}" class="lb">{label}</text>')
        p.append(f'<text x="28" y="{y + 31}" class="ax">{each[m - 1]} of {n} to clear</text>')
        for j, (rate, slot) in enumerate(((plain[m] / trials, 2), (spent[m] / trials, 0))):
            by = y + j * 20
            p.append(bar(x0, by, max(2.0, px(rate) - x0), 16, slot))
            # Past the 5% rule when the bar ends short of it, so the number
            # is never printed through the line it is being compared with.
            lx = max(px(rate), px(0.05)) + 8
            p.append(f'<text x="{lx:.1f}" y="{by + 12}" class="m">{rate:.1%}</text>')
    # The promise, drawn last so it sits over the bars it is being held against.
    p.append(
        f'<line x1="{px(0.05):.1f}" y1="98" x2="{px(0.05):.1f}" y2="{H - 86}" '
        f'stroke="var(--ink2)" stroke-width="1" stroke-dasharray="3 3"/>'
    )
    p.append(
        f'<text x="{px(0.05) + 5:.1f}" y="94" class="ax">5%, what a 95% interval promises</text>'
    )
    note(
        p,
        28,
        H - 44,
        f"Measured, not drawn: {trials:,} simulated migrations, a fresh {n} items per look, "
        f"scored by the shipped wilson and look_z. On one look {once} of {n} clears the bar; "
        f"onpar migrate asks for {each[0]} on its first look and {each[-1]} on its thirtieth. "
        f"Rollback is not held to this.",
    )
    save("looks.svg", p)


def brief_anatomy() -> None:
    """The briefing, in the order it is read — caveats above the headline.

    Every document built to persuade puts the good news first. This one cannot,
    because the person reading it is deciding whether to trust it, and a reader
    who stops after the first screen must stop having read the caveats.
    """
    W, H = 860, 430
    p = head(
        W,
        H,
        "What a stakeholder receives",
        "`onpar brief` renders the receipt as one self-contained page: no network, "
        "no script, opens offline in six months. The order is the argument.",
    )
    blocks = [
        (
            "Must stay on gpt-4o",
            "measured, and below the bar — moving these is a known regression",
            "var(--s3)",
        ),
        (
            "Not proven either way",
            "not failures and not passes: unanswered, and shown as unanswered",
            "var(--s2)",
        ),
        (
            "Safe to move",
            "cleared the bar across the whole interval, not just on average",
            "var(--s0)",
        ),
        ("What it saves", "a range with the sample it was measured on, or a refusal", "var(--s1)"),
        (
            "Verify this yourself",
            "the receipt's own JSON, so the page need not be trusted",
            "var(--muted)",
        ),
    ]
    for i, (title, sub, colour) in enumerate(blocks):
        y = 96 + i * 62
        p.append(f'<rect x="40" y="{y}" width="{W - 80}" height="48" rx="7" fill="var(--panel)"/>')
        p.append(f'<rect x="40" y="{y}" width="5" height="48" rx="2.5" fill="{colour}"/>')
        p.append(f'<text x="62" y="{y + 21}" class="t" style="font-size:13px">{title}</text>')
        p.append(f'<text x="62" y="{y + 38}" class="sub">{sub}</text>')
    p.append(
        f'<text x="40" y="{H - 22}" class="note">Nothing on this page authorises a '
        f"cutover. Shadow mode does.</text>"
    )
    save("brief-anatomy.svg", p)


def agent_surface() -> None:
    """What an agent can reach, and the wall it cannot cross.

    The differentiated claim is that a coding agent can size, prove and guard a
    migration and *structurally cannot* move traffic. That is a property of the
    surface, so it is worth drawing as one.
    """
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from onpar.mcp import TOOLS  # the count comes from the server, so it cannot go stale

    words = "zero one two three four five six seven eight nine ten eleven twelve"
    names = words.split()
    count = names[len(TOOLS)].capitalize() if len(TOOLS) < len(names) else str(len(TOOLS))
    W, H = 860, 400
    p = head(
        W,
        H,
        "The agent surface, and its wall",
        f"{count} read-only tools, receipts and eval sets as resources confined to one "
        "root, and three pre-built workflows. No verb moves production traffic.",
    )
    cols = [
        (
            "tools",
            [
                "fit · where · explain",
                "advise · catalog · build",
                "distill · prove · learn",
                "receipt · guard",
            ],
        ),
        (
            "resources",
            [
                "onpar:///receipt.json",
                "onpar:///evalset.json",
                "",
                "confined to ONPAR_EVAL_ROOT",
            ],
        ),
        ("prompts", ["size-a-model", "prove-a-migration", "check-a-receipt-still-holds", ""]),
    ]
    for i, (title, items) in enumerate(cols):
        x = 40 + i * 268
        p.append(f'<rect x="{x}" y="92" width="248" height="168" rx="8" fill="var(--panel)"/>')
        p.append(f'<text x="{x + 16}" y="118" class="t" style="font-size:13px">{title}</text>')
        for j, item in enumerate(items):
            if item:
                p.append(f'<text x="{x + 16}" y="{146 + j * 24}" class="sub">{item}</text>')
    # The wall.
    p.append(
        f'<rect x="40" y="288" width="{W - 80}" height="54" rx="8" fill="none" '
        f'stroke="var(--s3)" stroke-width="1.5" stroke-dasharray="6 4"/>'
    )
    p.append(
        '<text x="60" y="312" class="t" style="font-size:13px;fill:var(--s3)">'
        "cutover, deploy, route, promote</text>"
    )
    p.append(
        '<text x="60" y="331" class="sub">Not absent by policy — absent by construction. '
        "There is no such tool to call.</text>"
    )
    save("agent-surface.svg", p)


def agentic_replay() -> None:
    """Agentic evals: one step teacher-forced, then the whole loop from the recording.

    The claim worth drawing is what the candidate is *handed*. Replaying the
    bare user prompt was the defect; the diagram shows the full prefix going
    back, the one move being graded, and — on the right — a session walked to
    the point where the recording can no longer answer.
    """
    W, H = 860, 470
    desc = (
        "Left: one captured step replayed teacher-forced — the candidate receives the "
        "system prompt, every prior turn, the tool results and the tool schemas the "
        "incumbent had, and is graded on the one move it makes: same tool, arguments "
        "valid against the offered schema, no tool call leaked as text, the judge shown "
        "both calls. Right: a whole session replayed from the recording — the "
        "candidate's own turns are kept, its tool calls are answered with the results "
        "the incumbent received, and the session stops at the first call the recording "
        "cannot answer. A miss is a stop, never a live tool call."
    )
    p = head(W, H, "Agentic evals: the step is the unit", desc)
    small = 'class="t" style="font-size:13px"'

    # Left panel: the prefix that goes back, then the graded move.
    p.append(f'<text x="40" y="66" {small}>One step, teacher-forced</text>')
    turns = [
        ("system", "You are the refunds desk. Use tools.", "var(--muted)"),
        ("user", "refund order 42", "var(--s0)"),
        ("assistant", '→ lookup({"order_id": 42})', "var(--s1)"),
        ("tool", '{"status": "delivered", "amount": 80}', "var(--s2)"),
        ("tools offered", "lookup · refund · escalate", "var(--muted)"),
    ]
    for i, (role, body, colour) in enumerate(turns):
        y = 84 + i * 40
        p.append(f'<rect x="40" y="{y}" width="370" height="32" rx="6" fill="var(--panel)"/>')
        p.append(f'<rect x="40" y="{y}" width="4" height="32" rx="2" fill="{colour}"/>')
        p.append(f'<text x="54" y="{y + 20}" class="lb">{role}</text>')
        p.append(f'<text x="150" y="{y + 20}" class="m">{body}</text>')
    p.append('<text x="40" y="300" class="sub">everything the incumbent saw goes back →</text>')
    y = 312
    p.append(
        f'<rect x="40" y="{y}" width="370" height="34" rx="6" fill="none" '
        f'stroke="var(--s0)" stroke-width="1.5"/>'
    )
    p.append(f'<text x="54" y="{y + 22}" class="lb">candidate</text>')
    move = '→ refund({"order_id": 42, "amount": 80})'
    p.append(f'<text x="150" y="{y + 22}" class="m">{move}</text>')
    graded = [
        "same tool as the incumbent?  (decision agreement, κ)",
        "arguments valid against the offered schema?",
        "a tool call leaked as text?  (server parser fault)",
        "judge sees both calls, not two empty strings",
    ]
    for i, line in enumerate(graded):
        p.append(f'<text x="54" y="{372 + i * 17}" class="sub">✓ {line}</text>')

    # Right panel: the session, walked until the recording runs out.
    x0 = 450
    p.append(f'<text x="{x0}" y="66" {small}>Whole session, from the recording</text>')
    steps = [
        ("step 1", "lookup", "same call → recorded result fed back", "var(--s0)", True),
        ("step 2", "refund", "same call → recorded result fed back", "var(--s0)", True),
        (
            "step 3",
            "escalate",
            "incumbent answered in text; candidate escalated",
            "var(--s3)",
            False,
        ),
        ("step 4", "—", "not reached: the recording cannot answer that call", "var(--muted)", None),
    ]
    for i, (label, tool, note, colour, ok) in enumerate(steps):
        y = 84 + i * 62
        if ok is None:
            box = f'fill="none" stroke="{colour}" stroke-width="1" stroke-dasharray="5 4"'
        else:
            box = 'fill="var(--panel)"'
        p.append(f'<rect x="{x0}" y="{y}" width="{W - x0 - 40}" height="50" rx="7" {box}/>')
        p.append(f'<rect x="{x0}" y="{y}" width="5" height="50" rx="2.5" fill="{colour}"/>')
        mark = {True: "✓", False: "✗ diverged", None: ""}[ok]
        p.append(f'<text x="{x0 + 18}" y="{y + 21}" {small}>{label} · {tool}  {mark}</text>')
        p.append(f'<text x="{x0 + 18}" y="{y + 39}" class="sub">{note}</text>')
    summary = "2 of 3 recorded steps completed · path agreement with interval"
    p.append(f'<text x="{x0}" y="346" class="sub">{summary}</text>')
    note = (
        "A different route to the same outcome reads as diverged. No tool is ever "
        "executed; the recording is the only source of results."
    )
    p.append(f'<text x="40" y="{H - 22}" class="note">{note}</text>')
    save("agentic-replay.svg", p)


def conversation() -> None:
    """A bare `onpar`, replayed — one question at a time.

    Animated as a terminal replay rather than shipped as a GIF: an SVG stays
    crisp at any size, weighs a fraction as much, reads correctly in both light
    and dark, and can be stopped by `prefers-reduced-motion`. A GIF is a binary
    blob with a baked-in background that no reader can turn off.
    """
    W, H = 860, 396
    p = head(
        W,
        H,
        "It asks, one question at a time",
        "`onpar` with no arguments. Each question is asked only when the answer "
        "would change the plan; the evidence and the assumptions are always shown.",
    )
    p.append(
        f'<rect x="40" y="80" width="{W - 80}" height="{H - 132}" rx="9" fill="var(--panel)"/>'
    )
    lines = [
        ("> a support chatbot for 20 agents", "var(--s0)", 0),
        ("Qwen3 30B-A3B at q8 — 44.2 GB of 96.0 GB. Engine: mlx.", "", 1),
        ("understood:  concurrency = 4  (from \u201c20 agents\u201d)", "", 2),
        ("assuming:    context = 32,768", "", 3),
        ("? How long are the prompts \u2014 thousands of tokens, or tens of thousands?", "", 4),
        ("> mostly short", "var(--s0)", 5),
        ("Nothing you did not ask about would change this.", "", 6),
        ("MODEL / MACHINE / ENGINE / RUN \u2014 the command, handed over", "", 7),
    ]
    for text, colour, i in lines:
        y = 112 + i * 34
        # One `style` attribute, not two. Emitting `fill` and `animation-delay`
        # separately produced duplicate attributes and an SVG no parser accepts —
        # which renders as nothing at all in a browser, silently.
        style = f"animation-delay:{i * 0.75:.2f}s;fill:{colour or 'var(--ink)'}"
        # `pop` fades each line in and holds it, so the whole exchange reads as a
        # replay rather than a wall of text arriving at once.
        p.append(f'<text x="66" y="{y}" class="mono pop" style="{style}">{text}</text>')
    p.append(
        f'<text x="40" y="{H - 22}" class="note">In a script or a CI step it stays a usage '
        f"error rather than waiting on input.</text>"
    )
    save("conversation.svg", p)


def resume_ledger() -> None:
    """A collection killed at 380 of 400, and what resuming costs.

    Collection is the only thing here that spends real money, and it was the
    part with no memory. The bar is the point: the second run buys twenty
    replies, not four hundred.
    """
    W, H = 860, 340
    p = head(
        W,
        H,
        "A killed run does not re-buy what it paid for",
        "`--resume` appends each reply as it lands. The ledger is keyed by the whole "
        "question, so a different model or a changed prompt reuses nothing.",
    )
    x0, bar_w = 150, 530
    rows = [
        ("first run", 380, 400, "var(--s0)", "killed at 380"),
        ("without --resume", 400, 400, "var(--s3)", "re-buys all 400"),
        ("with --resume", 20, 400, "var(--s0)", "buys the missing 20"),
    ]
    for i, (label, bought, total, colour, note) in enumerate(rows):
        y = 116 + i * 62
        p.append(f'<text x="40" y="{y + 14}" class="lb">{label}</text>')
        p.append(f'<rect x="{x0}" y="{y}" width="{bar_w}" height="20" rx="4" fill="var(--panel)"/>')
        w = bar_w * bought / total
        p.append(
            f'<rect x="{x0}" y="{y}" width="{w:.0f}" height="20" rx="4" '
            f'fill="{colour}" opacity="0.85"/>'
        )
        p.append(f'<text x="{x0 + bar_w + 10}" y="{y + 15}" class="sub">{note}</text>')
    p.append(
        f'<text x="40" y="{H - 26}" class="note">A failure is never cached: an item that '
        f"failed is an item to retry, or a transient 503 becomes a permanently smaller "
        f"eval set.</text>"
    )
    save("resume-ledger.svg", p)


def landscape_2026() -> None:
    """Who covers which stage of a migration, as of the 31 Oct 2026 research.

    Every cell traces to the competitive report's "Has / Explicitly not" and
    "Ranked closest" tables. A cell the report does not support is a no, not a
    guess; the date is in the title because this is a snapshot that ages.
    """
    W, H = 860, 452
    stages = [
        ("capture", "proxy"),
        ("session replay,", "recorded tools"),
        ("statistical", "verdict, intervals"),
        ("hardware", "sizing"),
        ("native", "serving config"),
        ("cutover gate", "+ rollback"),
    ]
    # (product, what it is, cells) — cells follow `stages` order.
    rows = [
        ("Kitaru (ZenML)", "replay + model swap", (0, 1, 0, 0, 0, 0)),
        ("Langfuse", "experiments on traces", (0, 0, 0, 0, 0, 0)),
        ("Braintrust", "trace to eval, closed, hosted", (0, 0, 0, 0, 0, 0)),
        ("promptfoo", "output-level evals, CLI", (0, 0, 0, 0, 0, 0)),
        ("LiteLLM", "gateway, no quality judgement", (1, 0, 0, 0, 0, 0)),
        ("onpar", "the whole path", (1, 1, 1, 1, 1, 1)),
    ]
    p = head(
        W,
        H,
        "Where onpar sits, 31 Oct 2026",
        "Coverage matrix of six migration stages against five adjacent tools and onpar. "
        "Kitaru replays recorded sessions; LiteLLM is a capture proxy; Langfuse, "
        "Braintrust and promptfoo cover none of the six as defined. onpar covers all six.",
    )
    x0, cw, y0, rh = 230, 100, 112, 44
    for j, (a, b) in enumerate(stages):
        cx = x0 + j * cw + cw / 2
        p.append(f'<text x="{cx:.0f}" y="66" class="lb" text-anchor="middle">{a}</text>')
        p.append(f'<text x="{cx:.0f}" y="80" class="ax" text-anchor="middle">{b}</text>')
    for i, (name, what, cells) in enumerate(rows):
        y = y0 + i * rh
        ours = name == "onpar"
        if ours:
            # The pulse is the one thing to look at: the only row with no gaps.
            p.append(
                f'<rect x="28" y="{y - 4}" width="{W - 56}" height="{rh - 4}" rx="8" '
                f'fill="var(--panel)" stroke="var(--s0)" stroke-width="1.5" class="pulse"/>'
            )
        elif i % 2 == 0:
            p.append(
                f'<rect x="28" y="{y - 4}" width="{W - 56}" height="{rh - 4}" rx="8" '
                f'fill="var(--panel)"/>'
            )
        style = ' style="font-size:13px"' if ours else ' style="font-size:12.5px;font-weight:600"'
        p.append(f'<text x="42" y="{y + 14}" class="t"{style}>{name}</text>')
        p.append(f'<text x="42" y="{y + 29}" class="ax">{what}</text>')
        for j, has in enumerate(cells):
            cx, cy = x0 + j * cw + cw / 2, y + 18
            if has:
                # Data stays put; only onpar's marks breathe, in a ripple along
                # the row. `pop` would hide every check on the first frame, which
                # is what a thumbnail or a paused renderer shows.
                anim = f' class="pulse" style="animation-delay:{j * 0.25:.2f}s"' if ours else ""
                p.append(
                    f"<g{anim}>"
                    f'<circle cx="{cx:.0f}" cy="{cy}" r="10" fill="var(--s0)"/>'
                    f'<path d="M {cx - 4.5:.1f} {cy} l 3 3.2 l 6 -6.4" fill="none" '
                    f'stroke="var(--bg)" stroke-width="2" stroke-linecap="round" '
                    f'stroke-linejoin="round"/></g>'
                )
            else:
                p.append(
                    f'<path d="M {cx - 6:.0f} {cy} h 12" stroke="var(--muted)" '
                    f'stroke-width="1.5" stroke-linecap="round"/>'
                )
    note(
        p,
        28,
        H - 52,
        "Stars: LiteLLM 65.1k, Langfuse 38.7k, promptfoo 28.5k, Kitaru 337, onpar 1; "
        "Braintrust is closed source. GitHub API, 16 Dec 2026. A dash means the stage is "
        "absent or explicitly out of scope in the vendor's own material.",
    )
    save("landscape-2026.svg", p)


def sizing_four_ways() -> None:
    """The four ways KV and weight sizing goes wrong, every figure computed.

    Model shapes come from the catalogue and the arithmetic from `ModelSpec`, so
    a corrected config or formula moves the picture on the next run.
    """
    import dataclasses
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from onpar import catalog
    from onpar.catalog import QUANT_BITS

    gib = 1024**3
    moe = catalog.get("qwen3-30b-a3b")
    active = moe.active_b * 1e9 * QUANT_BITS["q8"] / 8 / gib
    total = moe.weight_bytes("q8") / gib
    gqa = catalog.get("llama-3.1-8b")
    # 32 attention heads and DeepSeek V3's 128 x 128 are from the published
    # configs; the catalogue keeps only the KV shape.
    mha = dataclasses.replace(gqa, kv_heads=32).kv_bytes_per_token()
    mla = catalog.get("deepseek-v3")
    naive = dataclasses.replace(mla, kv_scheme="gqa", kv_heads=128, head_dim=128)
    hyb = catalog.get("qwen3.5-9b")
    every = dataclasses.replace(hyb, kv_full_layers=None, kv_state_elems=0)
    ctx = 32_768

    rows = [
        (
            "MoE: size total parameters, not active",
            f"{moe.name.split(' (')[0]} weights at q8, {moe.active_b:g}B active "
            f"of {moe.params_b:g}B",
            ("sized on active", active, f"{active:.1f} GB"),
            ("sized on total", total, f"{total:.1f} GB"),
            f"{total / active:.0f}x under: says it fits when it does not",
        ),
        (
            "GQA: count KV heads, not attention heads",
            f"{gqa.name}: 32 attention heads, {gqa.kv_heads} KV heads, per token of context",
            ("attention heads", mha, f"{mha:,} B"),
            ("KV heads", gqa.kv_bytes_per_token(), f"{gqa.kv_bytes_per_token():,} B"),
            f"{mha / gqa.kv_bytes_per_token():.0f}x over",
        ),
        (
            "MLA: it stores a compressed latent",
            f"{mla.name.split(' (')[0]}, per token of context",
            ("GQA formula", naive.kv_bytes_per_token(), f"{naive.kv_bytes_per_token():,} B"),
            ("kv_lora_rank", mla.kv_bytes_per_token(), f"{mla.kv_bytes_per_token():,} B"),
            f"{naive.kv_bytes_per_token() / mla.kv_bytes_per_token():.0f}x over",
        ),
        (
            "Hybrid attention: only some layers grow with context",
            f"{hyb.name}: {hyb.kv_full_layers} of {hyb.layers} layers are full attention, "
            "one sequence at 32k",
            ("every layer", every.kv_bytes(ctx), f"{every.kv_bytes(ctx) / gib:.2f} GB"),
            ("by layer kind", hyb.kv_bytes(ctx), f"{hyb.kv_bytes(ctx) / gib:.2f} GB"),
            f"{every.kv_bytes(ctx) / hyb.kv_bytes(ctx):.1f}x over",
        ),
    ]

    W, H = 860, 540
    desc = " ".join(
        f"{title}. {sub}: {bad[0]} gives {bad[2]}, {good[0]} gives {good[2]}, {verdict}."
        for title, sub, bad, good, verdict in rows
    )
    p = head(W, H, "Four ways sizing goes wrong", desc)
    for i, (title, sub, bad, good, verdict) in enumerate(rows):
        y = 48 + i * 116
        slot = 3 if i == 0 else 2
        p.append(f'<rect x="28" y="{y}" width="804" height="106" rx="9" fill="var(--panel)"/>')
        p.append(f'<rect x="28" y="{y}" width="4" height="106" rx="2" fill="var(--s{slot})"/>')
        p.append(f'<text x="48" y="{y + 23}" class="t" style="font-size:13px">{title}</text>')
        p.append(f'<text x="48" y="{y + 40}" class="sub">{sub}</text>')
        top = max(bad[1], good[1])
        for j, ((label, value, shown), hue) in enumerate(((bad, slot), (good, 0))):
            by = y + 52 + j * 22
            w = 360 * value / top
            p.append(f'<text x="48" y="{by + 10}" class="lb">{label}</text>')
            p.append(bar(170, by, w, 12, hue, 3))
            p.append(f'<text x="{178 + w:.0f}" y="{by + 10}" class="m">{shown}</text>')
        p.append(f'<text x="816" y="{y + 23}" class="lb" text-anchor="end">{verdict}</text>')
    note(
        p,
        28,
        H - 14,
        "Computed from the catalogue by onpar's sizing code. GB is 1024^3 bytes. "
        "KV at 16 bits an element, linear state at 32.",
    )
    save("sizing-four-ways.svg", p)


def crew_flow() -> None:
    """`onpar crew`: a sentence in, four roles over one log, a verdict out.

    Static on purpose: the thing to see is who may write what, not motion.
    """
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from onpar.crew import SCHEMA

    W, H = 860, 450
    desc = (
        "You state a goal in one sentence. Four roles run in order over an append-only "
        "run log: profiler (use case and requirements), scout (sizes the catalogue), "
        "tuner (engine, settings, techniques) and critic (checks, can block, cannot "
        "approve). Each fact is tagged computed, estimate, assumed or measured. The "
        "verdict is BLOCKED or READY TO SERVE, NOT TO CUT OVER, and a person runs the "
        "next command. No crew step moves traffic."
    )
    p = head(W, H, "The crew: agents propose, the solver disposes", desc)
    small = 'class="t" style="font-size:13px"'

    def arrow(x1: int, y1: int, x2: int, y2: int) -> None:
        p.append(
            f'<path d="M {x1} {y1} L {x2} {y2}" stroke="var(--ink2)" stroke-width="1.4" '
            'fill="none" marker-end="url(#ah)"/>'
        )

    p.append(
        '<defs><marker id="ah" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" '
        'markerHeight="8" orient="auto"><path d="M0 0L8 4L0 8z" fill="var(--ink2)"/>'
        "</marker></defs>"
    )
    p.append('<rect x="28" y="52" width="804" height="44" rx="9" fill="var(--panel)"/>')
    p.append(f'<text x="48" y="79" {small}>your goal</text>')
    p.append(
        '<text x="150" y="79" class="m">onpar crew "a support agent with tool calls for '
        '20 people"</text>'
    )
    roles = [
        ("profiler", "use case,", "requirements"),
        ("scout", "what fits this", "machine"),
        ("tuner", "engine, settings,", "techniques"),
        ("critic", "can block,", "cannot approve"),
    ]
    for i, (name, l1, l2) in enumerate(roles):
        x = 28 + i * 208
        p.append(f'<rect x="{x}" y="120" width="180" height="76" rx="9" fill="var(--panel)"/>')
        p.append(f'<rect x="{x}" y="120" width="180" height="4" rx="2" fill="var(--s0)"/>')
        p.append(f'<text x="{x + 14}" y="146" {small}>{name}</text>')
        p.append(f'<text x="{x + 14}" y="166" class="sub">{l1}</text>')
        p.append(f'<text x="{x + 14}" y="181" class="sub">{l2}</text>')
        if i < 3:
            arrow(x + 182, 158, x + 205, 158)
        arrow(x + 90, 198, x + 90, 222)
    arrow(118, 98, 118, 117)

    p.append(
        '<rect x="28" y="226" width="804" height="92" rx="9" fill="none" '
        'stroke="var(--s0)" stroke-width="1.4"/>'
    )
    p.append(f'<text x="48" y="250" {small}>run log: events.jsonl, schema {SCHEMA}</text>')
    p.append(
        '<text x="48" y="268" class="sub">a fact is a value plus the tool that produced '
        "it; a model cannot write one</text>"
    )
    kinds = [
        (0, "computed", "arithmetic or a rule"),
        (2, "estimate", "a roofline"),
        (3, "assumed", "nobody said"),
        (1, "measured", "timed on a server"),
    ]
    for i, (slot, kind, gloss) in enumerate(kinds):
        x = 48 + i * 196
        p.append(f'<rect x="{x}" y="284" width="9" height="9" rx="2.5" fill="var(--s{slot})"/>')
        p.append(f'<text x="{x + 15}" y="293" class="m">{kind}</text>')
        p.append(f'<text x="{x + 15}" y="308" class="ax">{gloss}</text>')

    arrow(430, 320, 430, 344)
    p.append('<rect x="28" y="348" width="440" height="56" rx="9" fill="var(--panel)"/>')
    p.append(f'<text x="48" y="371" {small}>verdict</text>')
    p.append('<text x="48" y="391" class="m">BLOCKED  or  READY TO SERVE, NOT TO CUT OVER</text>')
    arrow(470, 376, 512, 376)
    p.append(
        '<rect x="516" y="348" width="316" height="56" rx="9" fill="none" '
        'stroke="var(--s2)" stroke-width="1.4"/>'
    )
    p.append(f'<text x="536" y="371" {small}>you run the next command</text>')
    p.append('<text x="536" y="391" class="sub">run, measure, observe, distill, prove</text>')
    note(
        p,
        28,
        H - 22,
        "No model is needed: each role runs plain code. No crew step starts a server or "
        "moves traffic.",
    )
    save("crew.svg", p)


def autotune() -> None:
    """Requirements in, thirteen knobs through three forks, native config out.

    The knob list, the requirement fields, the engines and both thresholds are
    imported from the planner, so a new `Setting` or `Engine` shows up here on
    the next run instead of the picture quietly lying. Only the grouping of
    knobs under forks is written down, and it is keyed by enum member so a
    rename fails loudly; any knob no fork claims lands in the last group.
    """
    import dataclasses
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from onpar.engines import Setting
    from onpar.plan import (
        MAX_SPEC_DECODE_CONCURRENCY,
        PREFIX_SHARING_FOR_RADIX,
        Engine,
        Requirements,
    )

    forks = [
        (
            f"1 · prefix sharing ≥ {PREFIX_SHARING_FOR_RADIX} picks the engine",
            [Setting.PREFIX_REUSE],
        ),
        (
            f"2 · concurrency > {MAX_SPEC_DECODE_CONCURRENCY} turns drafting off",
            [Setting.SPECULATIVE, Setting.MAX_CONCURRENT],
        ),
        ("3 · latency budget vs throughput", [Setting.PREFILL_CHUNK]),
    ]
    claimed = {s for _, group in forks for s in group}
    forks.append(("sized by the fit solver, or declared", [s for s in Setting if s not in claimed]))
    reqs = [f.name for f in dataclasses.fields(Requirements)]
    engines = [e.value for e in Engine]

    W, H = 860, 500
    p = head(
        W,
        H,
        f"Autotune: {len(Setting)} knobs, three forks, {len(engines)} engines",
        f"The planner reads {len(reqs)} requirements, settles {len(Setting)} engine-neutral "
        "knobs through three forks (prefix sharing picks the engine, concurrency decides "
        "speculative decoding, the latency budget decides chunked prefill), and spells "
        f"them as native config for {', '.join(engines)}.",
    )
    small = 'class="t" style="font-size:13px"'

    # Left: the requirements, straight from the dataclass.
    p.append(f'<text x="40" y="70" {small}>requirements</text>')
    for i, r in enumerate(reqs):
        y = 84 + i * 34
        p.append(f'<rect x="40" y="{y}" width="150" height="26" rx="6" fill="var(--panel)"/>')
        p.append(f'<text x="52" y="{y + 17}" class="m">{r}</text>')

    # Middle: knobs under the fork that sets them.
    mx, mw = 260, 330
    p.append(f'<text x="{mx}" y="70" {small}>knobs, each with its why</text>')
    y, mids = 84, []
    for k, (title, group) in enumerate(forks):
        per_row = 1 if k < 3 else 2
        nrows = math.ceil(len(group) / per_row)
        h = 30 + nrows * 20
        slot = min(k, 3)
        p.append(f'<rect x="{mx}" y="{y}" width="{mw}" height="{h}" rx="8" fill="var(--panel)"/>')
        p.append(
            f'<rect x="{mx}" y="{y}" width="4" height="{h}" rx="2" fill="var(--s{slot})" '
            f'class="pulse" style="animation-delay:{k * 0.6:.1f}s"/>'
        )
        p.append(f'<text x="{mx + 16}" y="{y + 19}" class="lb">{title}</text>')
        for n, s in enumerate(group):
            col, row = n % per_row, n // per_row
            p.append(
                f'<text x="{mx + 24 + col * 150}" y="{y + 40 + row * 20}" class="m">'
                f"{s.value}</text>"
            )
        mids.append(y + h / 2)
        y += h + 12

    # Right: the engines the knobs are spelled for.
    ex = 660
    p.append(f'<text x="{ex}" y="70" {small}>native config</text>')
    eys = []
    for i, e in enumerate(engines):
        ey = 84 + i * 42
        p.append(f'<rect x="{ex}" y="{ey}" width="160" height="32" rx="6" fill="var(--panel)"/>')
        p.append(f'<text x="{ex + 14}" y="{ey + 20}" class="m">{e}</text>')
        eys.append(ey + 16)

    # The flow: requirements feed every fork, every fork feeds every engine.
    req_mid = 84 + (len(reqs) * 34 - 8) / 2
    for m in mids:
        p.append(
            f'<path d="M 190 {req_mid:.0f} C 225 {req_mid:.0f} 225 {m:.0f} {mx} {m:.0f}" '
            f'fill="none" stroke="var(--s0)" stroke-width="1.2" stroke-dasharray="4 3" '
            f'opacity="0.7" class="flow"/>'
        )
    out_mid = sum(mids) / len(mids)
    for ey in eys:
        p.append(
            f'<path d="M {mx + mw} {out_mid:.0f} C {mx + mw + 35} {out_mid:.0f} '
            f'{ex - 35} {ey} {ex} {ey}" fill="none" stroke="var(--s1)" stroke-width="1.2" '
            f'stroke-dasharray="4 3" opacity="0.7" class="flow"/>'
        )
    note(
        p,
        40,
        H - 40,
        "Every knob carries why; projections are roofline estimates, not measured. "
        "A knob an engine cannot express becomes a plan warning, never a guessed flag.",
    )
    save("autotune.svg", p)


ARROW_DEFS = (
    '<defs><marker id="ah" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" '
    'markerHeight="8" orient="auto"><path d="M0 0L8 4L0 8z" fill="var(--ink2)"/>'
    "</marker></defs>"
)


def _arrow(x1: float, y1: float, x2: float, y2: float) -> str:
    return (
        f'<path d="M {x1} {y1} L {x2} {y2}" stroke="var(--ink2)" stroke-width="1.4" '
        'fill="none" marker-end="url(#ah)"/>'
    )


def _box(x: int, y: int, w: int, h: int, title: str, lines: list[str], slot: int | None) -> str:
    """A labelled panel: a title and up to a few plain lines under it."""
    stroke = f"var(--s{slot})" if slot is not None else "var(--grid)"
    out = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="var(--panel)" '
        f'stroke="{stroke}" stroke-width="1.4"/>',
        f'<text x="{x + 14}" y="{y + 23}" class="t" style="font-size:13px">{title}</text>',
    ]
    out += [
        f'<text x="{x + 14}" y="{y + 41 + i * 15}" class="sub">{ln}</text>'
        for i, ln in enumerate(lines)
    ]
    return "".join(out)


def architecture() -> None:
    """What the pieces are and what each one talks to.

    Hand-drawn until 1.7.0, and it still showed parts that were planned and never
    built. The engine names, the tool count and the ladder come from the code.
    """
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from onpar.engines import adapter_for
    from onpar.mcp import TOOLS
    from onpar.plan import Engine

    engines = [e.value for e in Engine if adapter_for(e.value) is not None]
    W, H = 960, 640
    p = head(
        W,
        H,
        "What onpar is made of",
        "Surfaces (command line, app, conversation and crew, Python SDK, MCP server, job "
        "API) call one Python control plane: size, plan, serve, prove, migrate, guard. It "
        "writes native config for an engine on this machine, or a Kubernetes operator "
        "writes a Deployment and a Service. A Rust gateway sits between your client and "
        "the two models only while you migrate, and returns traffic to the paid model by "
        "itself when the open one fails. State is files on your disk.",
    )
    p.append(ARROW_DEFS)

    def label(y: int, text: str) -> None:
        p.append(f'<text x="28" y="{y}" class="ax">{text}</text>')

    label(56, "Surfaces. All call the same functions; none has its own logic")
    surfaces = [
        ("Command line", "onpar"),
        ("App", "onpar ui, desktop"),
        ("Crew", "onpar crew"),
        ("Python SDK", "onpar.sdk"),
        (f"MCP, {len(TOOLS)} tools", "read-only"),
        ("Job API", "onpar api"),
    ]
    for i, (name, sub) in enumerate(surfaces):
        p.append(_box(28 + i * 153, 66, 139, 54, name, [sub], None))
    p.append(_arrow(480, 122, 480, 146))

    label(144, "Control plane. Python, off the request path")
    control = [
        ("Size", ["weights, KV cache,", "overhead per engine"]),
        ("Plan and serve", ["native engine config,", "start, measure"]),
        ("Prove", ["replay, grade,", "95% intervals"]),
        ("Migrate", ["hold, advance or", "roll back"]),
        ("Guard", ["does the receipt", "still hold"]),
    ]
    for i, (name, lines) in enumerate(control):
        p.append(_box(28 + i * 184, 154, 168, 74, name, lines, 0))

    label(268, "Request path. Rust, in it only while you migrate")
    p.append(_box(28, 300, 170, 74, "Your client", ["one setting changes:", "its base URL"], None))
    p.append(
        _box(
            268,
            278,
            330,
            118,
            "Gateway",
            [
                "redact, encrypt, then write the capture",
                "copy each request to the open model (shadow)",
                "split 5, 25, 50, then 100%: a person approves",
                "error rate or latency bad: back to shadow, by itself",
            ],
            None,
        )
    )
    p.append(_box(686, 262, 246, 62, "Paid model", ["what you use today"], 1))
    p.append(_box(686, 350, 246, 62, "Open model", ["on the engine below"], 0))
    p.append(_arrow(200, 337, 264, 337))
    p.append(_arrow(600, 318, 682, 295))
    p.append(_arrow(600, 356, 682, 380))

    label(440, "Where the open model runs")
    p.append(
        _box(
            28,
            450,
            442,
            74,
            "This machine",
            [", ".join(engines[:4]) + ",", ", ".join(engines[4:])],
            None,
        )
    )
    p.append(
        _box(
            490,
            450,
            442,
            74,
            "Kubernetes operator",
            [
                "InferenceWorkload in; Deployment and Service out,",
                "with probes, a weights cache and node choice",
            ],
            None,
        )
    )
    label(556, "State. Files on your disk, no telemetry")
    p.append(
        '<text x="28" y="576" class="m">encrypted captures · eval set · receipts · '
        "migration state · crew run logs</text>"
    )
    note(
        p,
        28,
        606,
        "The gateway and its rollback have met stub servers only, never production traffic. "
        "vLLM and SGLang have run on NVIDIA GPUs, and MLX and llama.cpp on a Mac.",
        130,
    )
    save("architecture.svg", p)


def end_to_end() -> None:
    """One request through each stage of a migration, and what can move it back."""
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from onpar.prove.gate import (
        ERROR_RATE_MARGIN,
        LATENCY_REGRESSION_RATIO,
        MIN_HEALTH_SAMPLES,
    )

    W, H = 960, 430
    p = head(
        W,
        H,
        "Who answers your users at each stage",
        "Shadow: the paid model answers and the open model gets a copy. Canary: the open "
        "model answers 5, then 25, then 50 percent. Cut: the open model answers all. A "
        "person approves each step to the right. The gateway goes back to shadow by itself "
        f"after at least {MIN_HEALTH_SAMPLES} open-model requests if its error rate is more "
        f"than {ERROR_RATE_MARGIN * 100:g} points above the paid model's or its p95 latency "
        f"is more than {LATENCY_REGRESSION_RATIO:g} times higher.",
    )
    p.append(ARROW_DEFS)
    p.append(legend(28, 58, [(1, "paid model answers"), (0, "open model answers")]))
    stages = [
        ("Shadow", 0, "open model gets a copy"),
        ("Canary", 5, "copies go on"),
        ("Canary", 25, ""),
        ("Canary", 50, ""),
        ("Cut", 100, "gateway can leave"),
    ]
    w, gap, y = 160, 26, 84
    for i, (name, pct, sub) in enumerate(stages):
        x = 28 + i * (w + gap)
        p.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="104" rx="9" fill="var(--panel)" '
            'stroke="var(--grid)"/>'
            f'<text x="{x + 14}" y="{y + 25}" class="t" style="font-size:13px">{name}</text>'
            f'<text x="{x + w - 14}" y="{y + 25}" class="m" text-anchor="end">{pct}%</text>'
        )
        full = w - 28
        paid = full * (100 - pct) / 100
        if paid:
            p.append(bar(x + 14, y + 40, paid - (2 if pct else 0), 22, 1))
        if pct:
            p.append(bar(x + 14 + paid, y + 40, full - paid, 22, 0))
        p.append(f'<text x="{x + 14}" y="{y + 84}" class="sub">{sub}</text>')
        if i:
            p.append(_arrow(x - gap + 3, y + 52, x - 3, y + 52))
    p.append(
        '<text x="28" y="212" class="lb">Each arrow to the right: evidence from onpar migrate, '
        "then a person approves it.</text>"
    )
    p.append(
        '<path d="M 852 192 L 852 250 L 108 250 L 108 222" stroke="var(--s3)" stroke-width="1.8" '
        'fill="none" stroke-dasharray="5 4"/>'
        '<path d="M 103 226 L 108 217 L 113 226 z" fill="var(--s3)"/>'
        '<text x="128" y="243" class="lb">Back to shadow: the gateway does this by itself</text>'
    )
    p.append(
        _box(
            28,
            272,
            440,
            92,
            "What trips it",
            [
                f"at least {MIN_HEALTH_SAMPLES} open-model requests in the window, and",
                f"error rate over the paid model's by {ERROR_RATE_MARGIN * 100:g} points, or",
                f"p95 latency over {LATENCY_REGRESSION_RATIO:g} times the paid model's",
            ],
            3,
        )
    )
    p.append(
        _box(
            492,
            272,
            440,
            92,
            "What does not",
            [
                "a drop in answer quality: onpar migrate proposes that rollback",
                "a stream that breaks after its first byte",
                "a split route, which is a steady state you chose",
            ],
            None,
        )
    )
    note(
        p,
        28,
        390,
        "Checked against stub servers only. No production traffic has passed through it "
        "(ADR-0030).",
        130,
    )
    save("e2e.svg", p)


def live(w: int, h: int, title: str, desc: str, css: str = "") -> list[str]:
    """Open a picture that carries its own large type and no corner title."""
    names = (
        "bg",
        "surface",
        "raised",
        "ink",
        "ink2",
        "line",
        "accent-text",
        "violet",
        "amber",
        "red",
    )
    dark, light = ("".join(f"--{k}:{p[k]};" for k in names) for p in (brand.DARK, brand.LIGHT))
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" '
        f'height="{h}" role="img" aria-labelledby="t d" font-family="{FONT}">',
        f"<title id='t'>{title}</title><desc id='d'>{desc}</desc>",
        f"<style>:root{{{dark}}}@media (prefers-color-scheme:light){{:root{{{light}}}}}"
        ".big{fill:var(--ink);font-size:27px;font-weight:600;letter-spacing:-.03em}"
        ".say{fill:var(--ink2);font-size:18px}.ok{fill:var(--accent-text)}.est{fill:var(--amber)}"
        f"{art.CSS}{css}</style>",
        f'<rect width="{w}" height="{h}" rx="24" fill="var(--bg)"/>',
    ]


def icon(name: str, x: float, y: float, size: float) -> str:
    return (
        f'<svg x="{x:g}" y="{y:g}" width="{size:g}" height="{size:g}" viewBox="0 0 96 96">'
        f"{art.SET[name][0]()}</svg>"
    )


def og_card() -> None:
    """The 1200x630 social card, rasterized to site/assets/og.png.

    Written to site/assets only: it is never embedded in the docs, and
    docs/assets is where the orphan test looks.

    Reproduce the PNG (from the repo root, after `python3 tools/diagrams.py`):

        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \\
          --headless=new --disable-gpu --hide-scrollbars --window-size=1200,630 \\
          --screenshot="$PWD/site/assets/og.png" "file://$PWD/site/assets/og-card.svg"
    """
    title = "onpar. Run your own AI. Prove it is on par."
    p = live(1200, 630, title, "A GPU takes requests in and streams tokens out.")
    # Rasterized: pin the dark palette and the still frame, and fill the corners.
    p[2] = p[2].replace("prefers-color-scheme:light", "not all")
    p[2] = p[2].replace("prefers-reduced-motion:no-preference", "not all")
    p[3] = '<rect width="1200" height="630" fill="var(--bg)"/>'
    p.append(brand.lockup_group("dark", 72, 60, 2.1))
    for i, line in enumerate(("Run your own AI.", "Prove it\u2019s on par.")):
        p.append(
            f'<text x="68" y="{248 + i * 100}" style="fill:var(--ink);font-size:104px;'
            f'font-weight:600;letter-spacing:-.045em">{line}</text>'
        )
    p.append(f'<g transform="translate(0 410)">{art.inference()}</g>')
    save("og-card.svg", p, outs=(ROOT / "site" / "assets",))


def inference_live() -> None:
    """Requests in, memory filling, tokens out, with the recorded L40S figures."""
    art.check_recorded()
    r = art.RECORDED
    desc = (
        f"{r['streams']} requests at once into an NVIDIA L40S running Qwen3.5 9B on vLLM: "
        f"{r['weights']} GiB of model and {r['kv']} GiB of conversation memory on a card with "
        f"{r['total']} GiB, {r['tps']} tokens a second out. Recorded 2026-12-25."
    )
    p = live(1200, 330, "Requests in, tokens out", desc)
    p.append(f'<g transform="translate(0 28)">{art.inference()}</g>')
    for x, anchor, big, small in (
        (32, "start", f"{r['streams']} requests at once", "a load test, one short prompt"),
        (
            600,
            "middle",
            f"{r['weights']:.1f} GiB model + {r['kv']} GiB memory",
            "NVIDIA L40S, vLLM",
        ),
        (1168, "end", f"{round(r['tps']):,} tokens a second", "measured 2026-12-25"),
    ):
        p.append(
            f'<text x="{x}" y="274" text-anchor="{anchor}" class="big">{big}</text>'
            f'<text x="{x}" y="302" text-anchor="{anchor}" class="say">{small}</text>'
        )
    save("inference-live.svg", p)


def crew_live() -> None:
    """The four agents working one goal. Every result is what `run_crew` printed."""
    import re

    import site_data

    c = site_data.crew()
    words, roles = c["words"], c["roles"]
    machine, goal = "m4-max-128", "chat"
    title_goal = next(g["goal"] for g in c["goals"] if g["id"] == goal)
    facts = {}
    for role, _kind, name, value, *_ in c["runs"][f"{machine}/{goal}"]:
        got = [words[i] for i in value] if isinstance(value, list) else value
        facts[roles[role], words[name]] = got

    def fact(role: str, name: str):
        v = facts[role, name]
        return v[0] if isinstance(v, list) and len(v) == 1 else v

    model, quant = fact("scout", "candidate").split(" at ")
    name = re.sub(r" \(.*", "", c["models"][model])
    tps = round(fact("scout", "decode tok/s"))
    agents = [
        (
            "profiler",
            "Profiler",
            f"{fact('profiler', 'concurrency')} at once",
            "reads the goal",
            "",
        ),
        ("scout", "Scout", name, f"about {tps} tokens a second", "estimate, not measured"),
        (
            "tuner",
            "Tuner",
            str(fact("tuner", "engine")),
            f"{len(facts['tuner', 'settings'])} settings",
            "",
        ),
        ("critic", "Critic", "Ready to start", "not proven yet", ""),
    ]
    n, cyc = len(agents), 8
    css = (
        "@media (prefers-reduced-motion:no-preference){"
        f".lit{{animation:c-lit {cyc}s linear infinite both}}"
        f".trip{{animation:c-trip {cyc}s linear infinite both}}}}"
        "@keyframes c-lit{0%{opacity:0}4%,92%{opacity:1}100%{opacity:0}}"
        "@keyframes c-trip{0%{opacity:0;transform:none}2%{opacity:1;transform:none}"
        "12%{opacity:1;transform:translateX(180px)}14%,100%{opacity:0;transform:translateX(180px)}}"
    )
    p = live(
        1200,
        430,
        "Four agents, one plan",
        "On an Apple M4 Max with 128 GB: "
        + ". ".join(f"{a[1]}: {a[2]}, {a[3]}" for a in agents)
        + ". The speed is an estimate, not measured.",
        css,
    )
    p.append(
        f'<text x="600" y="56" text-anchor="middle" style="fill:var(--ink);font-family:{MONO};'
        f'font-size:22px"><tspan class="say" style="font-size:22px">$ </tspan>'
        f"onpar crew \u201c{title_goal}\u201d</text>"
    )
    for i, (key, label, big, small, est) in enumerate(agents):
        cx, d = 150 + i * 300, f"animation-delay:{i * 1.3:g}s"
        if i < n - 1:
            p.append(
                f'<path d="M{cx + 72} 162H{cx + 228}" class="l thin dash"/>'
                f'<path d="M{cx + 72} 162H{cx + 228}" class="g-l lit" '
                f'style="animation-delay:{i * 1.3 + 0.9:g}s"/>'
                f'<circle class="g trip" cx="{cx + 60}" cy="162" r="8" opacity="0" '
                f'style="animation-delay:{i * 1.3 + 0.6:g}s"/>'
            )
        p.append(
            f'<circle cx="{cx}" cy="162" r="60" fill="var(--surface)"/>'
            f'<circle class="g-l lit" cx="{cx}" cy="162" r="60" style="{d}"/>'
            + icon(key, cx - 36, 126, 72)
            + f'<text x="{cx}" y="262" text-anchor="middle" class="say">{label}</text>'
            f'<g class="lit" style="{d}"><text x="{cx}" y="300" text-anchor="middle" '
            f'class="big{" ok" if i == n - 1 else ""}">{big}</text>'
            f'<text x="{cx}" y="332" text-anchor="middle" class="{"est" if est else "say"}" '
            f'style="font-size:18px">{small}</text>'
            + (
                f'<text x="{cx}" y="358" text-anchor="middle" class="est" '
                f'style="font-size:18px">{est}</text>'
                if est
                else ""
            )
            + "</g>"
        )
    p.append(
        '<text x="600" y="404" text-anchor="middle" class="say">'
        "What it printed for an Apple M4 Max "
        "with 128 GB. Plain code, no AI model involved.</text>"
    )
    save("crew-live.svg", p)


def proof() -> None:
    """Seven tasks from the recorded `prove` run: rate, 95% interval, the bar."""
    import site_data

    d = site_data.proof()
    rows, top, left, right = d["tasks"], 84, 330, 1140
    H = top + len(rows) * 52 + 56

    def x(v: float) -> float:
        return left + (v - 20) / 80 * (right - left)

    p = live(
        1200,
        H,
        "What the recorded test proved",
        f"{d['requests']} requests. "
        + " ".join(
            f"{t['plain']}: {t['rate']}% over {t['n']}, 95% interval {t['low']} to {t['high']}, "
            f"{'proven' if t['proven'] else 'not proven'}."
            for t in rows
        ),
    )
    p.append(
        f'<rect x="{x(d["bar"]):.1f}" y="64" width="{x(100) - x(d["bar"]):.1f}" height="{H - 110}" '
        'fill="var(--accent-text)" opacity=".12"/>'
        f'<path d="M{x(100):g} 64V{H - 46}" stroke="var(--violet)" stroke-width="3"/>'
        f'<path d="M{x(d["bar"]):.1f} 64V{H - 46}" class="l dash" style="stroke-width:2px"/>'
        f'<text x="{x(100):g}" y="28" text-anchor="end" class="say" style="fill:var(--violet)">'
        "the paid model</text>"
        f'<text x="{x(d["bar"]) - 10:.1f}" y="54" text-anchor="end" '
        f'class="say">{d["bar"]}% bar</text>'
    )
    for i, t in enumerate(rows):
        y, c = top + i * 52 + 14, "accent-text" if t["proven"] else "ink2"
        p.append(
            f'<text x="32" y="{y + 6}" style="font-size:20px;font-weight:500;'
            f'fill:var(--{c if t["proven"] else "ink"})">{t["plain"]}</text>'
            f'<path d="M{x(t["low"]):.1f} {y}H{x(t["high"]):.1f}" stroke="var(--{c})" '
            f'stroke-width="{8 if t["proven"] else 4}" stroke-linecap="round"/>'
            f'<circle cx="{x(t["rate"]):.1f}" cy="{y}" r="{10 if t["proven"] else 8}" '
            f'fill="var(--{c if t["proven"] else "bg"})" stroke="var(--{c})" stroke-width="3"/>'
        )
    p.append(
        f'<text x="32" y="{H - 18}" class="say">Each line is where the true score could be. '
        "Only a line that is wholly past the bar counts.</text>"
    )
    save("proof.svg", p)


FIGURES = ROOT / "docs" / "guide" / "_runs" / "figures.json"


def loop_animated(figures: pathlib.Path = FIGURES, outs: tuple[pathlib.Path, ...] = OUTS) -> None:
    """The switch loop, every figure read from the recorded run.

    This was hand-drawn once and carried numbers nobody had measured. Now each
    card quotes one field of figures.json, which tools/story_run.sh writes from
    the run's own artifacts, so the hero can only say what the last run saw.
    No file, no diagram: a typed fallback is how the invented numbers got in.
    """
    import json
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from onpar.engines import Setting

    if not figures.exists():
        raise SystemExit(f"{figures} is missing: run tools/story_run.sh first")
    f = json.loads(figures.read_text())
    stamp = str(f["recorded"])
    if "$" in stamp:
        raise SystemExit(
            f"{figures}: recorded is {stamp!r}, an unexpanded shell variable: "
            "fix tools/story_run.sh and run it again"
        )
    w8, ag = f["weighted"], f["agentic"]
    shapes = f["proven"] + f["unproven"] + f["regret"]

    # (stage, what it does, the figure, its label, an optional second figure)
    stages = [
        ("Observe", "swap one base_url", f"{f['captures']}", "captures", None),
        (
            "Distill",
            "cluster by task shape",
            f"{f['shapes']}",
            "task shapes",
            f"{f['sessions']} agent sessions",
        ),
        (
            "Fit",
            "your hardware",
            f"{f['feasible_models']} of {f['catalogue_models']}",
            "models fit",
            None,
        ),
        (
            "Prove",
            f"vs {f['incumbent']}",
            f"κ={ag['kappa']:.2f}",
            f"over {ag['steps']} steps",
            f"{w8['point']}% [{w8['low']}–{w8['high']}]",
        ),
        ("Deploy", "native config", f"{len(Setting)}", "knobs set, 0 typed", None),
        (
            "Cut over",
            "shadow first",
            f"{f['move_pct']}%",
            "shadow holds" if f["move_pct"] == 0 else "movable, none moved",
            None,
        ),
        ("Guard", "re-checks on release", "receipt", "holds", None),
    ]

    W, H, cycle = 1200, 420, len(stages)
    title = (
        f"Can {f['candidate']} replace {f['incumbent']}? "
        f"The switch loop on {f['captures']} recorded captures"
    )
    desc = (
        f"Traffic flows through seven stages: observe, distill, fit, prove, deploy, "
        f"cut over, guard. {f['captures']} captures, {f['shapes']} task shapes, "
        f"{f['feasible_models']} of {f['catalogue_models']} models fit, agreement "
        f"kappa {ag['kappa']:.2f} over {ag['steps']} steps, weighted {w8['point']}% "
        f"[{w8['low']}-{w8['high']}], move {f['move_pct']}%. Figures from "
        f"docs/guide/_runs/figures.json, {stamp}."
    )
    p = head(W, H, title, desc)
    p.append(
        "<style>"
        ".kk{fill:var(--s0);font-size:11px;font-weight:700;letter-spacing:.2em}"
        ".ttl{fill:var(--ink);font-size:13.5px;font-weight:700}"
        ".cap{fill:var(--muted);font-size:10.5px}"
        f".num{{font-family:{MONO};font-size:17px;font-weight:800;fill:var(--ink)}}"
        ".nn{fill:var(--ink);font-size:11.5px;font-weight:800}"
        # One packet makes the whole trip; each stage lights as it arrives.
        f"@keyframes looptok{{0%{{transform:translateX(0);opacity:0}}4%,92%{{opacity:1}}"
        f"100%{{transform:translateX(964px);opacity:0}}}}"
        "@keyframes looplamp{0%,10%,100%{opacity:.35}4%{opacity:1}}"
        f".tok{{transform-box:fill-box;"
        f"animation:looptok {cycle}s cubic-bezier(.5,0,.5,1) infinite}}"
        f".lamp{{animation:looplamp {cycle}s linear infinite}}"
        "@media (prefers-reduced-motion:reduce){"
        ".tok,.lamp{animation:none;opacity:1;transform:none}}"
        "</style>"
    )
    p.append(f'<text x="28" y="56" class="kk">THE SWITCH LOOP · {f["candidate"].upper()}</text>')

    x0, x1, ty = 118, 1082, 112
    step = (x1 - x0) / (len(stages) - 1)
    p.append(
        f'<path d="M{x0} {ty} H{x1}" stroke="var(--grid)" stroke-width="3" stroke-linecap="round"/>'
    )
    p.append(
        f'<path class="flow" d="M{x0} {ty} H{x1}" stroke="var(--s0)" stroke-width="3" '
        'stroke-dasharray="2 26" stroke-linecap="round" opacity="0.6"/>'
    )
    p.append(
        f'<g class="tok"><circle cx="{x0}" cy="{ty}" r="7" fill="var(--s0)" opacity="0.35"/>'
        f'<circle cx="{x0}" cy="{ty}" r="3.5" fill="var(--ink)"/></g>'
    )

    cw, ch, cy = 140, 132, 146
    for i, (name, does, num, label, extra) in enumerate(stages):
        cx = x0 + i * step
        hero = name == "Prove"
        # Violet for the incumbent you pay for, green for the candidate you prove:
        # the same two poles as the chip motif.
        slot = 1 if i == 0 else 0
        delay = f'style="animation-delay:{i - cycle}s"'
        p.append(
            f'<circle cx="{cx:.0f}" cy="{ty}" r="13" fill="var(--panel)" stroke="var(--s{slot})"/>'
            f'<circle class="lamp" {delay} cx="{cx:.0f}" cy="{ty}" r="13" fill="var(--s{slot})"/>'
            f'<text x="{cx:.0f}" y="{ty + 4}" class="nn" text-anchor="middle">{i + 1}</text>'
        )
        left = cx - cw / 2
        stroke = "var(--s0)" if hero else "var(--grid)"
        p.append(
            f'<rect x="{left:.0f}" y="{cy}" width="{cw}" height="{ch}" rx="10" '
            f'fill="var(--panel)" stroke="{stroke}" stroke-width="{1.6 if hero else 1}"/>'
            f'<rect class="lamp" {delay} x="{left:.0f}" y="{cy}" width="{cw}" height="{ch}" '
            f'rx="10" fill="none" stroke="var(--s{slot})" stroke-width="1.6"/>'
        )
        tx = left + 14
        p.append(f'<text x="{tx:.0f}" y="{cy + 24}" class="ttl">{name}</text>')
        p.append(f'<text x="{tx:.0f}" y="{cy + 41}" class="cap">{does}</text>')
        color = "var(--s0)" if hero else "var(--ink)"
        p.append(f'<text x="{tx:.0f}" y="{cy + 72}" class="num" style="fill:{color}">{num}</text>')
        p.append(f'<text x="{tx:.0f}" y="{cy + 89}" class="lb">{label}</text>')
        if extra:
            p.append(f'<text x="{tx:.0f}" y="{cy + 110}" class="m">{extra}</text>')
    # The prove card's second figure needs its own label, or it is a bare number.
    px = x0 + 3 * step - cw / 2 + 14
    p.append(f'<text x="{px:.0f}" y="{cy + 124}" class="cap">weighted verdict</text>')

    # Where the run left the decision: the incumbent still serves, the candidate
    # carries a receipt, and the split says why nothing moved.
    by = 304
    p.append(
        f'<rect x="28" y="{by}" width="440" height="72" rx="11" fill="var(--panel)" '
        'stroke="var(--s1)" stroke-opacity="0.5"/>'
        f'<rect x="732" y="{by}" width="440" height="72" rx="11" fill="var(--panel)" '
        'stroke="var(--s0)" stroke-opacity="0.5"/>'
        f'<path d="M482 {by + 36} H718" stroke="var(--grid)" stroke-width="1.5" '
        'stroke-dasharray="4 4"/>'
    )
    p.append(f'<text x="50" y="{by + 24}" class="kk" style="fill:var(--s1)">INCUMBENT</text>')
    p.append(f'<text x="50" y="{by + 50}" class="num">{f["incumbent"]}</text>')
    p.append(
        f'<text x="50" y="{by + 64}" class="cap">'
        "serves every request until shadow says otherwise</text>"
    )
    p.append(f'<text x="754" y="{by + 24}" class="kk">CANDIDATE</text>')
    p.append(
        f'<text x="754" y="{by + 50}" class="num" style="fill:var(--s0)">{f["candidate"]}</text>'
    )
    p.append(
        f'<text x="754" y="{by + 64}" class="cap">{f["proven"]} proven · {f["unproven"]} '
        f"unproven · {f['regret']} regret, of {shapes} shapes</text>"
    )
    p.append(
        f'<rect x="512" y="{by + 18}" width="176" height="36" rx="18" fill="var(--panel)" '
        'stroke="var(--s0)" stroke-width="1.4"/>'
        f'<text x="600" y="{by + 41}" class="m" text-anchor="middle">receipt {f["digest"]}</text>'
    )
    note(
        p,
        28,
        402,
        f"Every figure is read from the recorded run ({stamp}). "
        "Nothing moves to the candidate until shadow mode says it can.",
        180,
    )
    save("loop-animated.svg", p, outs)


if __name__ == "__main__":
    print("writing diagrams:")
    memory_breakdown()
    prefill_decode()
    kv_growth()
    batching()
    spec_decode()
    quantization()
    in_a_box()
    degradation()
    tpus()
    kernels()
    silicon()
    weights_flow()
    money_range()
    looks()
    brief_anatomy()
    agent_surface()
    agentic_replay()
    conversation()
    resume_ledger()
    landscape_2026()
    autotune()
    sizing_four_ways()
    crew_flow()
    architecture()
    end_to_end()
    inference_live()
    crew_live()
    proof()
    og_card()  # then rasterize to site/assets/og.png, see og_card()

    # fit-explorer.json — precomputed solver output for the site's "Will it fit?"
    # explorer.  Same directory as the diagrams so `python3 tools/diagrams.py`
    # keeps every site asset in sync in one command.
    import site_data

    site_data.write(site_data.generate())
    site_data.write_page_data()

    # Last: it refuses without a recorded run, and must not block the rest.
    loop_animated()

    print("done")
