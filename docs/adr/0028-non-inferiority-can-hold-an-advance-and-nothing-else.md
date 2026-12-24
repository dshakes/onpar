# ADR-0028 — Non-inferiority can hold an advance, and nothing else

**Status:** accepted · 2026-12-24

## Context

[ADR-0022](0022-hold-the-incumbent-to-its-own-bar.md) measured the incumbent's
agreement with its own recording and printed the paired gap between the
candidate and that re-run, with a reading: non-inferior, inferior or not
proven. It stopped there on purpose. Its last consequence reads "the next step,
a relative bar, is a separate ADR", and its reason was that nothing had shown
how large the floor is on real traffic.

That evidence still does not exist. So the question for this ADR is narrower:
is there a way to let an operator act on the reading that cannot make things
worse if the reading turns out to be badly calibrated?

A relative bar has two halves, and they are not equally risky.

- **Loosening.** "The incumbent only repeats itself 85% of the time, so 86% is
  good enough." This moves traffic the absolute bar would have held. It is the
  half that needs the missing evidence.
- **Tightening.** "The candidate clears 90%, but the incumbent repeats itself
  99% of the time and the candidate is measurably behind it." This holds
  traffic the absolute bar would have moved. If the reading is wrong, the cost
  is a migration that waits.

## Decision

**Take the tightening half only, and only when asked.**

`gate.decide` accepts an optional `floor`: per cluster, the paired gap from
`prove/noise.py`. When it is given, an `ADVANCE` also needs every live cluster
to read **non-inferior** at the margin. `--require-non-inferior` on
`onpar migrate` and `onpar prove` is how it is given, and both need
`--incumbent-endpoint`, because nothing else re-asks the incumbent.

Four choices inside that.

1. **It is checked last, after every existing reason to hold.** The floor is
   read only for evidence that already cleared the bar. No branch reads it to
   advance, and none reads it to roll back. A test walks a grid of stages,
   scores and gaps and asserts that the only decision the floor ever changes is
   `ADVANCE` to `HOLD`.
2. **"Not proven" holds, as "inferior" does.** An advance is the expensive
   direction to be wrong in, and everywhere else in the gate thin evidence
   means wait. A cluster with no paired item is not proven. This makes the
   flag demanding: with no disagreement at all between candidate and re-run,
   about 54 paired items are needed to clear a five-point margin on one look.
3. **In the loop, the gap pays for repeated looks.** `migrate` recomputes the
   paired interval at the same `look_z` the bar uses
   ([ADR-0021](0021-an-advance-pays-for-every-look.md)). Asking a second
   question every night without widening it would reopen the hole that ADR
   closed.
4. **The receipt does not change.** In `onpar prove` the flag changes the exit
   code and prints which shapes were held. The receipt still records what was
   measured against the bar, and its digest is identical with and without the
   flag. A receipt that carried the requirement would need a new format whose
   claims include paired counts a verifier can recompute; that is worth doing
   once the reading has met real traffic, and not before.

The default is unchanged. Without the flag no verdict, exit code or decision
reads the floor, exactly as ADR-0022 left it.

## Consequences

- **Measuring the floor can now cost an advance.** That is the point of the
  flag, and the reason it is not the default: an operator who only wants the
  disclosure still gets it for free.
- **`prove` can say "move" and exit 1.** With the flag, the policy line above
  the block is still the bar's answer. The block is printed last and says which
  shapes it held and that the receipt does not record it.
- **The two commands ask differently.** `prove` exits 0 when at least one
  shape is kept, as it does today when at least one shape can move, and names
  the held ones. `migrate` advances a stage for all live traffic at once, so
  one held shape holds the advance.
- **The loosening half is still open.** A shape whose bar sits above the
  incumbent's own repeatability is still held to the absolute bar.
- **One re-run is one draw.** Everything ADR-0022 says about the floor being an
  estimate from a single re-ask applies to a decision made on it.

## Verification

**UNVERIFIED against a live incumbent.** No incumbent API key, no network.
Every number comes from synthetic items and a loopback stub.

What is verified, in `tests/test_eval_gates.py`: the grid test above; that a
pinned cluster is not asked; that the reason names an inferior cluster before
an unproven one; that `prove --json` prints byte-identical receipts with and
without the flag while the exit code differs; and `onpar migrate` end to end
against two stubs, where the same evidence advances at a five-point margin and
holds at half a point.
