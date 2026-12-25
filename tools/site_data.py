#!/usr/bin/env python3
"""Generate the data the landing page draws, from onpar's own code and recordings.

    fit-explorer.json   every sizing, as `onpar fit` prints it (the lab reads it)
    data/crew.json      a real `crew.conduct` run for every machine and goal
    data/memory.json    weights, KV cache and overhead for the memory explorer
    data/proof.json     the per-task intervals of the recorded `onpar prove` run

and, between markers in site/index.html, the machine grid. The page only draws
these. It adds three of the solver's numbers together at most, and this script
checks that sum against the solver for every combination it publishes.

Run: ``python3 tools/site_data.py``
     or via ``python3 tools/diagrams.py`` (called from its __main__).
"""

from __future__ import annotations

import contextlib
import json
import pathlib
import re
import sys
from datetime import UTC, datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "assets" / "fit-explorer.json"

DATA = ROOT / "site" / "assets" / "data"
RUNS = ROOT / "docs" / "guide" / "_runs"
REPO = "https://github.com/dshakes/onpar"

CONTEXTS = [8_192, 32_768, 131_072]
CONCURRENCIES = [1, 8, 32]
GB = 1024**3


def _version() -> str:
    m = re.search(
        r'^version\s*=\s*"([^"]+)"',
        (ROOT / "pyproject.toml").read_text(),
        re.M,
    )
    if m:
        return m.group(1)
    # Fallback: try importlib.metadata (only works when the package is installed).
    try:
        import importlib.metadata

        return importlib.metadata.version("onpar")
    except Exception:
        return "unknown"


def generate() -> dict:
    """Return the full payload as a plain dict."""
    sys.path.insert(0, str(ROOT / "src"))

    from onpar import catalog as cat
    from onpar.fit import rank, recommend_runtime, size
    from onpar.hardware_catalog import PROFILES

    models = cat.load()
    model_idx: dict[str, int] = {m.id: i for i, m in enumerate(models)}

    profiles_out = [
        {
            "id": p.id,
            "name": p.name,
            "mem": p.total_memory_gb,
            # usable_gb: what the solver treats as the ceiling, so JS can
            # compute headroom without re-implementing the reservation maths.
            "usable": round(p.to_hardware().usable_bytes / GB, 1),
            "kind": p.kind,
        }
        for p in PROFILES
    ]

    models_out = [
        {
            "id": m.id,
            "name": m.name,
            "params": m.params_b,
            "lic": m.license,
            "ok": m.license_ok,
        }
        for m in models
    ]

    data: dict[str, dict] = {}
    for p in PROFILES:
        hw = p.to_hardware()
        for ctx in CONTEXTS:
            for conc in CONCURRENCIES:
                key = f"{p.id}/{ctx}/{conc}"

                # Runtime recommendation: what onpar run would actually start.
                rt_engine: str | None = None

                with contextlib.suppress(Exception):
                    rt_engine, _ = recommend_runtime(hw, ctx, conc)

                # Use rank() so the rejected-reason strings match exactly what
                # ``onpar fit`` prints.  For the bytes columns we need a second
                # solve pass on rejected models; that is one extra dict lookup,
                # not a re-implementation of the arithmetic.
                feasible, rejected = rank(hw, ctx, conc)

                rows: list[list] = []

                for f in feasible:
                    tps = round(f.tokens_per_sec) if f.tokens_per_sec else None
                    rows.append(
                        [
                            model_idx[f.model.id],
                            f.quant,
                            round(f.weight_bytes / GB, 1),
                            round(f.kv_bytes / GB, 1),
                            round(f.total_bytes / GB, 1),
                            True,
                            None,
                            tps,
                        ]
                    )

                for m, why in rejected:
                    probe = size(m, hw, ctx, conc)
                    rows.append(
                        [
                            model_idx[m.id],
                            probe.quant,
                            round(probe.weight_bytes / GB, 1),
                            round(probe.kv_bytes / GB, 1),
                            round(probe.total_bytes / GB, 1),
                            False,
                            why,
                            None,
                        ]
                    )

                entry: dict = {"rows": rows}
                if rt_engine is not None:
                    entry["rt"] = rt_engine
                data[key] = entry

    return {
        "meta": {
            "version": _version(),
            "generated": datetime.now(UTC).strftime("%Y-%m-%d"),
            # Invariant 6: every throughput figure carries its basis.
            "tps_note": "roofline estimate, not measured",
        },
        "profiles": profiles_out,
        "models": models_out,
        "contexts": CONTEXTS,
        "concurrencies": CONCURRENCIES,
        "data": data,
    }


def write(payload: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, separators=(",", ":"))
    OUT.write_text(text)
    kb = len(text) / 1024
    print(f"  fit-explorer.json  {kb:.0f} KB  →  site/assets/")


# --- the crew, for every machine and every goal --------------------------------

#: Goal chips: (use case it must be read as, chip label, drawing, the sentence).
#: The sentence is what `onpar crew "<goal>"` is given, word for word.
GOALS = (
    ("chat", "Support chat", "tokens", "a support chat assistant for 40 people"),
    ("agent", "Coding agent", "tuner", "a coding agent with tool calls for 8 developers"),
    ("rag", "Ask our documents", "kv", "answer questions over our documents for 40 people"),
    ("extraction", "Forms to data", "sort", "extract JSON from invoices"),
    ("voice", "Voice line", "profiler", "a voice line for phone calls, 8 callers at once"),
    ("completion", "Autocomplete", "run", "code autocomplete for 8 developers"),
    ("reasoning", "Hard problems", "scout", "step by step math reasoning for 5 analysts"),
    ("batch", "Overnight batch", "batch", "summarise reports in an overnight batch"),
    ("embeddings", "Search index", "tensor", "embeddings for search"),
)

#: The machines shown as chips. The rest of the catalogue is in the list beside them.
FEATURED = ("m4-max-128", "rtx-3060", "rtx-4090", "l40s", "h100-x4", "dgx-spark")

#: A profile is "run on it" only when a recording names it. id -> (file, a string
#: that must be in that file, what the badge says).
VERIFIED = {
    "m4-max-128": ("fit.txt", "M4 Max", "Sized, served, measured and proved on"),
    "l40s": ("aws-l40s-2026-12-25/00-nvidia-smi.txt", "NVIDIA L40S", "vLLM and SGLang load tests"),
    "l4": ("aws-second-run-2026-12-25/57-iw.txt", "NVIDIA-L4", "gpt-oss 20B through the operator"),
}

#: Engine -> the recording that shows it serving, or None.
ENGINES = {
    "vllm": ("aws-l40s-2026-12-25/10-load.txt", "GPU serving, Linux"),
    "sglang": ("aws-l40s-2026-12-25/45-load.txt", "GPU serving with shared prefixes"),
    "llama.cpp": ("measure.txt", "Any computer, any GPU maker"),
    "mlx": ("app-2026-12-25.txt", "Apple silicon"),
    "ollama": (None, "Already on many laptops"),
    "llm-d": (None, "Kubernetes, many replicas"),
    "vllm-tpu": (None, "Google TPU"),
}


def picture(p) -> str:
    """Which drawing stands for a profile. Generic device shapes, no vendor art."""
    if p.kind == "tpu":
        return "tpu"
    if p.id == "h200-x8":
        return "rack"
    if "-x" in p.id and p.id[-1].isdigit() and p.id.startswith("h"):
        return "gpus"
    if p.kind == "apple":
        return "minipc" if "ultra" in p.id else "laptop"
    if p.id.startswith(("rtx", "rx-", "arc")):
        return "gpu"
    if p.id.startswith("jetson"):
        return "board"
    if p.id.startswith("snapdragon"):
        return "laptop"
    if p.id.startswith(("dgx", "ryzen")):
        return "minipc"
    if p.kind == "cpu":
        return "tower"
    return "chip"


def crew() -> dict:
    """One real run of the four agents per machine and goal, events and all."""
    from onpar import catalog as cat
    from onpar.crew import conduct
    from onpar.hardware_catalog import PROFILES

    roles = ["conductor", "profiler", "scout", "tuner", "critic"]
    types = ["goal", "fact", "note", "block", "verdict"]
    kinds = ["", "computed", "estimate", "measured", "assumed"]
    words: dict[str, int] = {}

    def s(text: str) -> int:
        return words.setdefault(text, len(words))

    import tempfile

    runs = {}
    with tempfile.TemporaryDirectory() as tmp:  # no memory of earlier runs
        for p in PROFILES:
            hw = p.to_hardware()
            for use, _label, _pic, goal in GOALS:
                run = conduct(goal, hw=hw, home=pathlib.Path(tmp), persist=False)
                got = run.get("use case")
                # Embeddings are refused before a use case is anything but a word.
                assert got == use, f"{goal!r} was read as {got}, not {use}"
                rows = []
                for e in run.events:
                    if e.type == "goal":
                        continue
                    v = e.value
                    if isinstance(v, float):
                        v = round(v, 1)
                    if isinstance(v, str):
                        v = [s(v)]
                    elif isinstance(v, (list, tuple)):
                        v = [s(str(x)) for x in v]
                    rows.append(
                        [
                            roles.index(e.role),
                            types.index(e.type),
                            s(e.name),
                            v,
                            kinds.index(e.kind),
                            s(e.why),
                        ]
                    )
                runs[f"{p.id}/{use}"] = rows
    return {
        "meta": {"version": _version(), "generated": datetime.now(UTC).strftime("%Y-%m-%d")},
        "roles": roles,
        "types": types,
        "kinds": kinds,
        "machines": [
            {
                "id": p.id,
                "name": p.name,
                "usable": round(p.to_hardware().usable_bytes / GB, 1),
                "pic": picture(p),
                "chip": p.id in FEATURED,
            }
            for p in sorted(PROFILES, key=lambda p: (p.id not in FEATURED, p.name))
        ],
        "goals": [
            {"id": u, "label": label, "pic": pic, "goal": goal} for u, label, pic, goal in GOALS
        ],
        "models": {m.id: m.name for m in cat.load()},
        "words": list(words),
        "runs": runs,
    }


# --- the memory explorer ---------------------------------------------------------

MEM_CONTEXTS = [4_096, 8_192, 16_384, 32_768, 65_536, 131_072]
MEM_CONCURRENCY = [1, 2, 4, 8, 16, 32]


def memory() -> dict:
    """Weights, KV and overhead in GB, split so the page can add them.

    Checked here: for every machine, context, concurrency, model and precision,
    the three published parts give the solver's own verdict.
    """
    from onpar import catalog as cat
    from onpar.fit import loadable, recommend_runtime, solve
    from onpar.hardware_catalog import PROFILES

    models = cat.load()
    engines: list[str] = []
    profiles = []
    for p in PROFILES:
        hw = p.to_hardware()
        # The engine depends on the shape of the load as well as the machine.
        grid = []
        for ctx in MEM_CONTEXTS:
            for conc in MEM_CONCURRENCY:
                e = recommend_runtime(hw, ctx, conc)[0]
                if e not in engines:
                    engines.append(e)
                grid.append(engines.index(e))
        profiles.append(
            {
                "id": p.id,
                "name": p.name,
                "usable": hw.usable_bytes / GB,
                "pic": picture(p),
                "engine": grid if len(set(grid)) > 1 else grid[:1],
            }
        )
    any_hw = PROFILES[0].to_hardware()
    out_models = []
    for m in models:
        parts = {}
        for i, e in enumerate(engines):
            row = {}
            for q in loadable(m, e):
                f = solve(m, q, any_hw, 8_192, 1, e)
                row[q] = [f.weight_bytes / GB, f.overhead_bytes / GB]
            parts[i] = row
        kv = [
            [solve(m, m.quants[-1], any_hw, c, n).kv_bytes / GB for n in MEM_CONCURRENCY]
            for c in MEM_CONTEXTS
        ]
        out_models.append(
            {"id": m.id, "name": m.name, "max": m.max_context, "parts": parts, "kv": kv}
        )

    checked = 0
    for p, row in zip(PROFILES, profiles, strict=True):
        hw = p.to_hardware()
        for ci, ctx in enumerate(MEM_CONTEXTS):
            for ni, conc in enumerate(MEM_CONCURRENCY):
                g = row["engine"]
                e = g[ci * len(MEM_CONCURRENCY) + ni] if len(g) > 1 else g[0]
                for m, o in zip(models, out_models, strict=True):
                    for q, (w, over) in o["parts"][e].items():
                        f = solve(m, q, hw, ctx, conc, engines[e])
                        # Rounded as published, so a rounding flip would fail here.
                        parts = (w, o["kv"][ci][ni], over)
                        ours = sum(round(x, 3) for x in parts) <= round(row["usable"], 3)
                        assert ours == f.feasible, (p.id, ctx, conc, m.id, q)
                        checked += 1

    def trim(x):
        if isinstance(x, float):
            return round(x, 3)
        if isinstance(x, dict):
            return {k: trim(v) for k, v in x.items()}
        return [trim(v) for v in x] if isinstance(x, list) else x

    return {
        "meta": {"version": _version(), "checked": checked},
        "contexts": MEM_CONTEXTS,
        "concurrency": MEM_CONCURRENCY,
        "engines": engines,
        "machines": trim(profiles),
        "models": trim(out_models),
    }


# --- the recorded proof -------------------------------------------------------------

#: Everyday names for the recorded task shapes, for the page's Plain mode.
PLAIN = {
    "structured JSON": "Filling in structured data",
    "tool-calling (2 tools) · empty response": "Calling the right tool",
    "tools offered, unused · free text": "Answering without a tool",
    "free text #1": "Written answers, group 1",
    "free text #2": "Written answers, group 2",
    "free text #3": "Written answers, group 3",
    "free text #4": "Written answers, group 4",
}


def proof() -> dict:
    """The intervals `onpar receipt` printed, read from the recordings."""
    text = (RUNS / "receipt.txt").read_text()
    figures = json.loads((RUNS / "figures.json").read_text())
    share = {}
    for m in re.finditer(
        r"^  (\S.*?)\s+(\d+) sampled\s+([\d.]+)% of traffic$",
        (RUNS / "distill.txt").read_text(),
        re.M,
    ):
        share[m.group(1)] = float(m.group(3))
    proven = text.index("Proven at or above")
    tasks = []
    for m in re.finditer(
        r"· (.+? · <=1k context(?: #\d)?)\s+(\d+)% \[(\d+)%–(\d+)%\] over (\d+) items(.*)", text
    ):
        name = m.group(1).replace(" · <=1k context", "")
        needs = re.search(r"needs (\d+) to clear", m.group(6))
        tasks.append(
            {
                "name": name,
                "plain": PLAIN[name],
                "rate": int(m.group(2)),
                "low": int(m.group(3)),
                "high": int(m.group(4)),
                "n": int(m.group(5)),
                "needs": int(needs.group(1)) if needs else None,
                "share": share[m.group(1)],
                "proven": m.start() > proven,
            }
        )
    assert len(tasks) == figures["shapes"], (
        f"{len(tasks)} tasks parsed, {figures['shapes']} recorded"
    )
    assert sum(t["proven"] for t in tasks) == figures["proven"]
    bar = int(re.search(r"the (\d+)% bar", text).group(1))
    # Proven means the whole interval clears the bar; the page draws exactly that.
    assert all((t["low"] >= bar) == t["proven"] for t in tasks)
    tasks.sort(key=lambda t: (not t["proven"], -t["low"]))
    return {
        "bar": bar,
        "incumbent": figures["incumbent"],
        "candidate": figures["candidate"],
        "movable": figures["movable_pct"],
        "requests": figures["captures"],
        "digest": figures["digest"],
        "recorded": figures["recorded"],
        "tasks": tasks,
    }


# --- the machine grid, as HTML -------------------------------------------------------


def run_url(path: str) -> str:
    return f"{REPO}/blob/main/docs/guide/_runs/{path}"


def machine_grid() -> str:
    """One cell per catalogue profile, sized cells for the ones onpar has run on."""
    from html import escape

    from onpar.hardware_catalog import PROFILES

    for pid, (path, must, _) in VERIFIED.items():
        assert must in (RUNS / path).read_text(), f"{pid}: {path} does not name {must}"
        assert any(p.id == pid for p in PROFILES), pid
    big, small = [], []
    for p in PROFILES:
        usable = f"{p.to_hardware().usable_bytes / GB:.0f}"
        name = escape(p.name)
        use = f'<svg class="ill" aria-hidden="true"><use href="#i-{picture(p)}"/></svg>'
        if p.id in VERIFIED:
            path, _, what = VERIFIED[p.id]
            big.append(
                f'<a class="hw-run" href="{run_url(path)}">{use}<b>{name}</b>'
                f'<span class="ok">Run on it</span><span class="sr">{escape(what)}</span></a>'
            )
        else:
            small.append(
                f'<li tabindex="0" aria-label="{name}, {usable} GB usable. Sized, not run on.">'
                f'{use}<span class="tip">{name}<i>{usable} GB usable</i></span></li>'
            )
    # The third shape in the recordings is a node of four L4s, not a catalogue row.
    path = "aws-second-run-2026-12-25/73-multi-memory.txt"
    assert (RUNS / path).read_text().count("Worker_TP") >= 4
    big.append(
        f'<a class="hw-run" href="{run_url(path)}"><svg class="ill" aria-hidden="true">'
        '<use href="#i-gpus"/></svg><b>4× NVIDIA L4</b><span class="ok">Run on it</span></a>'
    )
    return (
        f'<div class="hw-big">{"".join(big)}</div>\n'
        f'<ul class="hw-small" aria-label="{len(small)} more machines sized from the catalogue" '
        f'data-sum="{len(small)} more machines it can size"'
        ">"
        f"{''.join(small)}</ul>"
    )


def engine_row() -> str:
    from onpar.engines import adapter_for
    from onpar.plan import Engine

    names = [e.value for e in Engine if adapter_for(e.value) is not None]
    assert set(names) == set(ENGINES), f"engines changed: {sorted(set(names) ^ set(ENGINES))}"
    out = []
    for name, (path, what) in ENGINES.items():
        if path:
            assert (RUNS / path).exists(), path
            out.append(
                f'<li><a href="{run_url(path)}"><b>{name}</b><span>{what}</span>'
                '<span class="ok">Run</span></a></li>'
            )
        else:
            out.append(
                f'<li><div><b>{name}</b><span>{what}</span><span class="no">Not run yet</span>'
                "</div></li>"
            )
    return f'<ul class="engines">{"".join(out)}</ul>'


def write_page_data() -> None:
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT / "tools"))
    from illustrations import PAGE, inject

    DATA.mkdir(parents=True, exist_ok=True)
    for name, payload in (("crew", crew()), ("memory", memory()), ("proof", proof())):
        text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        (DATA / f"{name}.json").write_text(text)
        print(f"  data/{name}.json  {len(text) / 1024:.0f} KB")
    if "<!-- gen:machines -->" in PAGE.read_text():
        inject(PAGE, "machines", machine_grid())
        inject(PAGE, "engines", engine_row())


if __name__ == "__main__":
    print("generating the page's data:")
    write(generate())
    write_page_data()
    print("done")
