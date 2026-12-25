#!/usr/bin/env python3
"""Two parts of onpar that have a Python API and no command, run for the course.

    python3 tools/learn_sdk.py posttrain   # what to do about the work a model failed
    python3 tools/learn_sdk.py lora        # the server command for eight adapters

The inputs are made up and the output says so. What is real is the code that
answers: `onpar.posttrain.recommend` and `onpar.plan.plan`.
"""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from onpar import plan
from onpar.engines import LoraFleet
from onpar.hardware_catalog import get
from onpar.posttrain import recommend
from onpar.prove.equivalence import CandidateReport, ClusterScore
from onpar.prove.receipt import issue
from onpar.prove.stats import wilson


def posttrain() -> None:
    work = {"format": (860, 4000), "summarise": (770, 3000), "reason": (400, 5000)}
    scores = tuple(ClusterScore(n, n, 0.2, wilson(ok, 1000), 0) for n, (ok, _) in work.items())
    receipt = issue(
        CandidateReport("open-model", scores),
        incumbent="your-paid-model",
        issued="2026-12-25",
        eval_set="0" * 64,
    )
    print("made-up scores, out of 1,000 each, against a 90% bar:")
    print("  " + ", ".join(f"{n} {ok}" for n, (ok, _) in work.items()) + "\n")
    print(recommend(receipt, {n: have for n, (_, have) in work.items()}).render())


def lora() -> None:
    teams = tuple((f"team-{i}", f"/adapters/team-{i}") for i in range(1, 9))
    print("made-up fleet: 8 adapters, trained at rank 20, 6 requests at once, on one H100\n")
    p = plan.plan(
        get("h100").to_hardware(),
        plan.Requirements(plan.Workload.INTERACTIVE, 6, lora=LoraFleet(teams, max_rank=20)),
    )
    print(p.get(plan.Setting.LORA_FLEET).why + "\n")
    argv, _ = p.command("Qwen/Qwen3-32B")
    print(" ".join(argv[argv.index("--enable-lora") :]))


if __name__ == "__main__":
    {"posttrain": posttrain, "lora": lora}[sys.argv[1]]()
