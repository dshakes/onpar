"""The incumbent noise floor: a disclosure printed beside the bar, never a gate.

Everything runs on synthetic items and a loopback stub. Nothing here has met a
live incumbent, and the floor is UNVERIFIED against one (ADR-0022).
"""

from __future__ import annotations

import json
import random
from dataclasses import replace

import pytest

from onpar import cli
from onpar.mcp import SERVER_INFO
from onpar.prove import EvalItem, suite
from onpar.prove.noise import DEFAULT_MARGIN, check_margin, noise_floor
from onpar.prove.receipt import Receipt
from onpar.prove.stats import Z_95, paired_difference
from test_collect import ok, stub

# --- the paired interval ---------------------------------------------------------


def test_paired_difference_by_hand():
    # n=40, b=4, c=2: p12=5/42, p21=3/42, centre=2/42, se=sqrt((8/42-(2/42)^2)/42)
    d = paired_difference(4, 2, 40)
    se = ((8 / 42 - (2 / 42) ** 2) / 42) ** 0.5
    assert d.point == pytest.approx(0.05)
    assert d.low == pytest.approx(2 / 42 - Z_95 * se) and d.high == pytest.approx(
        2 / 42 + Z_95 * se
    )
    assert "Bonett-Price" in d.method


def test_paired_difference_refuses_impossible_counts_and_names_them():
    with pytest.raises(ValueError, match="b=-1"):
        paired_difference(-1, 0, 5)
    with pytest.raises(ValueError, match="3\\+4 exceed n=5"):
        paired_difference(3, 4, 5)


def test_the_interval_does_not_collapse_when_nothing_is_discordant():
    d = paired_difference(0, 0, 30)
    assert d.low < 0 < d.high, "a Wald interval would be zero-width here"


@pytest.mark.parametrize(
    ("p_both", "p_only_a", "p_only_b", "n"),
    [
        (0.85, 0.05, 0.05, 40),  # small n, both near 0.9
        (0.80, 0.08, 0.04, 200),  # moderate n, a real gap
        (0.90, 0.02, 0.02, 400),  # large n, little discordance
    ],
)
def test_the_paired_interval_covers_the_true_gap(p_both, p_only_a, p_only_b, n):
    """Seeded simulation: >= 2000 trials, coverage >= 0.93 for a nominal 95%.

    If this fails the formula is wrong or mistranscribed; the fix is to report
    the numbers, not to nudge the interval until it passes.
    """
    rng = random.Random(20261216)
    truth = p_only_a - p_only_b
    trials, hit = 3000, 0
    for _ in range(trials):
        b = c = 0
        for _ in range(n):
            u = rng.random()
            if p_both <= u < p_both + p_only_a:
                b += 1
            elif p_both + p_only_a <= u < p_both + p_only_a + p_only_b:
                c += 1
        d = paired_difference(b, c, n)
        hit += d.low <= truth <= d.high
    assert hit / trials >= 0.93, f"coverage {hit / trials:.4f}"


# --- the three-way reading, at the boundaries -------------------------------------


def test_reading_at_the_margin_boundaries():
    from onpar.prove.stats import PairedDifference

    def d(low, high):
        return PairedDifference(50, 0, 0, 0.0, low, high)

    assert d(-0.04, 0.1).reading(0.05) == "non-inferior"
    assert d(-0.05, 0.1).reading(0.05) == "not proven", "lower bound AT -margin is not above it"
    assert d(-0.30, -0.06).reading(0.05) == "inferior"
    assert d(-0.30, -0.05).reading(0.05) == "not proven", "upper bound AT -margin is not below it"
    assert d(-0.30, 0.1).reading(0.05) == "not proven"
    assert paired_difference(0, 0, 0).reading(0.05) == "not proven"


# --- the floor ------------------------------------------------------------------


def _set(n, *, rerun_ok, cand_ok=None, cluster="qa", recorded="alpha"):
    rec = [EvalItem(f"{cluster}{i}", cluster, "p", recorded, "") for i in range(n)]
    cand_ok = n if cand_ok is None else cand_ok
    got = [
        replace(
            r,
            baseline="alpha" if i < rerun_ok else "beta",
            candidate="alpha" if i < cand_ok else "beta",
        )
        for i, r in enumerate(rec)
    ]
    return rec, got


def test_floor_counts_the_incumbents_agreement_with_its_own_recording():
    rec, got = _set(20, rerun_ok=17, cand_ok=20)
    (s,) = noise_floor(rec, got, bar=0.9).shapes
    assert (s.floor.passed, s.floor.total) == (17, 20)
    assert (s.candidate.passed, s.gap.only_first, s.gap.only_second) == (20, 3, 0)


def test_a_bar_above_the_floors_upper_bound_is_warned_and_a_reachable_one_is_not():
    rec, got = _set(60, rerun_ok=30)  # floor ~50% [37-63]
    assert "no candidate can clear" in noise_floor(rec, got, bar=0.9).render()
    rec, got = _set(60, rerun_ok=58)  # floor 97%
    assert "no candidate can clear" not in noise_floor(rec, got, bar=0.9).render()


def test_items_without_a_recorded_answer_or_a_fresh_reply_are_left_out_and_counted():
    rec = [
        EvalItem("a", "qa", "p", "", ""),  # nothing recorded
        EvalItem("b", "qa", "p", "alpha", ""),  # fresh reply failed
        EvalItem("c", "qa", "p", "alpha", ""),
        EvalItem("d", "qa", "p", "alpha", ""),  # candidate empty on both sides: ungraded? no
    ]
    got = [
        EvalItem("c", "qa", "p", "alpha", "alpha"),
        EvalItem("d", "qa", "p", "alpha", "alpha"),
    ]
    nf = noise_floor(rec, got, failed=["b"], bar=0.9)
    assert (nf.no_recorded, nf.no_fresh, nf.paired) == (1, 1, 2)
    assert "left out, not scored" in nf.render()


def test_nothing_to_compare_says_so_instead_of_inventing_a_rate():
    rec = [EvalItem("a", "qa", "p", "", "")]
    nf = noise_floor(rec, [], bar=0.9)
    assert nf.shapes == () and "nothing to compare" in nf.render()


def test_margin_is_validated_naming_the_value():
    for bad in (0.0, 1.0, -0.1, float("nan"), True):
        with pytest.raises(ValueError, match="margin"):
            check_margin(bad)
    assert DEFAULT_MARGIN == 0.05
    with pytest.raises(ValueError, match="1.5"):
        noise_floor([], [], margin=1.5, bar=0.9)


# --- end to end: stubbed endpoints, receipt untouched -------------------------------


def _eval_file(tmp_path, n=12):
    rows = [
        {"item_id": f"i{i}", "cluster": "qa", "prompt": f"q{i}", "baseline": f"ans{i}"}
        for i in range(n)
    ]
    path = tmp_path / "evals.json"
    path.write_text(json.dumps({"items": rows, "shares": {"qa": 1.0}}))
    return path


def test_prove_prints_the_floor_and_the_receipt_is_the_one_it_would_have_issued(tmp_path, capsys):
    path = _eval_file(tmp_path)

    # The incumbent re-run repeats 9 of 12 recorded answers; the candidate all.
    def incumbent(prompt, _nth):
        n = int(prompt[1:])
        return ok(f"ans{n}" if n < 9 else "different")

    def candidate(prompt, _nth):
        return ok(f"ans{int(prompt[1:])}")

    with stub(incumbent) as (inc, _), stub(candidate) as (cand, _):
        argv = [
            "prove", str(path), "--issued", "2026-12-16", "--json",
            "--candidate-endpoint", cand, "--incumbent-endpoint", inc,
        ]  # fmt: skip
        assert cli.main(argv) in (0, 1)
        first = capsys.readouterr()
        assert cli.main([*argv, "--margin", "0.3"]) in (0, 1)
        second = capsys.readouterr()

    assert "INCUMBENT NOISE FLOOR" in first.err and "9/12" not in first.out
    assert "non-inferior" in second.err or "not proven" in second.err
    # The margin is a reading, not an input to anything the receipt holds.
    assert first.out == second.out

    # And the receipt is exactly what `suite` issues over the same collected items.
    items = [
        EvalItem(f"i{i}", "qa", f"q{i}", f"ans{i}" if i < 9 else "different", f"ans{i}")
        for i in range(12)
    ]
    direct = suite(
        items, shares={"qa": 1.0}, issued="2026-12-16", traffic_captures=12,
        tool_version=SERVER_INFO["version"],
    )  # fmt: skip
    assert Receipt.from_json(first.out).digest() == direct.receipt.digest()


def test_without_an_incumbent_endpoint_nothing_is_printed_and_nothing_is_asked(tmp_path, capsys):
    path = _eval_file(tmp_path)
    with stub(lambda p, _n: ok(f"ans{int(p[1:])}")) as (cand, log):
        cli.main(["prove", str(path), "--issued", "2026-12-16", "--candidate-endpoint", cand])
    out = capsys.readouterr()
    assert "NOISE FLOOR" not in out.out + out.err and len(log) == 12


def test_a_bad_margin_is_a_usage_error():
    with pytest.raises(SystemExit) as e:
        cli.main(["prove", "x.json", "--margin", "0"])
    assert e.value.code == 2
