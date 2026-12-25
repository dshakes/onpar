#!/usr/bin/env python3
"""Render the recorded runs as terminal captures, and build the evidence wall.

    python3 tools/shots.py

Each picture is drawn from a file under docs/guide/_runs/, line for line. This
script selects lines, never writes them: where it leaves some out it draws an
ellipsis, where a line is longer than the frame it wraps, and it does one
substitution, the private node names of the test cluster, which the caption says.

It writes
    docs/assets/shots/term-*.svg and site/assets/shots/term-*.svg   the captures
    site/assets/shots/app-*.png                                     the app's own screens
and, between markers in site/index.html, the wall and the loop's outputs. Captions
carry the date, the hardware and the version, each checked against the recording.
"""

from __future__ import annotations

import pathlib
import re
import shutil
import sys
from dataclasses import dataclass
from html import escape

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import brand
from illustrations import PAGE, inject
from site_data import REPO, RUNS, run_url

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTS = (ROOT / "docs" / "assets" / "shots", ROOT / "site" / "assets" / "shots")
APP = ROOT / "docs" / "assets" / "app"

A1, A2 = "aws-l40s-2026-12-25", "aws-second-run-2026-12-25"
MAC = ("Apple M4 Max, 128 GB", "onpar 1.7.0")
GPU1 = ("NVIDIA L40S on EKS", "onpar 1.6.0")
GPU2 = ("on EKS", "onpar source tree before 1.7.0")

#: Private DNS names of the test cluster's nodes, cut at any length by the tables.
NODE = re.compile(r"ip-\d+-\d+-\d+-\d+[\w.]*")


@dataclass(frozen=True)
class Shot:
    id: str
    label: str
    group: str
    path: str
    #: Ranges of lines to show, each (first, last) as regexes, or None for the whole file.
    pick: tuple[tuple[str, str], ...] | None
    note: str
    where: tuple[str, str]
    cols: int = 92
    #: The title bar when the recording has no `$ command` line. A description, so
    #: it never claims a command nobody recorded.
    cmd: str = ""
    good: str = ""
    warn: str = ""
    bad: str = ""


SHOTS = (
    Shot("nvidia-smi", "The GPU", "gpu", f"{A1}/00-nvidia-smi.txt", None,
         "The card onpar was tested on, as its driver reports it.", GPU1,
         74, "nvidia-smi", good=r"NVIDIA L40S, 46068 MiB"),
    Shot("vllm-fixed", "vLLM loads, plan holds", "gpu", f"{A2}/63-vllm-memory.txt", None,
         "The corrected plan promised room for 8 full requests. vLLM reports 15.02.",
         ("NVIDIA L40S " + GPU2[0], GPU2[1]), 88, "vLLM engine log",
         good=r"17\.57 GiB|16\.06 GiB|492,066 tokens|15\.02x"),
    Shot("vllm-load", "32 streams on vLLM", "gpu", f"{A1}/10-load.txt",
         (("under load", "SLOs"), ("concurrency 32", "goodput")),
         "1,005.9 tokens per second in total, every request inside the limits.", GPU1,
         88, "onpar measure, load test",
         good=r"1005\.9 output tok/s|100% \(128/128\) met both SLOs"),
    Shot("sglang-load", "32 streams on SGLang", "gpu", f"{A1}/45-load.txt",
         (("under load", "SLOs"), ("concurrency 32", "goodput")),
         "The same model and card on a second engine: 1,003.7 tokens per second.", GPU1,
         88, "onpar measure, load test",
         good=r"1003\.7 output tok/s|100% \(128/128\) met both SLOs"),
    Shot("sglang-memory", "SGLang allocates memory", "gpu", f"{A1}/44-sglang-memory.txt",
         (("Load weight end", "Memory pool end"),),
         "Conversation memory came out at 32,742 bytes per token against 32,768 planned.", GPU1,
         92, "SGLang engine log",
         good=r"mem usage=17\.62 GB|#tokens: 171847, K size: 2\.62 GB, V size: 2\.62 GB"),
    Shot("four-l4-memory", "One model on four GPUs", "gpu", f"{A2}/73-multi-memory.txt", None,
         "The model does not fit on one L4, so onpar split it: 4.45 GiB on each of four.",
         ("4x NVIDIA L4 " + GPU2[0], GPU2[1]), 88, "vLLM engine log, four GPUs",
         good=r"4\.45 GiB|13\.33x"),
    Shot("four-l4-load", "Four GPUs under load", "gpu", f"{A2}/74-multi-load.txt",
         (("concurrency 8:", "goodput"), ("concurrency 32", "goodput")),
         "881.3 tokens per second at 32 streams across the four cards.",
         ("4x NVIDIA L4 " + GPU2[0], GPU2[1]), 80, "onpar measure, load test",
         good=r"356\.5 output tok/s|881\.3 output tok/s"),
    Shot("vllm-short", "The mistake it found", "no", f"{A1}/07-vllm-memory.txt",
         (("Model loading took", "Available KV"), ("GPU KV cache size", "Extended")),
         "The first plan promised room for 8 requests. vLLM had room for 4.92. Fixed in 1.7.0.",
         GPU1, 88, "vLLM engine log", bad=r"4\.92x", warn=r"17\.57 GiB"),
    Shot("kubectl-nodes", "Three nodes, two GPUs", "cluster", f"{A2}/50-nodes.txt", None,
         "The cluster as the plugin reads it: one CPU node, one L4, one L40S.",
         ("NVIDIA L4 and L40S " + GPU2[0], GPU2[1]), 82, "kubectl onpar nodes",
         good=r"nvidia +1 +\d+ GiB"),
    Shot("kubectl-plan", "A plan for a cluster", "cluster", f"{A2}/71-plan-multi.txt",
         (("engine ", "node "), ("memory_fraction", "tensor_parallel"), ("Planned=", "Planned=")),
         "The operator picks the engine, the node and the split. The recording cuts long lines.",
         ("4x NVIDIA L4 " + GPU2[0], GPU2[1]), 88, "kubectl onpar plan",
         good=r"tensor_parallel +4|Planned=True"),
    Shot("workloads", "The operator at work", "cluster", f"{A2}/75-iw-final.txt", None,
         "Two workloads at the end of the run: one ready, one whose pod was gone.",
         ("NVIDIA L4 nodes " + GPU2[0], GPU2[1]), 104, "workload status",
         good=r"\bTrue\b", bad=r"\bFalse\b"),
    Shot("chat", "It answers", "cluster", f"{A1}/26-chat.txt", None,
         "One chat request, answered by the pod the operator created.", GPU1, 60,
         "one chat request", good=r"'Billing'"),
    Shot("timesliced", "A shared GPU, flagged", "no", f"{A1}/31-plan-timesliced.txt",
         (("warnings", "time-slicing"),),
         "Four pods on one card share its memory. The plan says so before you find out.",
         GPU1, 88, "kubectl onpar plan", warn=r"Memory is NOT isolated"),
    Shot("fit", "What fits this Mac", "mac", "fit.txt",
         (("M4 Max", "usable for"), ("model  ", "gpt-oss 120B"), ("Qwen3 30B-A3B", "Qwen3 30B-A3B"),
          ("NOT FEASIBLE", "Llama 3.3")),
         "19 of 28 models fit at this load. The speed column is an estimate.", MAC, 96,
         good=r"Apache-2\.0 OK", bad=r"NOT FEASIBLE|\d+ GB over", warn=r"~tok/s"),
    Shot("explain", "The arithmetic, shown", "mac", "fit-explain.txt",
         (("weights   30", "headroom"), ("~60 tok/s", "~60 tok/s"), ("verdict", "verdict")),
         "Every figure can be opened up and checked by hand.", MAC, 82,
         good=r"FITS", warn=r"~60 tok/s single-stream  \(roofline estimate, not measured\)"),
    Shot("run", "The engine's own command", "mac", "run-dry.txt",
         (("MODEL", "SPEED"), ("RUN", "llama-server")),
         "What onpar would start. It is the engine's own command and runs without onpar.", MAC, 96,
         good=r"llama-server", warn=r"\(roofline estimate, not measured\)"),
    Shot("observe", "Capturing requests", "mac", "observe.txt",
         (("In your request path", "point your"),),
         "Start-up of the capture gateway. No request was sent in this recording.", MAC, 96,
         good=r"In your request path from now until Ctrl-C, and not after"),
    Shot("distill", "Requests become tasks", "mac", "distill.txt",
         (("197 captures", "12 agent"),
           ("free text · <=1k context #1", "free text · <=1k context #4")),
         "197 requests from a script that imitates a support product, sorted into 7 tasks.",
         MAC, 92, good=r"7 task shapes"),
    Shot("receipt", "The receipt", "mac", "receipt.txt",
         (("Migration receipt", "issued"), ("Proven at", "Movable")),
         "One of seven tasks cleared the bar, so one fifth of the traffic may move.", MAC, 80,
         good=r"100% \[91%–100%\]|Movable: 20%"),
    Shot("not-proven", "Not enough evidence", "no", "receipt.txt",
         (("NOT PROVEN", "free text · <=1k context #1"),
           ("free text · <=1k context #2", "context #2")),
         "Twelve perfect answers out of twelve, and it still will not call that proof.", MAC, 96,
         bad=r"NOT PROVEN either way", warn=r"needs \d+ to clear the bar"),
    Shot("hold", "Migration on hold", "no", "migrate-step.txt",
         (("migration to", "Rollback is not"),),
         "A real migration attempt. It has held at every look so far.", MAC, 84,
         bad=r"HOLD", warn=r"currently shadow"),
    Shot("measure-refused", "A number, rejected", "no", "measure.txt",
         (("median", "measured is"), ("NOT A MEASUREMENT", "NOT A MEASUREMENT"),
          ("The roofline estimate stands", "it — written")),
         "The machine was busy, so onpar refused to call its own result a measurement.", MAC, 72,
         bad=r"NOT A MEASUREMENT", warn=r"roofline +118\.59 tok/s +estimate"),
    Shot("cannot-meet", "A target it cannot meet", "no", "build-cannot-meet.txt",
         (("CANNOT MEET", "inter-token"),),
         "Asked for a reply speed the memory cannot deliver, it says no and says why.", MAC, 78,
         bad=r"CANNOT MEET", warn=r"Roofline estimate, not measured"),
    Shot("guard", "Still good?", "mac", "guard.txt",
         (("receipt still", "receipt still"), ("nothing", "nothing")),
         "The guard re-checks a receipt after the model or the engine changes.", MAC, 60,
         good=r"receipt still holds"),
)  # fmt: skip

#: (file, label, what it shows). Real screens of `onpar ui` at 1.8.0.
SCREENS = (
    ("home-dark", "Say what you want", "The app's home screen with a plan waiting to be run."),
    ("explore-dark", "Pick a model", "Every model onpar knows, sized for this computer."),
    ("deploy-dark", "Start it", "One model running, and the memory it takes."),
    ("optimize-dark", "Tune it", "The Mac was busy, so onpar refused its own speed test."),
    ("use-dark", "Use it", "One prompt, one reply, timed."),
    ("cost-light", "Price it", "The cost screen, in the light theme."),
)

# --- drawing ----------------------------------------------------------------------

FS, LH, PAD, BAR_H = 13, 20, 22, 38
CW = 0.605 * FS  # advance of the monospace faces in the stack, within 2%


def lines_of(shot: Shot) -> tuple[list[str], str]:
    """The recorded lines this capture shows, and the command above them."""
    raw = (RUNS / shot.path).read_text().splitlines()
    cmd = shot.cmd
    if raw and raw[0].startswith("$ "):
        cmd = cmd or raw[0][2:]
        raw = raw[1:]
    # The recorder's own footer is caption material, not program output.
    raw = [ln.rstrip() for ln in raw if not ln.startswith("# recorded ")]
    if shot.pick is None:
        picked = raw
    else:
        picked, at = [], 0
        for first, last in shot.pick:
            a = next((i for i in range(at, len(raw)) if re.search(first, raw[i])), None)
            assert a is not None, f"{shot.id}: no line matches {first!r} in {shot.path}"
            b = next((i for i in range(a, len(raw)) if re.search(last, raw[i])), None)
            assert b is not None, f"{shot.id}: no line matches {last!r} after {first!r}"
            if any(ln.strip() for ln in raw[at:a]):
                picked.append("…")
            picked += raw[a : b + 1]
            at = b + 1
        if any(ln.strip() for ln in raw[at:]):
            picked.append("…")
    while picked and not picked[0].strip():
        picked.pop(0)
    while picked and not picked[-1].strip():
        picked.pop()
    indent = min((len(x) - len(x.lstrip()) for x in picked if x.strip() and x != "…"), default=0)
    picked = [x if x == "…" else x[indent:] for x in picked]
    return [NODE.sub(lambda m: "[node]".ljust(len(m.group()), " "), x) for x in picked], cmd


def wrap(line: str, cols: int) -> list[str]:
    """Wrap as a terminal would, at a space where there is one."""
    out = []
    while len(line) > cols:
        cut = line.rfind(" ", cols // 2, cols)
        cut = cut if cut > 0 else cols
        out.append(line[:cut])
        line = "    " + line[cut:].lstrip()
    return [*out, line]


def paint(line: str, shot: Shot) -> str:
    """The line as tspans, with the parts the caption talks about picked out."""
    rules = [(getattr(shot, k), k) for k in ("bad", "warn", "good") if getattr(shot, k)]
    if line == "…":
        return '<tspan class="d">…</tspan>'
    if not rules:
        return escape(line)
    spans = sorted((m.start(), m.end(), k) for rx, k in rules for m in re.finditer(rx, line))
    out, at = "", 0
    for a, b, k in spans:
        if a < at:
            continue
        out += escape(line[at:a]) + f'<tspan class="{k}">{escape(line[a:b])}</tspan>'
        at = b
    return out + escape(line[at:])


def draw(shot: Shot) -> str:
    raw, cmd = lines_of(shot)
    body = [w for ln in raw for w in wrap(ln, shot.cols)]
    text = "\n".join(raw)
    for k in ("good", "warn", "bad"):
        rx = getattr(shot, k)
        assert not rx or re.search(rx, text), f"{shot.id}: {k}={rx!r} is not in the recording"
    title = wrap(cmd, shot.cols - 8)[0] + ("…" if len(cmd) > shot.cols - 8 else "")
    w = round(shot.cols * CW + PAD * 2)
    h = BAR_H + PAD + len(body) * LH + PAD - 6
    d = brand.DARK
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'role="img" aria-label="{escape(shot.label)}: {escape(shot.note)}">',
        "<style>text{font:13px ui-monospace,'SF Mono',Menlo,'DejaVu Sans Mono',monospace;"
        f"fill:{d['ink']};white-space:pre}}.d{{fill:{d['ink2']}}}.good{{fill:{d['accent']}}}"
        f".warn{{fill:{d['amber']}}}.bad{{fill:{d['red']}}}</style>",
        f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="12" fill="{d["surface"]}" '
        f'stroke="{d["line"]}"/>',
        f'<path d="M1 {BAR_H}H{w - 1}" stroke="{d["line"]}"/>',
        brand.small_mark(PAD, 11, 16),
        f'<text class="d" x="{PAD + 24}" y="24">{escape(title)}</text>',
    ]
    for i, ln in enumerate(body):
        if ln.strip():
            y = BAR_H + PAD + 8 + i * LH
            out.append(f'<text x="{PAD}" y="{y}" xml:space="preserve">{paint(ln, shot)}</text>')
    return "".join(out) + "</svg>\n"


# --- the wall -----------------------------------------------------------------------


def date_of(path: str) -> str:
    text = path + (RUNS / path).read_text()
    m = re.search(r"2026-\d\d-\d\d", text)
    assert m, f"{path}: no date in the recording or its folder"
    return m.group()


def tile(src: str, w: int, h: int, label: str, group: str, cap: str, meta: str, link: str,
         link_text: str) -> str:  # fmt: skip
    return (
        f'<li class="shot" data-group="{group}"><figure><button type="button" class="zoom" '
        f'aria-label="Enlarge: {escape(label)}">'
        f'<img src="{src}" alt="{escape(cap)}" width="{w}" height="{h}" loading="lazy" '
        f'decoding="async"></button><figcaption><b>{escape(label)}</b>'
        f'<span class="cap">{escape(cap)} <i>{escape(meta)}</i> '
        f'<a href="{link}">{link_text}</a></span></figcaption></figure></li>'
    )


def wall() -> str:
    terms = {}
    for s in SHOTS:
        svg = draw(s)
        w, h = map(int, re.search(r'width="(\d+)" height="(\d+)"', svg).groups())
        hw, ver = s.where
        masked = " Node names masked." if NODE.search((RUNS / s.path).read_text()) else ""
        terms[s.id] = tile(
            f"assets/shots/term-{s.id}.svg", w, h, s.label, s.group, s.note,
            f"{date_of(s.path)} · {hw} · {ver}. Rendered from the recorded output.{masked}",
            run_url(s.path), "Raw recording",
        )  # fmt: skip
    apps = [
        tile(f"assets/shots/app-{f}.png", 1440, 900, label, "app", cap,
             "2026-12-25 · Apple M4 Max, 128 GB · onpar 1.8.1. Screenshot.",
             f"{REPO}/blob/main/docs/assets/app/{f}.png", "Original")
        for f, label, cap in SCREENS
    ]  # fmt: skip
    # Alternate the two kinds near the top, so the wall opens on both.
    order: list[str] = []
    rest = [terms[s.id] for s in SHOTS]
    for i in range(max(len(apps), len(rest))):
        order += apps[i : i + 1] + rest[2 * i : 2 * i + 2]
    return f'<ul class="wall" id="wall">{"".join(order)}</ul>'


#: The recorded GPU runs above the wall: (capture, the figure in it, digits, unit).
STRIP = (
    ("vllm-load", r"aggregate +([\d.]+) output tok/s", 0, "tokens/s", "vLLM"),
    ("sglang-load", r"aggregate +([\d.]+) output tok/s", 0, "tokens/s", "SGLang"),
    ("four-l4-load", r"aggregate +([\d.]+) output tok/s", 0, "tokens/s", "vLLM, split"),
    ("vllm-fixed", r"([\d.]+)x", 1, "full requests fit", "vLLM"),
)


def strip() -> str:
    """Four figures, each read out of the capture it opens."""
    out = ""
    for name, rx, digits, unit, engine in STRIP:
        shot = next(s for s in SHOTS if s.id == name)
        text = "\n".join(lines_of(shot)[0])
        value = float(re.findall(rx, text)[-1])
        out += (
            f'<li><button type="button" class="proofcard glow" data-open="term-{name}.svg">'
            f'<b data-count="{value:.{digits}f}">{value:,.{digits}f}</b><span>{unit}</span>'
            f"<i>{escape(shot.where[0].replace(' on EKS', ''))} · {engine}</i></button></li>"
        )
    return f'<ul class="strip">{out}</ul>'


#: The loop's seven stops: which capture and which recorded lines each one shows.
STOPS = {
    "capture": "observe",
    "sort": "distill",
    "size": "explain",
    "prove": "receipt",
    "run": "run",
    "move": "hold",
    "guard": "guard",
}


#: Stops that also have a screen in the app.
STOP_SCREENS = {"size": "explore-dark", "run": "deploy-dark"}


def stop_picture(stop: str) -> str:
    shot = next(s for s in SHOTS if s.id == STOPS[stop])
    w, h = map(int, re.search(r'width="(\d+)" height="(\d+)"', draw(shot)).groups())
    out = (
        f'<button type="button" class="zoom" aria-label="Enlarge the recorded output">'
        f'<img src="assets/shots/term-{shot.id}.svg" alt="{escape(shot.note)}" '
        f'width="{w}" height="{h}" loading="lazy"></button>'
    )
    if f := STOP_SCREENS.get(stop):
        cap = next(c for g, _, c in SCREENS if g == f)
        out += (
            '<button type="button" class="zoom" aria-label="Enlarge the app screen">'
            f'<img src="assets/shots/app-{f}.png" alt="{escape(cap)}" width="1440" height="900" '
            'loading="lazy"></button>'
        )
    return out


def main() -> None:
    import xml.etree.ElementTree as ET

    for out in OUTS:
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("term-*.svg"):
            old.unlink()
    for s in SHOTS:
        svg = draw(s)
        ET.fromstring(svg)
        assert not NODE.search(svg) and "/Users/" not in svg, f"{s.id}: private name in a capture"
        for out in OUTS:
            (out / f"term-{s.id}.svg").write_text(svg)
    for f, _, _ in SCREENS:
        shutil.copyfile(APP / f"{f}.png", OUTS[1] / f"app-{f}.png")
    if PAGE.exists() and "<!-- gen:wall -->" in PAGE.read_text():
        inject(PAGE, "wall", wall())
        inject(PAGE, "strip", strip())
        for stop in STOPS:
            inject(PAGE, f"stop-{stop}", stop_picture(stop))
    print(f"shots: {len(SHOTS)} captures, {len(SCREENS)} app screens")


if __name__ == "__main__":
    main()
