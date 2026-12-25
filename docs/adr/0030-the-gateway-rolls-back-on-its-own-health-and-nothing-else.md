# ADR-0030 — The gateway rolls back on its own health, and does nothing else on its own

**Status:** accepted · 2026-12-25

## Context

Three sentences in the docs described a migration loop the code did not have.
They said the gateway rolls back from its own health signals, that a failing
candidate trips a rollback before its grades are read, and that the loop tracks
the stage production is on. Checked against the code on 2026-12-24:

- `gate.decide` has the health rule, and `onpar migrate` never passed it any
  health. On a live stage it returned "no health signal for live traffic" and
  held, every time.
- The gateway never changed its own phase. A candidate returning 500s at 50%
  kept half the traffic until a person posted a change.
- The migration state file held the stage, and nothing wrote it. It said
  `shadow` after a person had moved the gateway to canary.

The control surface already encodes the rule that matters: lowering the
candidate's share needs no human, raising it does
([ADR-0023](0023-credentials-stay-in-their-trust-domain.md), invariant 8).
What was missing is anything that uses the first half.

## Decision

**1. The gateway reports health.** `GET /control/health` returns, for the
candidate and the incumbent, requests, errors and p95 latency over the most
recent 512 requests per side since the last phase change. An error is a 5xx, a
refused or timed-out connection, or a body that never arrived. The window is
the recent requests and not all of them, so a candidate that fails after a
million good answers trips as fast as one that fails at once. While the candidate
serves traffic its numbers come from the requests it served, and a request that
failed over to the incumbent counts as a candidate error. In shadow they come
from the mirrors; a mirror the gateway shed is counted apart and is not an
error. The window starts at the last phase change, so the errors that caused a
rollback cannot cause a second one after a person advances again.

**2. The gateway rolls back by itself.** After each request the candidate
serves, the gateway applies the gate's own health rule to those numbers:

- at least `MIN_HEALTH_SAMPLES` (20) candidate requests in the window, and
- candidate error rate above the incumbent's by more than `ERROR_RATE_MARGIN`
  (2 points; against zero when the incumbent served nothing), or
- candidate p95 above `LATENCY_REGRESSION_RATIO` (2×) the incumbent's, when
  both sides have at least the minimum sample.

When it trips, every route in canary or cut goes to shadow, and the transition
is recorded with the numbers as its reason and `automatic: true`. Shadow, not
off: users are back on the incumbent and the evidence keeps arriving. It is on
whenever a candidate is configured; `--no-auto-rollback` turns it off.

The three constants exist in Python (`prove/gate.py`) and in Rust. A test reads
both and fails when they differ. Two implementations of one rule is the same
choice the control surface already made: the Python side can be wrong or
absent, and traffic still comes back.

**3. `onpar migrate --gateway URL` reads the gateway.** It takes the stage from
`/control/phase` and health from `/control/health`, and passes both to
`gate.decide`. The state file's stage is overwritten with what the gateway
says. Without `--gateway`, nothing changes.

**4. Nothing else becomes automatic.** The gateway never raises the
candidate's share. `migrate` still proposes an advance and applies nothing. A
`split` route is left alone: it is a chosen steady state, and failover is what
protects it.

## Not decided here

**Mirrored replies are still not scored.** The gateway meters a mirror and
drops its body. Grades come from `migrate` re-asking the candidate the captured
requests, which is the same question put to the same model. Keeping the bodies
would save those calls and would put a second copy of customer text on disk,
behind the same redaction. That is a cost question, and it is not needed for a
correct decision.

## Consequences

- A candidate that fails outright loses its traffic within twenty of its own
  requests, with nobody watching. One that starts failing after a long healthy
  run needs about eleven failures in its last 512.
- A stream that breaks after its first byte is not counted. The status had
  already been sent, and the gateway does not watch the stream's end for this.
- A false alarm costs a migration step, not an outage: traffic returns to the
  model that was serving before.
- Health is counted for the whole gateway, not per task shape. One failing
  shape rolls back every shape in canary. The ceiling is the request record,
  which carries no shape; the upgrade path is to add one.
- p95 is over all requests, streamed or not. Under a canary both models see the
  same mix, so the ratio is fair. At 100% there is no incumbent traffic, so
  only the error rule applies.
- A gateway restart forgets its window and its phase, as it did before.

## Verification

- Rust tests in `onpar-gateway`: a candidate failing past the margin at canary
  goes to shadow and records an automatic transition; one below the minimum
  sample does not; a slow candidate does; a `split` route is untouched; the
  window restarts at a phase change; `--no-auto-rollback` records nothing; a
  candidate that refuses connections is rolled back; a failure after 100,000
  good requests trips within twenty; p95 is a whole number.
- The built gateway was started on a spare port and read with
  `gateway_read.read_gateway` on 2026-12-25: stage and health parsed.
- `tests/test_migrate.py` and `src/onpar/gateway_read.py`: with a stub gateway, `migrate --gateway` reads the
  stage and health, advances past a live stage on healthy numbers, and reports
  a rollback on unhealthy ones.
- A test compares the three constants across the two languages.
- **Not verified:** any of this on production traffic or against a real
  candidate failure.

## References

- [ADR-0021](0021-an-advance-pays-for-every-look.md), [ADR-0023](0023-credentials-stay-in-their-trust-domain.md)
- `onpar-gateway/src/control.rs`, `src/onpar/prove/gate.py`, `src/onpar/migrate.py`
