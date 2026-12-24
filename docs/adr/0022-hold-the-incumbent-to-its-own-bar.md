# ADR-0022 — Hold the incumbent to its own bar, and print what it scores

**Status:** accepted · 2026-12-16

## Context

`onpar prove` grades the candidate against the incumbent's *recorded* answers,
per task shape, and holds each shape to an absolute bar, 90% by default. The
recording is one draw. Ask the incumbent the same request again and it will
sometimes answer differently enough to fail the same graders.

If the incumbent matches its own recording on 85% of a shape, a 90% bar there
asks the candidate for more than the thing it replaces delivers. The report
said nothing about that. A shape held back at 88% read as "the candidate is not
good enough" when the honest reading may have been "the bar asks for more than
the incumbent gives".

This is not a hard ceiling. A candidate can match the recording more often than
the incumbent's own re-run does, and the bar is then reachable. What the floor
says is where the incumbent stands against the same bar, which is the
comparison the report was missing.

What `--incumbent-endpoint` did before this ADR: it re-asked the incumbent and
**overwrote** the recorded baseline on every item that answered
(`collect._filled` replaces the side wholesale). The candidate was then graded
against the fresh reply. The recording was gone before grading, so the
incumbent's agreement with itself could not be measured from what survived.

## Decision

**Measure the floor, print it beside the bar, and change nothing else.**

With `--incumbent-endpoint`, `cmd_prove` keeps the recorded items it read
before collection. Where an item has both a recorded incumbent answer and a
fresh reply, the fresh reply is graded against the recording with the same
deterministic graders the candidate faces (`prove/noise.py`). That is the
incumbent's self-agreement per shape: the noise floor. The existing flag is
reused; no second endpoint flag, no new input.

Per shape the report prints:

1. the floor with its Wilson interval, next to the candidate's rate against the
   same recorded baseline;
2. the paired difference, candidate minus incumbent re-run, over the items both
   were graded on, with a 95% Bonett-Price adjusted Wald interval, and a reading
   against a margin: **non-inferior** when the interval's lower bound is above
   −margin, **inferior** when its upper bound is below −margin, **not proven**
   otherwise;
3. a plain warning where the bar sits above the floor's upper bound: the
   incumbent's own re-run does not clear the bar there.

The margin is five points, a named constant (`DEFAULT_MARGIN`) and one flag
(`--margin`). It is a judgement call: a tighter one needs more items than most
eval sets have, a looser one calls a visible regression "no worse".

Items with no recorded incumbent answer, items whose fresh reply never arrived,
and pairs no grader could decide are left out, and the block says how many of
each. A failed round trip is not a disagreement.

### Why it is not a gate

A relative bar, "no worse than the incumbent's own repeatability", is a
different promise from the absolute one a receipt makes today. Moving a
verdict onto it is a load-bearing change and needs its own evidence: how large
the floor really is on real traffic, and whether a non-inferior reading at a
five-point margin survives shadow mode. Nothing here has that. So the block is
disclosure only: no verdict, cell, receipt field or decision reads it, and the
receipt digest is identical with and without it.

It is opt-in because re-asking the incumbent is the most expensive thing `prove`
does. The floor rides the collection `--incumbent-endpoint` already makes; the
feature adds no request.

Two choices inside that:

1. **Both rates are against the recording.** The matrix still grades the
   candidate against the fresh reply, because collection has always filled that
   in. For a paired comparison the candidate and the re-run need one shared
   reference, and the recording is the only one both can be graded against. The
   two candidate rates can differ, and the block says which it shows.
2. **No judge.** A judge is not a deterministic repeat, and grading the
   incumbent against itself through a model would measure the judge's noise too.

## Consequences

- **A shape can read "not proven" for a reason that is not the candidate.** At
  small n the paired interval is wide; thirty agreeing pairs still do not clear
  a five-point margin. The block shows n so the width is not a surprise.
- **One re-run is one extra draw.** The floor is an estimate from a single
  re-ask per item, and a greedy-decoded incumbent at temperature 0 may repeat
  itself more than its production traffic does. It is a ceiling on the noise,
  not the whole of it.
- **Without a recorded baseline there is nothing to show.** An eval set whose
  baseline column is blank gets "nothing to compare", not a rate.
- **It does not fix the bar.** A shape the warning flags is still held to the
  absolute bar. The next step, a relative bar, is a separate ADR.
  [ADR-0028](0028-non-inferiority-can-hold-an-advance-and-nothing-else.md)
  later took the half of it that can only hold traffic back, behind a flag.

## Verification

**UNVERIFIED against a live incumbent.** It was built and tested with no
incumbent API key, no network and no live endpoint; every number above comes
from synthetic items and a loopback stub. What the floor reads on real traffic
is unknown.

What is verified: `tests/test_noise.py` runs a seeded simulation of the paired
interval (3,000 trials in each of three regimes, including n=40 near 0.9) and
asserts coverage of at least 0.93; it pins the three-way reading at both
boundaries, the bar-above-floor warning, the exclusion counts, and that the
receipt digest equals what `suite` issues over the same items whether or not
the floor is computed.

## References

- Wilson EB (1927). "Probable inference, the law of succession, and statistical
  inference." *JASA* 22:209-212.
- Bonett DG, Price RM (2012). "Adjusted Wald confidence interval for a
  difference of binomial proportions based on paired data." *Journal of
  Educational and Behavioral Statistics* 37:479-488.
- [ADR-0021](0021-an-advance-pays-for-every-look.md), the last time a green
  signal rested on something that had not been measured.
