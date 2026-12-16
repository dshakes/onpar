"""The incumbent's own repeatability, measured and printed beside the bar.

``onpar prove`` grades the candidate against what the incumbent *recorded* and
holds each task shape to an absolute bar. The incumbent does not reproduce its
own recorded answers every time: ask it the same request again and it will
sometimes answer differently enough to fail the same graders. If it matches
itself 85% of the time on a shape, a 90% bar there asks the candidate for more
than the incumbent delivers, and nothing in the report said so. (A candidate
can still clear it: it may match the recording better than the re-run does.)

When ``--incumbent-endpoint`` has fetched a fresh reply for an item that also
carries a recorded one, this module grades the fresh reply against the recorded
one with the same deterministic graders the candidate faces. That is the
**noise floor**: the incumbent's self-agreement rate per shape. Beside it, the
candidate's rate against the same recorded baseline, and the paired gap
between the two.

**This is a disclosure, not a gate.** No verdict, cell, receipt or decision
reads anything here (ADR-0022). The absolute bar still governs everything it
governed before.

Both rates are against the *recorded* baseline, so they share a reference and a
pair is the same item graded twice. The candidate's headline score in the matrix
is against the fresh reply, because that is what collection has always filled in;
the two can differ and this block says which it is showing.

No judge is consulted: a judge's verdict is not a deterministic repeat, and
grading the incumbent against itself with a model in the loop would measure the
judge's noise as well.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from .equivalence import check_bar
from .graders import DEFAULT_GRADERS, EvalItem, grade
from .stats import Interval, PairedDifference, paired_difference, wilson

__all__ = ["DEFAULT_MARGIN", "NoiseFloor", "ShapeFloor", "check_margin", "demo", "noise_floor"]

#: How much worse than its own repeatability the candidate may be and still read
#: as non-inferior: 5 percentage points. A judgement call, not a derived
#: quantity. Tighter needs more items than most eval sets have; looser would
#: call a visible regression "no worse". Exposed as `onpar prove --margin`.
DEFAULT_MARGIN = 0.05


def check_margin(margin: float) -> None:
    """Refuse a margin that is not a fraction in (0, 1).

    Raises:
        ValueError: naming the value, so the CLI can say which flag was wrong.
    """
    if isinstance(margin, bool) or not isinstance(margin, (int, float)) or margin != margin:
        raise ValueError(f"margin must be a number between 0 and 1, exclusive, got {margin!r}")
    if not 0.0 < margin < 1.0:
        raise ValueError(f"margin must be between 0 and 1, exclusive, got {margin}")


@dataclass(frozen=True, slots=True)
class ShapeFloor:
    """One task shape: the floor, the candidate beside it, and the gap."""

    cluster: str
    name: str
    floor: Interval
    candidate: Interval
    gap: PairedDifference

    def render(self, margin: float, bar: float) -> list[str]:
        lines = [
            f"    {self.name}: incumbent re-run matches its recording on {self.floor.render()} "
            f"(n={self.floor.total}); candidate {self.candidate.render()}",
            f"      candidate − incumbent re-run {self.gap.render()}: "
            f"{self.gap.reading(margin)} at a {margin * 100:.0f}-point margin",
        ]
        if self.floor.high < bar:
            lines.append(
                f"      ⚠ the incumbent's own re-run does not clear the {bar:.0%} bar "
                f"here (upper bound {self.floor.high:.0%}): the bar asks for more "
                f"than the incumbent delivers"
            )
        return lines


@dataclass(frozen=True, slots=True)
class NoiseFloor:
    """The noise floor per shape, and what was left out of it."""

    shapes: tuple[ShapeFloor, ...]
    margin: float
    bar: float
    #: Items with no recorded incumbent answer: nothing to compare a re-run to.
    no_recorded: int = 0
    #: Items with a recorded answer whose fresh incumbent reply never arrived.
    no_fresh: int = 0
    #: Pairs where a grader had no opinion on one side. Never counted as passes.
    ungraded: int = 0

    @property
    def paired(self) -> int:
        return sum(s.gap.n for s in self.shapes)

    def render(self) -> str:
        out = [
            "  INCUMBENT NOISE FLOOR  (disclosure only: no verdict above reads it)",
            f"    both rates are against the recorded incumbent answer · {self.paired} "
            f"paired items · floor {self.shapes[0].floor.method if self.shapes else 'Wilson'}"
            f" · gap {self.shapes[0].gap.method if self.shapes else 'Bonett-Price'}",
        ]
        for s in self.shapes:
            out += s.render(self.margin, self.bar)
        left = [
            f"{n} {why}"
            for n, why in (
                (self.no_recorded, "with no recorded incumbent answer"),
                (self.no_fresh, "whose fresh incumbent reply never arrived"),
                (self.ungraded, "no grader could decide"),
            )
            if n
        ]
        if left:
            out.append(f"    left out, not scored: {'; '.join(left)}")
        if not self.shapes:
            out.append("    nothing to compare: no item has both a recorded and a fresh answer")
        return "\n".join(out)


def _has_answer(text: str, calls: tuple[object, ...]) -> bool:
    return bool(text.strip()) or bool(calls)


def noise_floor(
    recorded: Iterable[EvalItem],
    scored: Iterable[EvalItem],
    *,
    failed: Iterable[str] = (),
    names: dict[str, str] | None = None,
    margin: float = DEFAULT_MARGIN,
    bar: float,
) -> NoiseFloor:
    """The incumbent's self-agreement per shape, from a collection that replaced it.

    Args:
        recorded: the eval set as it was read from the file, before collection
            overwrote the baseline side.
        scored: the items after collection. Their ``baseline`` is the fresh
            incumbent reply and their ``candidate`` the candidate's.
        failed: ids whose fresh incumbent reply did not arrive.
        names: display names for clusters.
        margin: see :data:`DEFAULT_MARGIN`.
        bar: the absolute bar, only to say where it sits relative to the floor.

    Raises:
        ValueError: from :func:`check_margin`, or for a bar that is not one.
    """
    check_margin(margin)
    check_bar(bar)
    names = names or {}
    fresh = {i.item_id: i for i in scored}
    lost = set(failed)
    no_recorded = no_fresh = ungraded = 0
    tally: dict[str, list[tuple[bool, bool]]] = {}
    for rec in recorded:
        if not _has_answer(rec.baseline, rec.baseline_tool_calls):
            no_recorded += 1
            continue
        got = fresh.get(rec.item_id)
        if got is None:
            if rec.item_id in lost:
                no_fresh += 1
            continue
        again = grade(
            replace(rec, candidate=got.baseline, candidate_tool_calls=got.baseline_tool_calls),
            DEFAULT_GRADERS,
        )
        cand = grade(
            replace(rec, candidate=got.candidate, candidate_tool_calls=got.candidate_tool_calls),
            DEFAULT_GRADERS,
        )
        if not (again.graded and cand.graded):
            ungraded += 1
            continue
        tally.setdefault(rec.cluster, []).append((cand.passed, again.passed))

    shapes = []
    for cluster in sorted(tally):
        pairs = tally[cluster]
        only_cand = sum(1 for c, i in pairs if c and not i)
        only_inc = sum(1 for c, i in pairs if i and not c)
        shapes.append(
            ShapeFloor(
                cluster,
                names.get(cluster, cluster),
                wilson(sum(i for _, i in pairs), len(pairs)),
                wilson(sum(c for c, _ in pairs), len(pairs)),
                paired_difference(only_cand, only_inc, len(pairs)),
            )
        )
    return NoiseFloor(tuple(shapes), margin, bar, no_recorded, no_fresh, ungraded)


def demo() -> None:
    def item(n: int, rec: str, cand: str) -> EvalItem:
        return EvalItem(f"i{n}", "qa", "p", rec, cand)

    # Ten recorded answers; the incumbent repeats 8 of them, the candidate 10.
    recorded = [item(n, "alpha", "") for n in range(10)]
    scored = [
        replace(r, baseline="alpha" if n < 8 else "beta", candidate="alpha")
        for n, r in enumerate(recorded)
    ]
    nf = noise_floor(recorded, scored, bar=0.90)
    (s,) = nf.shapes
    assert (s.floor.passed, s.floor.total, s.candidate.passed) == (8, 10, 10), s
    assert s.gap.n == 10 and s.gap.only_first == 2 and s.gap.only_second == 0
    # 0.9 bar vs floor upper bound ~0.94: not impossible, no warning.
    assert "does not clear" not in nf.render()
    # Same shape at 40 items and a 50% floor: the incumbent misses its own bar.
    low = [item(n, "alpha", "") for n in range(40)]
    lowscored = [
        replace(r, baseline="alpha" if n < 20 else "beta", candidate="alpha")
        for n, r in enumerate(low)
    ]
    assert "does not clear" in noise_floor(low, lowscored, bar=0.90).render()
    # Left out and counted: no recorded answer, no fresh reply.
    blank = [item(0, "", ""), item(1, "alpha", ""), item(2, "alpha", "")]
    got = noise_floor(
        blank, [replace(blank[2], baseline="alpha", candidate="alpha")], failed=["i1"], bar=0.90
    )
    assert (got.no_recorded, got.no_fresh, got.paired) == (1, 1, 1), got
    # The default margin is five points: a gap of -4 is inside it, -6 is not.
    from .stats import PairedDifference

    assert PairedDifference(50, 0, 0, 0.0, -0.04, 0.1).reading(DEFAULT_MARGIN) == "non-inferior"
    assert PairedDifference(50, 0, 0, 0.0, -0.06, 0.1).reading(DEFAULT_MARGIN) == "not proven"
    assert PairedDifference(50, 0, 0, 0.0, -0.3, -0.06).reading(DEFAULT_MARGIN) == "inferior"
    try:
        check_margin(0.0)
    except ValueError as e:
        assert "0.0" in str(e)
    else:  # pragma: no cover
        raise AssertionError("margin 0 must be refused")
    print(nf.render())
    print("ok")


if __name__ == "__main__":
    demo()
