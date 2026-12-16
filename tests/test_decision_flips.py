"""`onpar prove --versus`: which items two builds disagree on.

Synthetic items throughout. The cases that matter are the ones a plausible
mistake would get wrong: a count credited to the wrong build, an item one build
never answered treated as a failure, and a p-value printed over three flips.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from onpar import cli
from onpar.prove.collect import Collected
from onpar.prove.flips import MIN_DISCORDANT, compare, load_ledger
from onpar.prove.graders import EvalItem

GOOD, BAD = '{"a": 1}', "prose, not json"


def _item(n: int, cluster: str = "json", cand: str = GOOD) -> EvalItem:
    return EvalItem(f"i{n}", cluster, f"p{n}", GOOD, cand)


def _b(**replies: str) -> dict[str, Collected]:
    return {k: Collected(k, v) for k, v in replies.items()}


def test_a_flip_is_credited_to_the_build_that_passed():
    a_items = [_item(0, cand=GOOD), _item(1, cand=BAD), _item(2, cand=GOOD), _item(3, cand=BAD)]
    f = compare(a_items, _b(i0=BAD, i1=GOOD, i2=BAD, i3=BAD), a="q4", b="q8")
    # i0 and i2: A right, B wrong. i1: B right, A wrong. i3: both wrong.
    assert (f.only_a, f.only_b) == (2, 1)
    s = f.shapes[0]
    assert (s.both, s.neither) == (0, 1)
    assert s.ids_a == ("i0", "i2") and s.ids_b == ("i1",)
    assert "3 of 4 paired items changed verdict (2 only-q4 pass, 1 only-q8 pass)" in f.render()


def test_items_one_build_never_answered_are_left_out_and_counted_by_side():
    answered = [_item(0), _item(1), _item(2)]
    f = compare(
        answered, _b(i0=GOOD, i1=GOOD, i8=GOOD), a="q4", b="q8", eval_ids={"i0", "i1", "i2", "i8"}
    )
    assert f.paired == 2
    assert f.only_a_answered == 1  # i2: A answered, B did not
    assert f.only_b_answered == 1  # i8: B answered, A did not
    assert f.only_a == f.only_b == 0, "an unanswered item must not read as a failure"
    out = f.render()
    assert "1 answered only by q4" in out and "1 answered only by q8" in out


def test_too_few_flips_say_so_instead_of_printing_a_p_value():
    flipped = MIN_DISCORDANT - 1
    f = compare(
        [_item(n, cand=GOOD) for n in range(flipped)],
        _b(**{f"i{n}": BAD for n in range(flipped)}),
        a="q4",
        b="q8",
    )
    assert f.test is None and f.shapes[0].test is None
    assert "p=" not in f.render() and "too few" in f.render()


def test_enough_flips_get_the_exact_test():
    n = MIN_DISCORDANT
    f = compare(
        [_item(i, cand=GOOD) for i in range(n)],
        _b(**{f"i{i}": BAD for i in range(n)}),
        a="q4",
        b="q8",
    )
    assert f.test is not None and f.test.p_value == pytest.approx(2 / 2**n)


def test_only_shapes_with_a_flip_get_a_row_and_ids_are_capped():
    items = [_item(n, "moves") for n in range(12)] + [_item(100, "steady")]
    versus = _b(**{f"i{n}": BAD for n in range(12)}, i100=GOOD)
    out = compare(items, versus, a="q4", b="q8", names={"moves": "Moves"}).render()
    assert "Moves:" in out and "steady" not in out
    assert "i9" in out and "i10" not in out and "(+2 more)" in out


def test_nothing_paired_is_refused_with_the_counts():
    with pytest.raises(ValueError, match="nothing to pair") as e:
        compare([_item(0)], _b(i9=GOOD), a="q4", b="q8", eval_ids={"i0", "i9"})
    assert "1 only by q4" in str(e.value) and "1 only by q8" in str(e.value)


def test_the_same_label_twice_is_refused():
    with pytest.raises(ValueError, match="different label"):
        compare([_item(0)], _b(i0=GOOD), a="m", b="m")


def test_a_missing_or_empty_ledger_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no ledger"):
        load_ledger(str(tmp_path / "nope"))
    (tmp_path / "e.candidate.jsonl").write_text("")
    with pytest.raises(ValueError, match="no usable reply"):
        load_ledger(str(tmp_path / "e"))


# --- the CLI ---------------------------------------------------------------- #


def _evalset(tmp_path, n: int = 40) -> str:
    rows = [
        {
            "item_id": f"i{i}",
            "cluster": "json",
            "prompt": f"p{i}",
            "baseline": GOOD,
            "candidate": GOOD,
        }
        for i in range(n)
    ]
    path = tmp_path / "e.json"
    path.write_text(json.dumps({"items": rows, "shares": {"json": 1.0}}))
    return str(path)


def _ledger(tmp_path, replies: dict[str, str]) -> str:
    prefix = tmp_path / "other"
    rows = [{"key": f"k{k}", **dataclasses.asdict(Collected(k, v))} for k, v in replies.items()]
    (tmp_path / "other.candidate.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    return str(prefix)


def test_the_flag_adds_the_report_and_leaves_the_receipt_alone(tmp_path, capsys):
    ev = _evalset(tmp_path)
    plain, versus = tmp_path / "plain.json", tmp_path / "versus.json"
    base = ["prove", ev, "--candidate", "q4", "--issued", "2026-07-27"]
    assert cli.main([*base, "--out", str(plain)]) == 0
    capsys.readouterr()
    prefix = _ledger(tmp_path, {f"i{n}": BAD if n < 8 else GOOD for n in range(40)})
    assert cli.main([*base, "--out", str(versus), "--versus", prefix, "--versus-name", "q8"]) == 0
    out = capsys.readouterr().out
    assert "8 of 40 paired items changed verdict (8 only-q4 pass, 0 only-q8 pass)" in out
    assert plain.read_text() == versus.read_text(), "--versus changed the receipt"


def test_the_cli_exits_1_when_nothing_pairs(tmp_path, capsys):
    prefix = _ledger(tmp_path, {"elsewhere": GOOD})
    assert cli.main(["prove", _evalset(tmp_path), "--versus", prefix]) == 1
    assert "nothing to pair" in capsys.readouterr().err
