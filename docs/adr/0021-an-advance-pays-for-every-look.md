# ADR-0021 — An advance pays for every look, and a rollback never does

**Status:** accepted · 2026-12-15

## Context

`onpar migrate` is a loop. It is meant to be scheduled, `--install` prints the
crontab line, and each pass distils the captures, proves the candidate and asks
the gate what the evidence permits. The gate answered with one rule on every
pass: an advance is supported when the lower bound of a 95% Wilson interval
clears the bar.

A 95% interval is a promise about one look. The loop looks every night and a
human acts on the first green one, which is optional stopping. Each pass was
honest and the loop built from them was not.

Measured, not argued. A candidate sitting exactly **at** a 90% bar has not
cleared it. Simulated against the shipped `wilson`, 4,000 migrations, a fresh
200 items on every look, seeded:

| looks | same 95% interval every look | stricter each look (this ADR) |
|---|---|---|
| 1 | 1.7% | 0.9% |
| 7 | 11.1% | 1.1% |
| 30 | 40.2% | 1.1% |

<img src="../assets/looks.svg" alt="How often a migration loop falsely proposes an advance for a candidate sitting exactly at a 90% bar. With the same 95% interval on every look: 1.7% after 1 look, 11.1% after 7, 40.2% after 30. With an interval that widens each look: 0.9%, 1.1% and 1.1%. Measured over 4,000 simulated migrations." width="100%">

`tools/diagrams.py` runs this experiment to draw the figure, so the table and
the picture are one measurement.

Fresh items every look is the worst case. In an unseeded run where each look
instead pooled 40 more items onto the last, the uncorrected rate at thirty
looks was about 12%. The real loop sits between the two, because each pass
re-samples an eval set from the same growing capture log. A month of nightly
passes proposed a false advance somewhere between one time in eight and four
times in ten, on a line that read "proven at or above the 90% bar".

This is the repo's recurring failure shape — a green signal over something that
did not happen — in its statistics rather than its CI.

## Decision

**Look `k` of a migration must clear `z_k`, where look `k` spends
`alpha * 6 / (pi^2 k^2)` of a 5% budget.** Those shares sum to `alpha` over
every look there will ever be, so the chance of a false advance anywhere in the
migration stays under 5% without knowing how long it will run. `look_z` in
`src/onpar/prove/stats.py` computes it, `migrate.step` counts the looks, and
`gate.decide` takes the z.

Three choices inside that.

1. **A union bound, not a confidence sequence.** It holds however the looks
   depend on each other, and they are dependent in a way nobody has modelled:
   overlapping re-samples of one log. A betting confidence sequence is tighter
   and assumes each observation is seen once, in order. The loop does not work
   that way, and borrowing a method whose assumption is not met would be the
   same error as putting a weighted aggregate inside a Wilson interval.
2. **Rollback is not held to it.** Repeated looks make a false rollback likelier
   too. That is the cheap direction to be wrong in, and holding it to a stricter
   z would mean serving a suspected regression for longer the more closely the
   migration was watched. The asymmetry in `gate.py` is unchanged.
3. **The count is for the whole migration and survives the history trim.** It is
   its own field in the state file, not the length of a ring of twenty. It does
   not reset when a rung is climbed: the evidence that climbed it is the same
   evidence the next rung reads. A state file written before looks were counted
   loads with one look per recorded run. That under-counts a migration
   with more than twenty earlier passes, since only twenty runs were kept:
   a one-time leniency for state files that predate this ADR, stated here
   because it errs in the direction this decision exists to stop.

`onpar prove` is unchanged. It is one look, and its receipt says what it
measured. The correction belongs to the thing that asks repeatedly.

## Consequences

- **The first look is stricter than `prove`**: z is 2.16, not 1.96. A loop that
  might look again pays for that from the start, because it cannot know it will
  not.
- **Looking often costs power.** At look 30, z is 4.15, and 190 of 200 no longer
  clears a 90% bar. The hold says so, names the z, and computes "N more graded
  items" at that same z. Looking weekly instead of nightly is the cheap fix, and
  `--budget` is the other.
- **Evidence from earlier looks is discarded by the bound.** That is the known
  ceiling. The upgrade path is a loop that grades each capture exactly once, at
  which point a confidence sequence applies and this ADR is superseded.
- **Not corrected here:** the family of clusters within one look.
  `family_wise_z` exists and the gate does not apply it. That is a separate
  decision with its own cost and is not smuggled into this one.

## Verification

`tests/test_migrate.py` runs the experiment above, seeded, and asserts both
halves: the uncorrected loop fails more than 25% of the time and the corrected
one under 5%. Replacing `look_z` with the constant 1.96 turns three tests red.

## References

- Wilson EB (1927). "Probable inference, the law of succession, and statistical
  inference." *JASA* 22:209-212.
- Armitage P, McPherson CK, Rowe BC (1969). "Repeated significance tests on
  accumulating data." *JRSS A* 132:235-244 — the inflation, measured.
- Waudby-Smith I, Ramdas A (2024). "Estimating means of bounded random variables
  by betting." *JRSS B* 86:1-27 — the tighter method this does not yet use.
