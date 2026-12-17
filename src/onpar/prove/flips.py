"""Decision flips: which items two builds of one model disagree on.

Two builds can post the same headline rate and still get different items right:
q4 against q8, one engine against another, a serving flag on and off. A rate
hides that, so this pairs the two answer sets item by item, grades both with the
same deterministic graders, and counts who passes what.

The replies of the second build come from a recorded ledger
(`PREFIX.candidate.jsonl`, written by `--resume`). Nothing here asks an endpoint.
Both builds are judged against the incumbent's recorded answers, so a flip says
"these builds differ here", not "this one is wrong in production".
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from ..term import printable
from .collect import Collected, _load_resume
from .graders import EvalItem, grade
from .stats import McNemar, mcnemar

#: Fewest discordant pairs for which an exact two-sided test can reach p < 0.05
#: at all. With 5 the most lopsided split, 5-0, gives p = 0.0625. Below this a
#: printed p-value would be a number that cannot mean anything.
MIN_DISCORDANT = 6
SHOWN_IDS = 10


@dataclass(frozen=True, slots=True)
class ShapeFlips:
    """One task shape: how the two builds' verdicts line up."""

    cluster: str
    name: str
    both: int
    only_a: int
    only_b: int
    neither: int
    #: Item ids only A passes, and only B passes, in eval-set order.
    ids_a: tuple[str, ...] = ()
    ids_b: tuple[str, ...] = ()

    @property
    def paired(self) -> int:
        return self.both + self.only_a + self.only_b + self.neither

    @property
    def flipped(self) -> int:
        return self.only_a + self.only_b

    @property
    def test(self) -> McNemar | None:
        """The exact test, or None when too few items flipped to say anything."""
        if self.flipped < MIN_DISCORDANT:
            return None
        return mcnemar(worse=self.only_a, better=self.only_b)


@dataclass(frozen=True, slots=True)
class Flips:
    a: str
    b: str
    shapes: tuple[ShapeFlips, ...]
    #: Items one build answered and the other did not.
    only_a_answered: int = 0
    only_b_answered: int = 0
    #: Answered by both, but no grader applied on at least one side.
    ungraded: int = 0

    @property
    def paired(self) -> int:
        return sum(s.paired for s in self.shapes)

    @property
    def only_a(self) -> int:
        return sum(s.only_a for s in self.shapes)

    @property
    def only_b(self) -> int:
        return sum(s.only_b for s in self.shapes)

    @property
    def test(self) -> McNemar | None:
        if self.only_a + self.only_b < MIN_DISCORDANT:
            return None
        return mcnemar(worse=self.only_a, better=self.only_b)

    def render(self) -> str:
        a, b = self.a, self.b
        lines = [f"  DECISION FLIPS  {a} vs {b}"]
        lines.append(
            f"    {self.only_a + self.only_b} of {self.paired} paired items changed verdict "
            f"({self.only_a} only-{a} pass, {self.only_b} only-{b} pass)"
        )
        t = self.test
        lines.append(
            f"    exact McNemar: {_p(t)}"
            if t
            else f"    too few flipped items ({self.only_a + self.only_b}, need {MIN_DISCORDANT}) "
            "for a test to mean anything"
        )
        left = []
        if self.only_a_answered:
            left.append(f"{self.only_a_answered} answered only by {a}")
        if self.only_b_answered:
            left.append(f"{self.only_b_answered} answered only by {b}")
        if self.ungraded:
            left.append(f"{self.ungraded} with no grader on a side")
        if left:
            lines.append(f"    left out: {', '.join(left)}")
        for s in (s for s in self.shapes if s.flipped):
            lines.append("")
            lines.append(
                f"    {s.name}: both pass {s.both} · only {a} {s.only_a} · "
                f"only {b} {s.only_b} · both fail {s.neither}"
            )
            st = s.test
            lines.append(
                f"      exact McNemar: {_p(st)}"
                if st
                else f"      {s.flipped} flipped: too few for a test to mean anything"
            )
            for who, ids in ((a, s.ids_a), (b, s.ids_b)):
                if ids:
                    more = f" (+{len(ids) - SHOWN_IDS} more)" if len(ids) > SHOWN_IDS else ""
                    lines.append(f"      only {who} passes: {', '.join(ids[:SHOWN_IDS])}{more}")
        return printable("\n".join(lines))  # ids come from captured request ids


def _p(t: McNemar) -> str:
    return "p<0.001" if t.p_value < 0.001 else f"p={t.p_value:.3f}"


def load_ledger(prefix: str) -> dict[str, Collected]:
    """The replies recorded at `PREFIX.candidate.jsonl`, by item id.

    Raises:
        ValueError: no such ledger, or one holding no usable reply. A missing
            file would otherwise read as an empty one and nothing would pair.
    """
    path = Path(f"{prefix}.candidate.jsonl")
    if not path.is_file():
        raise ValueError(f"--versus {prefix}: no ledger at {path}")
    got = {c.item_id: c for c in _load_resume(path).values()}
    if not got:
        raise ValueError(f"--versus {prefix}: {path} holds no usable reply")
    return got


def compare(
    answered: list[EvalItem],
    versus: dict[str, Collected],
    *,
    a: str,
    b: str,
    eval_ids: set[str] | None = None,
    names: dict[str, str] | None = None,
) -> Flips:
    """Pair build A (items carrying its replies) with build B's ledger.

    Args:
        answered: the eval items A answered, candidate field filled.
        versus: B's replies by item id.
        eval_ids: every id in the eval set, to count items only B answered.

    Raises:
        ValueError: equal names, or nothing both builds answered and a grader
            could judge.
    """
    if a == b:
        raise ValueError(f"both builds are called {a!r}; give --versus-name a different label")
    names = names or {}
    tally: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    ids: dict[str, tuple[list[str], list[str]]] = defaultdict(lambda: ([], []))
    only_b_answered = ungraded = 0
    for item in answered:
        reply = versus.get(item.item_id)
        if reply is None:
            continue
        other = replace(item, candidate=reply.text, candidate_tool_calls=tuple(reply.tool_calls))
        ra, rb = grade(item), grade(other)
        if not (ra.graded and rb.graded):
            ungraded += 1
            continue
        t = tally[item.cluster]
        if ra.passed and rb.passed:
            t[0] += 1
        elif ra.passed:
            t[1] += 1
            ids[item.cluster][0].append(item.item_id)
        elif rb.passed:
            t[2] += 1
            ids[item.cluster][1].append(item.item_id)
        else:
            t[3] += 1
    mine = {i.item_id for i in answered}
    only_a_answered = sum(1 for i in answered if i.item_id not in versus)
    if eval_ids is not None:
        only_b_answered = sum(1 for i in eval_ids - mine if i in versus)
    if not tally:
        raise ValueError(
            f"no item was answered and graded by both {a} and {b} "
            f"({only_a_answered} only by {a}, {only_b_answered} only by {b}, "
            f"{ungraded} with no grader on a side) — nothing to pair"
        )
    shapes = tuple(
        ShapeFlips(k, names.get(k, k), *tally[k], tuple(ids[k][0]), tuple(ids[k][1]))
        for k in sorted(tally)
    )
    return Flips(a, b, shapes, only_a_answered, only_b_answered, ungraded)


def demo() -> None:
    def item(n: int, cluster: str, cand: str) -> EvalItem:
        return EvalItem(f"i{n}", cluster, "p", '{"a": 1}', cand)

    good, bad = '{"a": 1}', "prose"
    answered = [item(0, "j", good), item(1, "j", good), item(2, "j", bad), item(3, "j", bad)]
    answered.append(item(4, "j", good))  # B never answered this one
    versus = {
        "i0": Collected("i0", good),
        "i1": Collected("i1", bad),  # only A passes
        "i2": Collected("i2", good),  # only B passes
        "i3": Collected("i3", bad),
        "i9": Collected("i9", good),  # outside A's answers
    }
    f = compare(answered, versus, a="q4", b="q8", eval_ids={f"i{n}" for n in range(10)})
    assert (f.only_a, f.only_b, f.paired) == (1, 1, 4)
    assert (f.only_a_answered, f.only_b_answered) == (1, 1)
    assert f.shapes[0].ids_a == ("i1",) and f.shapes[0].ids_b == ("i2",)
    assert f.test is None and "too few" in f.render()
    # The test arrives at MIN_DISCORDANT flips, and the id list stops at SHOWN_IDS.
    many = SHOWN_IDS + 2
    assert many >= MIN_DISCORDANT
    wide = compare(
        [item(n, "j", good) for n in range(many)],
        {f"i{n}": Collected(f"i{n}", bad) for n in range(many)},
        a="q4",
        b="q8",
    )
    assert wide.test is not None and "(+2 more)" in wide.render()
    edge = compare(
        [item(n, "j", good) for n in range(MIN_DISCORDANT)],
        {f"i{n}": Collected(f"i{n}", bad) for n in range(MIN_DISCORDANT)},
        a="q4",
        b="q8",
    )
    assert edge.test is not None and edge.shapes[0].test is not None
    try:
        compare(answered, {}, a="q4", b="q8")
    except ValueError as e:
        assert "nothing to pair" in str(e)
    else:
        raise AssertionError("nothing paired and nothing refused")


if __name__ == "__main__":
    demo()
    print("flips: ok")
