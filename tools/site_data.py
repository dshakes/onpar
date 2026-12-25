#!/usr/bin/env python3
"""Generate the data the landing page and the course draw, from onpar's own code and recordings.

``site/assets/learn/learn.json`` feeds the course at ``site/learn/``: the same
solver, the planner, the interval arithmetic and excerpts of the recordings in
``docs/guide/_runs``.

    fit-explorer.json   every sizing, as `onpar fit` prints it (the lab reads it)
    data/crew.json      a real `crew.conduct` run for every machine and goal
    data/memory.json    weights, KV cache and overhead for the memory explorer
    data/proof.json     the per-task intervals of the recorded `onpar prove` run, with
                        the interval function's answer for n right out of n, and the
                        gate's own stages
    data/replay.json    the recorded guided start, line for line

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
import tempfile
import textwrap
from datetime import UTC, datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "assets" / "fit-explorer.json"
LEARN_OUT = ROOT / "site" / "assets" / "learn" / "learn.json"
RUNS = ROOT / "docs" / "guide" / "_runs"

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


# --- the course (site/learn/) ---------------------------------------------------

LEARN_CONTEXTS = [2_048, 4_096, 8_192, 16_384, 32_768, 65_536, 131_072]
LEARN_MACHINES = ("cpu-64", "m4-pro-48", "m4-max-128", "rtx-4090", "l40s", "h100", "h100-x4")
#: One of each shape: dense, big dense, mixture of experts, hybrid, latent attention.
LEARN_MODELS = (
    "llama-3.1-8b",
    "qwen3.5-9b",
    "qwen3-30b-a3b",
    "qwen3-32b",
    "gemma-4-31b",
    "llama-3.3-70b",
    "deepseek-v3",
)
LEARN_QUANTS = ("fp16", "q8", "q4")
#: Published by the model's own config; the catalogue stores only `kv_heads`.
#: The same figure `onpar learn intermediate 1` uses.
QWEN3_32B_ATTENTION_HEADS = 64
WILSON_ITEMS, WILSON_MISSES = 120, 8
LEARN_GOALS = (
    ("a support agent with tool calls for 20 people", "m4-max-128"),
    ("a private chat assistant for one person", "m1-16"),
    ("a coding assistant for 200 engineers with 128k context", "m1-16"),
)
#: Lesson 13: how far below the bar, in points, and how many captured answers.
TRAIN_GAPS = (2, 5, 8, 12, 15, 20, 30, 35, 40, 50)
TRAIN_HAVE = (0, 50, 150, 200, 1000, 5000)
#: Lesson 15: three kinds of accelerator, and the plain processor.
CHIP_MACHINES = (
    "tpu-v5e-8",
    "tpu-v6e-8",
    "tpu-v5p-4",
    "h100",
    "mi300x",
    "m4-max-128",
    "cpu-64",
)
CHIP_MODELS = ("llama-3.1-8b", "llama-3.3-70b", "deepseek-v3")
CHIP_CONTEXT = 32_768
ENGINE_MACHINES = ("m4-max-128", "h100", "mi300x", "rx-7900-xtx", "cpu-64", "tpu-v5e-8")

_L40S, _EKS = "aws-l40s-2026-12-25", "aws-second-run-2026-12-25"
_MAC = "Apple M4 Max, 128 GB"
#: lesson -> captures: (caption, recording, first line, last line, command or None).
#: The lines are matched in the recording and copied, so an excerpt cannot be typed.
CAPTURES: dict[str, list[tuple[str, str, str, str, str | None]]] = {
    "model": [(_MAC, "learn-1.txt", "Qwen3.5 122B", "Just the weights", None)],
    "tokens": [
        (
            "NVIDIA L40S, vLLM 0.35.0",
            f"{_L40S}/10-load.txt",
            "concurrency 1:",
            "aggregate",
            "onpar measure --load 1,4,16,32",
        )
    ],
    "memory": [
        (_MAC, "fit-explain.txt", "Qwen3 30B", "headroom", None),
        ("NVIDIA L40S", f"{_L40S}/00-nvidia-smi.txt", "name, memory", "NVIDIA L40S", "nvidia-smi"),
        (
            "NVIDIA L40S, vLLM starting up",
            f"{_EKS}/63-vllm-memory.txt",
            "Model loading took",
            "GPU KV cache size",
            "vllm serve Qwen/Qwen3.5-9B",
        ),
    ],
    "attention": [
        (
            "NVIDIA L40S",
            f"{_L40S}/05-explain.txt",
            "Qwen3.5 9B",
            "8 of 32 layers",
            "onpar fit --explain qwen3.5-9b --context 32k --concurrency 8",
        ),
        (
            "NVIDIA L40S, SGLang 1.0.1 starting up",
            f"{_L40S}/44-sglang-memory.txt",
            "Mamba Cache is allocated",
            "KV Cache is allocated",
            None,
        ),
    ],
    "quantisation": [
        (
            "NVIDIA L40S, before the fix: 8 bits planned",
            f"{_L40S}/05-explain.txt",
            "Qwen3.5 9B",
            "weights",
            "onpar fit --explain qwen3.5-9b --context 32k --concurrency 8",
        ),
        (
            "The same card: vLLM loaded 16 bits",
            f"{_L40S}/07-vllm-memory.txt",
            "Model loading took",
            "Model loading took",
            None,
        ),
        (
            "NVIDIA L40S, after the fix: 16 bits planned",
            f"{_EKS}/60-fit.txt",
            "model   ",
            "Qwen3.5 4B",
            "onpar fit --context 32k --concurrency 8",
        ),
    ],
    "speed": [
        (
            "NVIDIA L40S, vLLM 0.35.0: accepted",
            f"{_L40S}/09-measure.txt",
            "sample 1",
            "report it as",
            "onpar measure",
        ),
        (
            f"{_MAC}: refused, the machine was busy",
            "measure.txt",
            "sample 1",
            "the machine was busy before",
            None,
        ),
    ],
    "batching": [
        (
            "NVIDIA L40S, vLLM 0.35.0",
            f"{_L40S}/10-load.txt",
            "concurrency 32:",
            "goodput",
            "onpar measure --load 1,4,16,32",
        )
    ],
    "caching": [(_MAC, "distill.txt", "12 agent sessions", "~56% of prompt", None)],
    "drafting": [
        (
            "NVIDIA L40S on Kubernetes",
            f"{_L40S}/22-kubectl-onpar-plan.txt",
            "speculative        eagle3",
            "concurrency 8 leaves",
            "kubectl onpar plan",
        ),
        (
            "The same plan, further down",
            f"{_L40S}/22-kubectl-onpar-plan.txt",
            "gaps",
            "· speculative",
            None,
        ),
    ],
    "engines": [
        (_MAC, "run-dry.txt", "MODEL ", "llama-server", None),
        (
            "NVIDIA L40S split four ways on Kubernetes",
            f"{_L40S}/31-plan-timesliced.txt",
            "warnings",
            "· time-slicing",
            "kubectl onpar plan",
        ),
    ],
    "proof": [
        (_MAC, "receipt.txt", "Migration receipt", "Movable:", None),
        (_MAC, "migrate.txt", "migration to", "currently shadow", None),
    ],
    "training": [
        (
            "onpar.posttrain, on made-up scores: it advises, it never trains",
            "learn-posttrain.txt",
            "made-up scores",
            "source: captured traffic",
            None,
        )
    ],
    "adapters": [
        (
            "onpar.plan, on a made-up fleet: the flags vLLM is given",
            "learn-lora.txt",
            "made-up fleet",
            "--enable-lora",
            None,
        )
    ],
    "accelerators": [
        (
            "One 70B model against every chip in the list",
            "where-70b.txt",
            "hardware  ",
            "- slow",
            None,
        ),
        ("The same run, further down", "where-70b.txt", "WILL NOT RUN", "TPU v5e", None),
    ],
    "kernels": [
        (_MAC, "kernel.txt", "wrote fused-rmsnorm/pyproject.toml", "4. measure throughput", None),
    ],
}


def _excerpt(name: str, first: str, last: str) -> str:
    """Lines of a recording from the one holding `first` to the next holding `last`."""
    lines = (RUNS / name).read_text().splitlines()
    a = next((i for i, ln in enumerate(lines) if first in ln), None)
    if a is None:
        raise ValueError(f"{name}: no line contains {first!r}")
    b = next((i for i, ln in enumerate(lines[a:], a) if last in ln), None)
    if b is None:
        raise ValueError(f"{name}: no line after {first!r} contains {last!r}")
    # A server log's "(EngineCore pid=…) INFO … [file:line]" prefix is noise here;
    # the page says prefixes are cut and links the whole file.
    cut = [
        re.sub(r"^(\(\w+ pid=\d+\) INFO [\d-]+ [\d:]+ |\[[\d: -]+PID\d+\] )(\[[^\]]+\] )?", "", ln)
        for ln in lines[a : b + 1]
    ]
    return textwrap.dedent("\n".join(cut)).strip("\n")


def _capture(row: tuple[str, str, str, str, str | None]) -> dict:
    caption, name, first, last, command = row
    # Most cluster recordings hold the output only. The page shows the command that
    # produces it as a comment, and says it is not part of the recording.
    recorded = command is None
    if command is None:
        head = (RUNS / name).read_text().split("\n", 1)[0]
        command = head[2:] if head.startswith("$ ") else ""
    return {
        "caption": caption,
        "date": "2026-12-25",
        "file": f"docs/guide/_runs/{name}",
        "cmd": command,
        "cmd_recorded": recorded,
        "text": _excerpt(name, first, last),
    }


def _load_levels() -> list[dict]:
    """The L40S load test, read out of its recording."""
    text = (RUNS / _L40S / "10-load.txt").read_text()
    pat = (
        r"concurrency (\d+):.*?TTFT ms\s+p50 (\d+).*?ITL ms\s+p50 ([\d.]+)"
        r".*?tok/s/req\s+p50 ([\d.]+).*?aggregate\s+([\d.]+)"
    )
    keys = ("streams", "ttft_ms", "itl_ms", "each", "all")
    rows = [
        dict(zip(keys, map(float, m.groups()), strict=True)) for m in re.finditer(pat, text, re.S)
    ]
    if [r["streams"] for r in rows] != [1, 4, 16, 32]:
        raise ValueError(f"10-load.txt no longer holds four levels: {rows}")
    return rows


def _train_advice() -> dict:
    """`posttrain.recommend` over the lesson's two sliders: what it says to do, and why.

    10,000 made-up answers a cell, so each gap is a proven one; the answer depends only
    on the gap and on how many real answers were captured.
    """
    from onpar.posttrain import MIN_EXAMPLES_PER_CLUSTER, PLAUSIBLE_GAP, recommend
    from onpar.prove import gate
    from onpar.prove.equivalence import CandidateReport, ClusterScore
    from onpar.prove.receipt import issue
    from onpar.prove.stats import wilson

    grid = {}
    for gap in TRAIN_GAPS:
        right = round((gate.DEFAULT_EQUIVALENCE_BAR - gap / 100) * 10_000)
        score = ClusterScore("work", "work", 1.0, wilson(right, 10_000), 0)
        receipt = issue(
            CandidateReport("open", (score,)), incumbent="paid", issued="", eval_set="0" * 64
        )
        for have in TRAIN_HAVE:
            rec = recommend(receipt, {"work": have})
            if len(rec.recipes) + len(rec.stay) != 1:
                raise ValueError(f"no single answer for gap {gap}, {have} examples: {rec}")
            grid[f"{gap}/{have}"] = (
                str(rec.recipes[0].method) if rec.recipes else "stay",
                rec.recipes[0].steps[0] if rec.recipes else rec.stay[0][1],
            )
    return {
        "gaps": TRAIN_GAPS,
        "have": TRAIN_HAVE,
        "grid": grid,
        "floor": MIN_EXAMPLES_PER_CLUSTER,
        "plausible": round(100 * PLAUSIBLE_GAP),
    }


def _lora_plans() -> dict:
    """What the planner caps a batch at, for 1 to 8 adapters and 1 to 8 requests at once."""
    from onpar import plan
    from onpar.engines import VLLM_LORA_RANKS, LoraFleet, Setting
    from onpar.hardware_catalog import get

    def cap(adapters: int, users: int) -> int:
        fleet = LoraFleet(tuple((f"a{i}", f"/a{i}") for i in range(adapters)))
        req = plan.Requirements(plan.Workload.INTERACTIVE, users, lora=fleet)
        return (
            plan.plan(get("h100").to_hardware(), req).get(Setting.LORA_FLEET).value.max_concurrent
        )

    return {
        "ranks": VLLM_LORA_RANKS,
        "loads_at": {r: LoraFleet(max_rank=r).vllm_rank() for r in (4, 8, 16, 20, 32, 48, 64)},
        "cap": [[cap(a, u) for u in range(1, 9)] for a in range(1, 9)],
    }


def _chips() -> dict:
    """Where `onpar where` puts three models, on one host of each kind."""
    from onpar import catalog, plan
    from onpar import fit as F
    from onpar.hardware_catalog import get

    fits = {}
    for mid in CHIP_MODELS:
        spots = {p.profile_id: p for p in F.where(catalog.get(mid), CHIP_CONTEXT, 1)}
        for hid in CHIP_MACHINES:
            p = spots[hid]
            fits[f"{hid}/{mid}"] = {
                "ok": p.feasible,
                "engine": str(p.fit.engine) if p.fit else "",
                "quant": p.fit.quant if p.fit else "",
                "need": round(p.fit.total_bytes / GB, 1) if p.fit else None,
                "reason": p.reason or "",
            }
    return {
        "context": CHIP_CONTEXT,
        "models": [
            {
                "id": m,
                "name": catalog.get(m).name,
                "fp16": round(catalog.get(m).weight_bytes("fp16") / GB, 1),
            }
            for m in CHIP_MODELS
        ],
        "machines": [
            {
                "id": i,
                "name": get(i).name,
                "kind": get(i).kind,
                "chips": get(i).devices,
                "each": get(i).memory_gb,
                "usable": round(get(i).to_hardware().usable_bytes / GB, 1),
                "experimental": get(i).kind == "tpu"
                and not any(g in get(i).name.lower() for g in plan.TPU_RECOMMENDED),
            }
            for i in CHIP_MACHINES
        ],
        "fits": fits,
    }


def learn() -> dict:
    """Every number the course shows, from the code that owns it."""
    sys.path.insert(0, str(ROOT / "src"))

    from dataclasses import replace

    from onpar import catalog, crew, plan
    from onpar import fit as F
    from onpar.hardware_catalog import get
    from onpar.kernels import ENTRY_POINT_GROUPS
    from onpar.launch import ENGINE_HARDWARE
    from onpar.prove import gate
    from onpar.prove.stats import samples_needed, wilson

    def gb(n: float) -> float:
        return round(n / GB, 3)

    hw = {i: get(i).to_hardware() for i in LEARN_MACHINES}
    models = {i: catalog.get(i) for i in LEARN_MODELS}
    any_hw = hw["h100"]

    machines = [
        {
            "id": i,
            "name": get(i).name,
            "kind": h.kind,
            "total": get(i).total_memory_gb,
            "usable": gb(h.usable_bytes),
            "bw": h.bandwidth_gbps,
            "eff": F.bandwidth_efficiency(h.kind),
        }
        for i, h in hw.items()
    ]
    rows = []
    for m in models.values():
        by_q = {q: F.solve(m, q, any_hw, 2048, 1) for q in LEARN_QUANTS}
        rows.append(
            {
                "id": m.id,
                "name": m.name,
                "params": m.params_b,
                "active": m.active_b,
                "layers": m.layers,
                "scheme": m.kv_scheme,
                "per_tok": m.kv_bytes_per_token(),
                "weights": {q: gb(f.weight_bytes) for q, f in by_q.items()},
                "overhead": {q: gb(f.overhead_bytes) for q, f in by_q.items()},
                # per request, one figure per LEARN_CONTEXTS entry
                "kv": [gb(m.kv_bytes(c)) for c in LEARN_CONTEXTS],
            }
        )
    # The most requests that fit, and the roofline, per machine/model/precision/context.
    grid = {
        f"{hi}/{mi}/{q}": [
            [
                F.max_concurrency(m, q, h, c),
                round(F.solve(m, q, h, c, 1).tokens_per_sec or 0, 1),
            ]
            for c in LEARN_CONTEXTS
        ]
        for hi, h in hw.items()
        for mi, m in models.items()
        for q in LEARN_QUANTS
    }

    qwen, ds, gemma, moe = (
        models[k] for k in ("qwen3-32b", "deepseek-v3", "gemma-4-31b", "qwen3-30b-a3b")
    )
    heads = QWEN3_32B_ATTENTION_HEADS
    wrong_heads = replace(qwen, kv_heads=heads)
    wrong_mla = replace(ds, kv_scheme="gqa")
    wrong_layers = replace(
        gemma, kv_full_layers=None, kv_window=0, kv_full_heads=None, kv_full_head_dim=None
    )

    def pair(right: catalog.ModelSpec, wrong: catalog.ModelSpec, **extra: object) -> dict:
        return {
            "model": right.name,
            "right_tok": right.kv_bytes_per_token(),
            "wrong_tok": wrong.kv_bytes_per_token(),
            "right": [gb(right.kv_bytes(c)) for c in LEARN_CONTEXTS],
            "wrong": [gb(wrong.kv_bytes(c)) for c in LEARN_CONTEXTS],
            **extra,
        }

    four_ways = {
        "moe": {
            "model": moe.name,
            "total": moe.params_b,
            "active": moe.active_b,
            "right": gb(moe.weight_bytes("q8")),
            "wrong": gb(replace(moe, params_b=moe.active_b).weight_bytes("q8")),
        },
        "gqa": pair(qwen, wrong_heads, heads=heads, kv_heads=qwen.kv_heads),
        "mla": pair(ds, wrong_mla, wide=2 * ds.kv_heads * ds.head_dim, latent=ds.kv_lora_rank or 0),
        "hybrid": pair(
            gemma,
            wrong_layers,
            layers=gemma.layers,
            full=gemma.kv_full_layers,
            window=gemma.kv_window,
        ),
    }

    # [low, high] in tenths of a percent: wilson[misses][items - 1]
    intervals = [
        [
            [round(1000 * w.low), round(1000 * w.high)]
            for n in range(1, WILSON_ITEMS + 1)
            for w in [wilson(max(n - miss, 0), n)]
        ]
        for miss in range(WILSON_MISSES + 1)
    ]
    bar = gate.DEFAULT_EQUIVALENCE_BAR
    clears = [
        next((n for n in range(1, WILSON_ITEMS + 1) if wilson(max(n - k, 0), n).low > bar), None)
        for k in range(WILSON_MISSES + 1)
    ]
    if clears[0] != samples_needed(1, 1, bar):
        raise ValueError(f"two answers for a flawless run: {clears[0]}")

    picks = {}
    for i in ENGINE_MACHINES:
        for work in ("interactive", "batch"):
            for n in (1, 8, 64):
                for shared in (0, 0.9):
                    for schema in (False, True):
                        req = plan.Requirements(
                            plan.Workload(work), n, prefix_sharing=shared, structured_output=schema
                        )
                        p = plan.plan(get(i).to_hardware(), req)
                        key = f"{i}/{work}/{n}/{int(shared > 0)}/{int(schema)}"
                        picks[key] = str(p.engine)

    crews = []
    with tempfile.TemporaryDirectory() as tmp:
        for goal, machine in LEARN_GOALS:
            h = get(machine).to_hardware()
            run = crew.conduct(goal, hw=h, home=pathlib.Path(tmp), persist=False)
            crews.append(
                {
                    "goal": goal,
                    "machine": get(machine).name,
                    "events": [
                        [e.role, e.type, e.name, _plain(e.value), e.kind, e.source, e.why]
                        for e in run.events
                        if e.role != "conductor"
                    ],
                }
            )

    l40s, nine = hw["l40s"], models["qwen3.5-9b"]
    est = F.solve(nine, "fp16", l40s, 152, 1, "vllm").tokens_per_sec
    return {
        "meta": {
            "version": _version(),
            "generated": datetime.now(UTC).strftime("%Y-%m-%d"),
            "tps_note": "roofline estimate, not measured",
        },
        "knobs": {
            "overhead_fraction": F.OVERHEAD_FRACTION,
            "overhead_floor_gb": F.OVERHEAD_FLOOR / GB,
            "quant_bits": {q: catalog.QUANT_BITS[q] for q in LEARN_QUANTS},
            "bar": bar,
            "ladder": [[s.phase, s.percent] for s in gate.LADDER],
            "error_margin": gate.ERROR_RATE_MARGIN,
            "latency_ratio": gate.LATENCY_REGRESSION_RATIO,
            "min_health": gate.MIN_HEALTH_SAMPLES,
            "max_draft_users": plan.MAX_SPEC_DECODE_CONCURRENCY,
            "prefix_floor": plan.PREFIX_CACHING_FLOOR,
            "prefix_radix": plan.PREFIX_SHARING_FOR_RADIX,
            "prefill_chunk": plan.PREFILL_CHUNK_TOKENS,
        },
        "contexts": LEARN_CONTEXTS,
        "machines": machines,
        "models": rows,
        "grid": grid,
        "four_ways": four_ways,
        "wilson": intervals,
        "clears": clears,
        "load": _load_levels(),
        "measured": {
            "machine": "l40s",
            "model": "qwen3.5-9b",
            "tps": float(_find(f"{_L40S}/09-measure.txt", r"median\s+([\d.]+) tok/s")),
            "estimate": round(est or 0, 1),
        },
        "engines": {
            "machines": [
                {"id": i, "name": get(i).name, "kind": get(i).kind} for i in ENGINE_MACHINES
            ],
            "runs_on": {str(e): list(k) for e, k in ENGINE_HARDWARE.items()},
            "picks": picks,
        },
        "crew": crews,
        "train": _train_advice(),
        "lora": _lora_plans(),
        "chips": _chips(),
        "plugins": {str(k): v for k, v in ENTRY_POINT_GROUPS.items()},
        "captures": {k: [_capture(c) for c in v] for k, v in CAPTURES.items()},
    }


def _find(name: str, pattern: str) -> str:
    m = re.search(pattern, (RUNS / name).read_text())
    if not m:
        raise ValueError(f"{name}: nothing matches {pattern!r}")
    return m.group(1)


def _plain(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.1f}"
    if isinstance(value, list):
        return f"{len(value)}: " + ", ".join(map(str, value)) if value else "none"
    return "" if value is None else str(value)


def write(payload: dict, out: pathlib.Path = OUT) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, separators=(",", ":"))
    out.write_text(text)
    print(f"  {out.name}  {len(text) / 1024:.0f} KB  →  {out.parent.relative_to(ROOT)}/")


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
    "free text #1": "Writing, group 1",
    "free text #2": "Writing, group 2",
    "free text #3": "Writing, group 3",
    "free text #4": "Writing, group 4",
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
    from onpar.prove.gate import LADDER
    from onpar.prove.stats import wilson

    return {
        # How the range narrows when every answer is right: [answers, low end in %].
        "perfect": [[n, round(wilson(n, n).low * 100)] for n in (5, 10, 20, 40, 80, 160)],
        "stages": [s.percent for s in LADDER],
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
                f'<span class="ok">Ran<span class="sr"> on it: {escape(what)}</span></span></a>'
            )
        else:
            small.append(
                f'<li tabindex="{-1 if small else 0}" '
                f'aria-label="{name}, {usable} GB usable. Sized, not run on.">'
                f'{use}<span class="tip">{name}<i>{usable} GB usable</i></span></li>'
            )
    # The third shape in the recordings is a node of four L4s, not a catalogue row.
    path = "aws-second-run-2026-12-25/73-multi-memory.txt"
    assert (RUNS / path).read_text().count("Worker_TP") >= 4
    big.append(
        f'<a class="hw-run" href="{run_url(path)}"><svg class="ill" aria-hidden="true">'
        '<use href="#i-gpus"/></svg><b>4× NVIDIA L4</b>'
        '<span class="ok">Ran<span class="sr"> on it</span></span></a>'
    )
    return (
        f'<div class="hw-big">{"".join(big)}</div>\n'
        f'<ul class="hw-small" aria-label="{len(small)} more machines sized from the catalogue" '
        f'data-sum="{len(small)} more it can size"'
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
                '<span class="ok"><span class="sr">Run</span></span></a></li>'
            )
        else:
            out.append(
                f'<li><div><b>{name}</b><span>{what}</span><span class="no">Not run</span>'
                "</div></li>"
            )
    return f'<ul class="engines t">{"".join(out)}</ul>'


def bento(mem: dict, pro: dict) -> str:
    """The "what you get" tiles. Each one is finished here with real figures and carries
    the rest of its series in `data-steps`, so the page animates without a request."""
    from html import escape

    mid, model = "rtx-5090", "gpt-oss-20b"
    m = next(x for x in mem["machines"] if x["id"] == mid)
    mod = next(x for x in mem["models"] if x["id"] == model)
    ci = MEM_CONTEXTS.index(32_768)
    steps = []
    for ni, conc in enumerate(MEM_CONCURRENCY):
        g = m["engine"]
        e = g[ci * len(MEM_CONCURRENCY) + ni] if len(g) > 1 else g[0]
        w, over = mod["parts"][e]["q4"]
        steps.append([conc, *(round(x, 1) for x in (w, mod["kv"][ci][ni], over))])
    fits = [s for s in steps if sum(s[1:]) <= m["usable"]]
    assert fits and len(fits) < len(steps), "the tile should show a fit and a refusal"
    conc, w, k, over = fits[-1]
    top = max(sum(s[1:]) for s in steps)

    def js(x: object) -> str:
        return escape(json.dumps(x, separators=(",", ":")))

    def pct(x: float) -> str:
        return f"{100 * x / top:.1f}%"

    n, low = next(p for p in pro["perfect"] if p[1] >= pro["bar"])
    stages = pro["stages"]
    dial = "".join(
        f'<path class="d{" on" if i <= 2 else ""}" pathLength="100" d="M14 70A56 56 0 0 1 126 70" '
        f'stroke-dasharray="{max(b - a, 5) - 1.5:g} 200" stroke-dashoffset="{-a:g}"/>'
        for i, (a, b) in enumerate(zip([0, *stages[1:-1]], stages[1:], strict=True))
    )
    orbs = "".join(
        f'<svg class="ill" aria-hidden="true"><use href="#i-{r}"/></svg>'
        for r in ("profiler", "scout", "tuner", "critic")
    )
    tiles = (
        ("wide", "#memory", "Know it fits first",
         f'<div class="b-mem" data-steps="{js(steps)}" data-usable="{m["usable"]:g}" '
         f'data-top="{top:g}"><div class="b-bar"><i class="w" style="width:{pct(w)}"></i>'
         f'<i class="k" style="width:{pct(k)}"></i><i class="o" style="width:{pct(over)}"></i>'
         f'<s style="left:{pct(m["usable"])}"></s></div><p><b>{conc} at once</b> '
         f'<span>{w + k + over:.1f} of {m["usable"]:g} GB</span></p></div>'
         f'<small>{escape(mod["name"].split(" (")[0])} on '
         f'{escape(m["name"].removeprefix("NVIDIA "))}</small>'),
        ("wide", "#proof", "Proof that tightens",
         f'<div class="b-proof" data-steps="{js(pro["perfect"])}" data-bar="{pro["bar"]}">'
         f'<div class="b-line"><i style="left:{low}%"></i><s style="left:{pro["bar"]}%"></s></div>'
         f'<p><b>{n} of {n} right</b> <span>at least {low}%</span></p></div>'
         f'<small class="t">95% interval, {pro["bar"]}% bar</small>'),
        ("", "learn/#agents", "Four agents, one plan",
         f'<div class="b-crew">{orbs}<em></em></div>'),
        ("", "#stop-move", "Move gradually",
         f'<div class="b-dial" data-steps="{js(stages)}"><svg viewBox="0 0 140 84" '
         f'aria-hidden="true">{dial}<path class="n" d="M70 70V26"/><circle cx="70" cy="70" '
         f'r="6"/></svg><b>{stages[2]}%</b></div>'),
        ("", "#install", "Stays on your machine",
         '<div class="b-home"><svg class="ill" aria-hidden="true"><use href="#i-laptop"/></svg>'
         "<em></em><em></em><em></em></div>"),
    )  # fmt: skip
    return (
        '<ul class="bento">'
        + "".join(
            f'<li class="{cls}"><a class="tile glow" href="{href}"><h3>{title}</h3>{body}</a></li>'
            for cls, href, title, body in tiles
        )
        + "</ul>"
    )


def replay() -> dict:
    """The recorded guided start. The page types it out; it does not write any of it."""
    path = "start-interactive.txt"
    *lines, foot = (RUNS / path).read_text().rstrip().split("\n")
    m = re.fullmatch(r"# recorded (\S+) on (.+) · (onpar \S+)", foot)
    assert m and lines[0] == "$ onpar" and not any("/Users/" in x for x in lines)
    while not lines[-1].strip():
        lines.pop()
    return {"lines": lines, "date": m[1], "on": m[2], "version": m[3], "source": run_url(path)}


def write_page_data() -> None:
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT / "tools"))
    from illustrations import PAGE, inject

    DATA.mkdir(parents=True, exist_ok=True)
    made = {"crew": crew(), "memory": memory(), "proof": proof(), "replay": replay()}
    for name, payload in made.items():
        text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        (DATA / f"{name}.json").write_text(text)
        print(f"  data/{name}.json  {len(text) / 1024:.0f} KB")
    if "<!-- gen:machines -->" in PAGE.read_text():
        inject(PAGE, "bento", bento(made["memory"], made["proof"]))
        inject(PAGE, "machines", machine_grid())
        inject(PAGE, "engines", engine_row())


if __name__ == "__main__":
    print("generating the site's data files:")
    write(generate())
    write_page_data()
    write(learn(), LEARN_OUT)
    print("done")
