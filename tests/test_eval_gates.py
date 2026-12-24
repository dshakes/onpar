"""Two eval upgrades that can only say no.

ADR-0028: an advance may also be required to read non-inferior to the
incumbent's own re-run. ADR-0029: a shape shown to be off par can stop being
asked. Neither can move traffic that the bar alone would have held.

Everything runs on synthetic items and a loopback stub. Neither has met a live
endpoint.
"""

from __future__ import annotations

import itertools
import json
import math
import random
from datetime import date

import pytest

from onpar import cli, migrate
from onpar.prove.equivalence import ClusterScore
from onpar.prove.gate import Action, Health, Reading, Stage, decide
from onpar.prove.receipt import Receipt
from onpar.prove.stats import (
    FUTILITY_ALPHA,
    FUTILITY_STAKES,
    futile,
    futility_log_wealth,
    paired_difference,
    wilson,
)
from test_collect import ok, stub
from test_migrate import _prover, _rows

# --- the futility test --------------------------------------------------------------


def _first_stop(rng: random.Random, p: float, bar: float, n: int) -> int | None:
    """The item at which `futile` first fires, looking after every item."""
    top = 1.0 / (1.0 - bar)
    logs = [0.0] * len(FUTILITY_STAKES)
    passed = 0
    for t in range(1, n + 1):
        x = rng.random() < p
        passed += x
        for j, stake in enumerate(FUTILITY_STAKES):
            logs[j] += math.log(1.0 - stake * top * (x - bar))
        peak = max(logs)
        wealth = peak + math.log(sum(math.exp(v - peak) for v in logs) / len(logs))
        if futile(passed, t, wealth, bar):
            return t
    return None


@pytest.mark.parametrize("bar", [0.8, 0.9, 0.95])
def test_a_shape_exactly_on_the_bar_is_falsely_stopped_under_five_percent(bar):
    # Looking after every one of 400 items is the worst case for a stopping
    # rule: 400 chances to stop. Measured about 2% at each bar.
    rng = random.Random(20261224)
    trials = 3000
    stopped = sum(_first_stop(rng, bar, bar, 400) is not None for _ in range(trials))
    assert stopped / trials < FUTILITY_ALPHA, stopped / trials


def test_a_clearly_failing_shape_stops_within_a_few_dozen_items():
    rng = random.Random(7)
    at = sorted(_first_stop(rng, 0.6, 0.9, 400) or 401 for _ in range(1000))
    assert at[len(at) // 2] <= 20 and at[int(len(at) * 0.95)] <= 60, (at[500], at[950])


def test_the_incremental_wealth_is_the_function_under_test():
    seq = [True, False, True, True, False, False, True, False]
    top = 10.0
    by_hand = sum(math.prod(1.0 - s * top * (x - 0.9) for x in seq) for s in FUTILITY_STAKES) / len(
        FUTILITY_STAKES
    )
    assert math.exp(futility_log_wealth(seq, 0.9)) == pytest.approx(by_hand)


def test_futile_needs_the_bet_the_interval_and_enough_items():
    all_fail = futility_log_wealth([False] * 8, 0.9)
    assert futile(0, 8, all_fail, 0.9)
    assert not futile(0, 7, all_fail, 0.9), "seven items is underpowered"
    assert not futile(0, 8, math.log(19.9), 0.9), "the bet has not won"
    # 30 of 40 has an interval reaching 86%: against a 0.85 bar it is not
    # wholly below, however much the bet has won.
    assert wilson(30, 40).high > 0.85
    assert not futile(30, 40, 99.0, 0.85)


@pytest.mark.parametrize("bad", [0.0, 1.0, -0.1, 1.5, float("nan"), True])
def test_a_bar_that_is_not_a_fraction_is_refused(bad):
    with pytest.raises(ValueError, match="bar"):
        futility_log_wealth([True], bad)


# --- the gate: a floor only ever takes an advance away ------------------------------


def _reading(name: str, passed: int, total: int, share: float = 1.0) -> Reading:
    return Reading(
        score=ClusterScore(name, name, share, wilson(passed, total), 0), judge_only=False
    )


def test_a_floor_never_changes_a_decision_except_advance_to_hold():
    stages = [(Stage("shadow", 0), None), (Stage("canary", 25), Health(100, 0))]
    evidence = [(40, 40), (38, 40), (30, 40), (2, 40), (3, 3), (0, 0)]
    gaps = [None, (0, 0, 60), (0, 0, 40), (0, 10, 40), (5, 0, 60), (0, 0, 0)]
    seen = set()
    for (stage, health), (k, n), gap in itertools.product(stages, evidence, gaps):
        readings = [_reading("a", k, n)]
        floor = {} if gap is None else {"a": paired_difference(*gap)}
        plain = decide(readings, stage, health=health)
        asked = decide(readings, stage, health=health, floor=floor)
        if asked.action is not plain.action:
            assert (plain.action, asked.action) == (Action.ADVANCE, Action.HOLD), (k, n, gap)
        elif plain.action is not Action.ADVANCE:
            assert asked.reason == plain.reason, "the floor spoke where it had no say"
        seen.add((plain.action, asked.action))
    assert (Action.ADVANCE, Action.ADVANCE) in seen and (Action.ADVANCE, Action.HOLD) in seen
    assert (Action.ROLL_BACK, Action.ROLL_BACK) in seen


def test_every_live_cluster_must_read_non_inferior_and_a_pinned_one_need_not():
    readings = [_reading("a", 40, 40, 0.5), _reading("b", 40, 40, 0.5)]
    good = paired_difference(0, 0, 60)
    held = decide(readings, Stage("shadow", 0), floor={"a": good})
    assert held.action is Action.HOLD and held.clusters == ("b",), held.render()
    moved = decide(readings, Stage("shadow", 0), floor={"a": good}, pinned=frozenset({"b"}))
    assert moved.action is Action.ADVANCE, moved.render()


def test_the_reason_names_the_inferior_cluster_before_the_unproven_one():
    readings = [_reading("a", 40, 40, 0.5), _reading("b", 40, 40, 0.5)]
    floor = {"a": paired_difference(0, 0, 40), "b": paired_difference(0, 10, 40)}
    d = decide(readings, Stage("shadow", 0), floor=floor)
    assert d.reason.startswith("b is") and ": inferior" in d.reason, d.reason
    assert set(d.clusters) == {"a", "b"}


def test_a_bad_margin_is_refused_only_when_a_floor_is_given():
    readings = [_reading("a", 40, 40)]
    assert decide(readings, Stage("shadow", 0), margin=7.0).action is Action.ADVANCE
    with pytest.raises(ValueError, match="margin"):
        decide(readings, Stage("shadow", 0), floor={}, margin=7.0)


def test_the_loop_holds_when_asked_for_a_floor_nobody_measured():
    args = dict(rows=_rows(n_text=400), prove=_prover(), today=date(2026, 8, 11))
    _, _, plain = migrate.step(migrate.State(candidate="cand", started="2026-08-11"), **args)
    _, run, asked = migrate.step(
        migrate.State(candidate="cand", started="2026-08-11"), **args, floor=dict
    )
    assert plain.action is Action.ADVANCE, "the fixture no longer advances; this test is vacuous"
    assert asked.action is Action.HOLD and run.proposed is None, asked.render()


# --- the commands -------------------------------------------------------------------


def _eval_file(tmp_path, shapes: dict[str, int]):
    rows = [
        {"item_id": f"{c}{i}", "cluster": c, "prompt": f"{c}{i}", "baseline": f"ans-{c}{i}"}
        for c, n in shapes.items()
        for i in range(n)
    ]
    shares = {c: 1 / len(shapes) for c in shapes}
    path = tmp_path / "evals.json"
    path.write_text(json.dumps({"items": rows, "shares": shares}))
    return path


def _echo(prompt, _nth):
    return ok(f"ans-{prompt}")


def test_require_non_inferior_changes_the_exit_code_and_not_the_receipt(tmp_path, capsys):
    path = _eval_file(tmp_path, {"qa": 200})

    # 190 of 200 clears a 90% bar. Against a re-run that repeats itself every
    # time it is five points behind, which is not shown to be within five.
    def candidate(prompt, _nth):
        return ok(f"ans-{prompt}" if int(prompt[2:]) < 190 else "different")

    with stub(_echo) as (inc, _), stub(candidate) as (cand, _):
        argv = [
            "prove", str(path), "--issued", "2026-12-24", "--json",
            "--candidate-endpoint", cand, "--incumbent-endpoint", inc,
        ]  # fmt: skip
        assert cli.main(argv) == 0
        plain = capsys.readouterr()
        assert cli.main([*argv, "--require-non-inferior"]) == 1
        asked = capsys.readouterr()
        assert cli.main([*argv, "--require-non-inferior", "--margin", "0.2"]) == 0
        loose = capsys.readouterr()

    assert "NON-INFERIORITY REQUIRED" not in plain.err
    assert "0 of 1 shape(s)" in asked.err and "held back: qa" in asked.err
    assert "1 of 1 shape(s)" in loose.err and "held back" not in loose.err
    assert plain.out == asked.out == loose.out, "the requirement reached the receipt"
    assert Receipt.from_json(asked.out).movable_share == pytest.approx(1.0)


@pytest.mark.parametrize("command", ["prove", "migrate"])
def test_require_non_inferior_without_an_incumbent_endpoint_is_a_usage_error(
    command, tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("ONPAR_HOME", str(tmp_path))
    path = _eval_file(tmp_path, {"qa": 4})
    argv = (
        ["prove", str(path), "--candidate-endpoint", "http://127.0.0.1:9/v1"]
        if command == "prove"
        else ["migrate", "--candidate", "c", "--capture", str(path), "--key", str(path)]
    )
    assert cli.main([*argv, "--require-non-inferior"]) == 2
    assert "--incumbent-endpoint" in capsys.readouterr().err


def test_stop_early_stops_asking_about_a_failing_shape_and_nothing_else(tmp_path, capsys):
    path = _eval_file(tmp_path, {"good": 40, "bad": 80})

    def candidate(prompt, _nth):
        return ok(f"ans-{prompt}" if prompt.startswith("good") else "wrong")

    with stub(candidate) as (cand, log):
        argv = ["prove", str(path), "--issued", "2026-12-24", "--candidate-endpoint", cand]
        assert cli.main(argv) == 0
        full, asked_full = capsys.readouterr().out, len(log)
        log.clear()
        assert cli.main([*argv, "--stop-early"]) == 0
        early, asked_early = capsys.readouterr().out, len(log)
        bad_asked = sorted(e["prompt"] for e in log if e["prompt"].startswith("bad"))

    assert asked_full == 120 and asked_early == 48, (asked_full, asked_early)
    assert "stopped early: bad after 8 of 80 items, at 0/8 graded" in early
    assert "stopped early" not in full
    # Which eight is decided by a hash of the id, not by the file's order.
    assert bad_asked != [f"bad{i}" for i in range(8)]
    # The passing shape reads the same either way, and the failing one is
    # still off par: fewer items, the same verdict.
    for out in (full, early):
        assert "Move 50% of traffic" in out, out
    assert "0% [0–32]" in early or "0% [0%–32%]" in early, early


def test_stop_early_never_stops_a_passing_shape(tmp_path, capsys):
    path = _eval_file(tmp_path, {"good": 64})
    with stub(_echo) as (cand, log):
        assert cli.main(["prove", str(path), "--candidate-endpoint", cand, "--stop-early"]) == 0
    assert len(log) == 64 and "stopped early" not in capsys.readouterr().out


def test_stop_early_issues_the_receipt_a_plain_run_issues_when_nothing_stops(tmp_path, capsys):
    path = _eval_file(tmp_path, {"good": 30, "also": 30})
    with stub(_echo) as (cand, _):
        argv = [
            "prove",
            str(path),
            "--issued",
            "2026-12-24",
            "--json",
            "--candidate-endpoint",
            cand,
        ]
        cli.main(argv)
        plain = capsys.readouterr().out
        cli.main([*argv, "--stop-early"])
        early = capsys.readouterr().out
    assert Receipt.from_json(plain).digest() == Receipt.from_json(early).digest()


@pytest.mark.parametrize(
    "extra, names",
    [
        ([], "--candidate-endpoint"),
        (
            [
                "--candidate-endpoint", "http://127.0.0.1:9/v1",
                "--judge-endpoint", "http://127.0.0.1:9/v1", "--judge-model", "j",
            ],
            "judge",
        ),
    ],
)  # fmt: skip
def test_stop_early_refuses_what_it_cannot_do_honestly(extra, names, tmp_path, capsys):
    path = _eval_file(tmp_path, {"qa": 4})
    assert cli.main(["prove", str(path), "--stop-early", *extra]) == 2
    assert names in capsys.readouterr().err


# --- generated containers publish on loopback ---------------------------------------


def test_no_generated_compose_file_or_run_script_publishes_on_every_interface(tmp_path):
    import re

    from onpar import host
    from test_box import build
    from test_host import survey

    texts = [c for n, c in build(tmp_path=tmp_path).files if n.endswith("docker-compose.yml")]
    option = host.find(survey(context=32_768, concurrency=4), "runpod")
    texts += [c for _, c in host.artifact(option, today="2026-07-28").files]
    assert len(texts) >= 4, len(texts)
    for text in texts:
        # A published port with no host address binds 0.0.0.0, and Docker
        # opens it past the host firewall.
        assert not re.search(r'(-p |- ")\d+:\d+', text), text
        assert re.search(r"127\.0\.0\.1:(\d+):\1", text), text


def test_migrate_holds_an_advance_the_re_run_does_not_support(monkeypatch, tmp_path, capsys):
    from onpar import core

    log, key = tmp_path / "captures.log", tmp_path / "capture.key"
    log.write_bytes(b"not read, only checked for existence")
    key.write_bytes(b"not read, only checked for existence")
    monkeypatch.setattr(core, "available", lambda: True)
    monkeypatch.setattr(core, "read_captures", lambda *a, **k: _rows(n_text=400))

    def run(*extra: str) -> str:
        with (
            stub(lambda _p, _n: ok("a summary")) as (cand, _),
            stub(lambda _p, _n: ok("a summary")) as (inc, _),
        ):
            code = cli.main(
                [
                    "migrate",
                    "--candidate",
                    "cand",
                    "--capture",
                    str(log),
                    "--key",
                    str(key),
                    "--state",
                    str(tmp_path / f"m{len(extra)}.json"),
                    "--candidate-endpoint",
                    cand,
                    "--incumbent-endpoint",
                    inc,
                    *extra,
                ]  # fmt: skip
            )
        assert code == 0
        return capsys.readouterr().out

    plain = run()
    asked = run("--require-non-inferior")
    tight = run("--require-non-inferior", "--margin", "0.005")
    assert "ADVANCE" in plain and "non-inferior" not in plain, plain
    assert "ADVANCE" in asked and "non-inferior to the incumbent's own re-run" in asked, asked
    assert "HOLD" in tight and "not proven" in tight and "widened" in tight, tight


def test_prove_keeps_one_shape_and_holds_another_and_says_which(tmp_path, capsys):
    """`prove` exits 0 when any shape is kept; `migrate` would hold on the same
    evidence, because a stage advances every live shape at once (ADR-0028)."""
    path = _eval_file(tmp_path, {"aa": 200, "bb": 200})

    def candidate(prompt, _nth):
        behind = prompt.startswith("bb") and int(prompt[2:]) >= 190
        return ok("different" if behind else f"ans-{prompt}")

    with stub(_echo) as (inc, _), stub(candidate) as (cand, _):
        code = cli.main(
            [
                "prove",
                str(path),
                "--issued",
                "2026-12-24",
                "--require-non-inferior",
                "--candidate-endpoint",
                cand,
                "--incumbent-endpoint",
                inc,
            ]  # fmt: skip
        )
    out = capsys.readouterr().out
    assert code == 0
    assert "1 of 2 shape(s)" in out and "held back: bb" in out and "held back: aa" not in out
