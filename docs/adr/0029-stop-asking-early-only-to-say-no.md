# ADR-0029 — Stop asking early, only to say no

**Status:** accepted · 2026-12-24

## Context

Collecting replies is the only thing `onpar prove` does that costs money, and
it asks every item of every shape before grading any of them. A candidate that
fails a shape outright is asked all 200 items of it anyway.

The obvious fix is to grade as replies arrive and stop when the answer is
clear. [ADR-0021](0021-an-advance-pays-for-every-look.md) is about why that is
dangerous: an interval that is honest for one look is not honest for a rule
that looks after every item and stops at the first clear one. That ADR used a
union bound because the migration loop re-samples one log and no better
method's assumptions held. It named the better method and what it needs: each
item graded once, in an order fixed in advance.

Inside one `prove` run those conditions can be arranged.

## Decision

**`onpar prove --stop-early` stops asking about a shape once a betting test
has shown it will not clear the bar. It never stops a shape to call it on
par.**

Collection runs in rounds of eight items per open shape. After each round the
new replies are graded with the deterministic graders and each shape's test is
updated. A shape stops when all three hold:

1. the test's wealth has reached 20, which is 1 / 0.05;
2. the ordinary Wilson interval over what was graded is wholly below the bar;
3. at least eight items were graded.

The test (`stats.futility_log_wealth`) bets against "this shape's pass rate is
at least the bar". Each graded item multiplies a stake by `1 − λ(x − bar)`.
While the claim is true no stake can be expected to grow, so the chance the
wealth *ever* reaches 20 is at most 5%, however often it is checked (Ville's
inequality; Waudby-Smith & Ramdas 2024). Five stakes are averaged so that
nothing is tuned to the data.

Four choices inside that.

1. **Futility only.** Stopping early to say *on par* would put a shape in the
   receipt's proven set on an interval computed after optional stopping. The
   receipt's interval is Wilson by construction and a verifier recomputes it
   from the counts, so it cannot carry a different bound without a new format.
   Stopping only to say *off par* cannot create a proven claim: every path
   that stops is a path that moves nothing. The chance of a false "on par" is
   no higher than without the flag.
2. **The order is fixed by a hash of the item id.** The test assumes the order
   did not depend on the answers. A file sorted hardest-first would otherwise
   stop a shape on its worst items. The hash is not a secret and does not need
   to be; it only has to be chosen before any reply is seen.
3. **Condition 2 keeps the report coherent.** Without it a shape could stop
   with an interval still straddling the bar and be filed as thin evidence with
   a request for more items, which the stop had just declined to collect.
4. **No judge.** The stop is decided on deterministic grades. A judge could
   overturn one after the shape had been abandoned, so the combination is a
   usage error.

## Consequences

- **A stopped shape's interval is optimistic about its own precision.** It is
  an ordinary Wilson interval over items collected under a stopping rule. The
  report says so on the line that announces the stop. What licenses the
  verdict is the betting test, not that interval.
- **A shape just under the bar is not helped.** At a true rate of 85% against
  a 90% bar the test stops about half the time within 400 items. The saving is
  on candidates that are clearly failing: a median of about 8 items at 50%, 23
  at 70%, 83 at 80%.
- **Duplicated prompts can leave a stopped shape reading "not proven".** The
  stop counts each distinct prompt once, by its first copy; the report merges
  copies and passes a prompt only if every copy passed. The two can differ by
  an item. The error is toward holding traffic.
- **The loop is unchanged.** `onpar migrate` still pays for looks with the
  union bound. Its passes re-sample, and this method's assumption does not hold
  there.
- **5% is across the run of one shape, not across shapes.** With many shapes
  the chance that some shape is stopped falsely is higher. A false stop holds
  traffic; it does not move any.

## Verification

**UNVERIFIED against a live endpoint.** Simulated, and run against a loopback
stub.

`tests/test_eval_gates.py` checks after every one of 400 items, 3,000 seeded
trials each, a shape sitting exactly on a bar of 0.8, 0.9 and 0.95, and asserts
the false-stop rate is under 5% (measured about 2% at each). It
pins the stopping times above, the wealth by hand, and through the CLI: 48
requests instead of 120 on a two-shape set where one shape fails, the passing
shape's verdict unchanged, a passing shape never stopped, and a receipt
identical to a plain run's when nothing stops.

## References

- Waudby-Smith I, Ramdas A (2024). "Estimating means of bounded random
  variables by betting." *JRSS B* 86:1-27.
- Ville J (1939). *Étude critique de la notion de collectif.* Gauthier-Villars.
- [ADR-0021](0021-an-advance-pays-for-every-look.md), which named this method
  and why the loop cannot use it.
