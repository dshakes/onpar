# Migrate: shadow first, always

How do you move real users to the open model without betting them on one eval?

You climb a ladder, and the evidence decides each rung. A migration starts in
shadow: the gateway mirrors each request to the candidate and serves the
incumbent's reply. The mirror is timed and metered; its reply is not kept or
scored. The grading comes from `onpar migrate`, which re-asks the candidate the
requests you captured. Real users see the candidate only after shadow evidence
supports it, and then a little at a time. The ladder in `src/onpar/prove/gate.py`
is shadow, then canary at 5%, 25% and 50%, then the cut to 100%. It never jumps
from shadow to a cut.

`onpar migrate` keeps that evidence fresh. Each pass distils the captures,
proves the candidate, and asks the gate what the evidence permits. It writes
what it found to a state file, so the next pass continues rather than restarts.
The gate gives one of three answers: hold, advance or roll back. An advance is a
proposal for a human. The loop prints it and stops. Nothing in it moves traffic or
promotes itself. The gateway, not this loop, does the one automatic move: back to
shadow when the candidate fails.

## The run

One pass, against the candidate served by llama.cpp:

<!-- run: migrate-step -->

And where the migration stands, across every pass so far:

<!-- run: migrate -->

## What advances it, and what never does

The two directions follow different rules, because they cost different amounts
when they are wrong.

- **Rollback is the easy direction.** The gateway applies it by itself. Over the
  candidate's most recent requests, an error rate more than 2 points above the
  incumbent's, or a p95 more than twice the incumbent's, sends every canary or
  cut route back to shadow and records why. It needs 20 candidate requests
  first. `--no-auto-rollback` on the gateway turns it off. The control surface
  also accepts any change that lowers the candidate's share without a human
  confirmation ([ADR-0030](../../adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)).
- **Advancing needs a human.** The control surface refuses any increase in the
  candidate's share unless the request says a human confirmed it, and every
  change needs the admin token: `ONPAR_ADMIN_TOKEN` if you set one, otherwise
  the owner-only file the gateway names at startup (`<capture log>.admin-token`).
  Requests for any host but the gateway's own loopback address are refused
  ([ADR-0023](../../adr/0023-credentials-stay-in-their-trust-domain.md)).
- **A judge alone never advances.** A shape whose whole case rests on LLM judge
  scores cannot support an advance.
- **Underpowered never advances.** A shape with fewer than 8 graded items is not
  evidence yet, and the gate says how many more it needs.
- **Looking again is not a second chance.** A 95% interval is a promise about
  one look, and a scheduled loop takes many. A candidate sitting exactly at a
  90% bar clears it by luck 1.7% of the time on one look of 200 items and about
  40% of the time somewhere in thirty. So each look must clear a stricter
  interval than the last: z is 2.16 on the first and 4.15 on the thirtieth,
  which keeps the chance of a false advance at 5% across the whole migration.
  Each pass prints the look it is on and the z it had to clear. Rollback is not
  held to this. See [ADR-0021](../../adr/0021-an-advance-pays-for-every-look.md).
- **Health beats quality.** A candidate that errors or crawls reads as a rollback
  before its grades are read. Pass `--gateway http://127.0.0.1:8787` and
  `onpar migrate` takes the stage and the health numbers from the gateway.
  Without it, a live stage holds for want of a health signal.
- **Startup cannot move traffic.** The gateway refuses a share above zero on its
  command line. A candidate starts in shadow, and escalation goes through the
  control surface, which records a reason.

<img src="../../assets/looks.svg" alt="How often a migration loop falsely proposes an advance for a candidate sitting exactly at a 90% bar. With the same 95% interval on every look: 1.7% after 1 look, 11.1% after 7, 40.2% after 30. With an interval that widens each look: 0.9%, 1.1% and 1.1%. Measured over 4,000 simulated migrations." width="100%">

A shape proven below the bar is not a failure in shadow. Nothing is at risk
there, so the shape is pinned to the incumbent and the migration continues
around it. Under canary or a cut the same shape is live, and the same evidence
means stop.

## When it says no

`HOLD` is the answer above. Free text #4 has one graded item, and the gate wants
7 more before its interval means anything. Every pass so far has held for the
same reason, and `--status` shows the last five. A hold is not a failure of the run:
`migrate --step` exits 0 whatever the gate decided, so a nightly job does not
page anyone for a correct "not yet".

## The knobs that matter

- `--step` runs one pass. It is the default.
- `--status` shows where the migration is and runs nothing.
- `--install` prints a crontab fragment. It does not install it: a recurring job
  over your traffic is your decision. `--every-hours` sets the interval, 24 by
  default. Every pass is a look and each look raises what an advance must
  clear, so a weekly interval (`--every-hours 168`) reaches a proposal on less
  evidence than a nightly one.
- `--candidate-endpoint`, `--candidate-model` and `--resume` work as they do for
  `onpar prove`.
- `--incumbent-endpoint URL --require-non-inferior` adds a second condition to
  an advance: every shape must also read non-inferior to the incumbent's own
  re-run at `--margin` (five points by default). It can turn an advance into a
  hold and nothing else, and its interval widens with each look as the bar's
  does. See [ADR-0028](../../adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md).
- `--state PATH` moves the state file from `~/.onpar/migration.json`.
- For the shadow itself, start the gateway with
  `onpar observe --upstream URL --candidate URL`.

Next: [guard](70-guard.md) the receipt once traffic moves.
