# How do you prove a model is on par?

**[Try it: narrow the interval, then move the traffic](https://dshakes.github.io/onpar/learn/#proof)**

The **incumbent** is what you pay for today. The **candidate** is what you want to
move to. A public benchmark is someone else's exam, so onpar uses yours.

- **Offline**, `onpar prove` sends your recorded requests to the candidate and grades
  each reply against the incumbent's, item by item.
- **Live**, **shadow traffic** copies each request to the candidate while users still
  get the incumbent's answer. The copy is timed, not graded.

Code grades first: is there an answer, is the JSON valid, was the same tool called.
An LLM **judge** is asked only where code cannot decide.

## Why is a percentage not enough?

A **confidence interval** is the range the true pass rate plausibly sits in, given
how many items you graded. onpar uses the Wilson score interval. A task shape is
proven only when the whole interval clears the bar, 90% by default. Fifteen items,
all passed, give about 80% to 100%, which does not clear it. It takes 35 flawless
items.

## One worked example

<!-- run: receipt -->

A **receipt** records what was proven, on which eval set. The top block lists what is
not proven and how many items each line needs. A line with no such number has a pass
rate below the bar, and more items will not help it. Only one shape clears the bar
here, so only 20% of traffic can move.

## Why can a judge alone never move traffic?

A judge is a model with its own errors. onpar asks it twice with the answers swapped,
and a judge that changes its mind counts as uncertain. Its agreement with a human
stays `UNMEASURED` until you label a sample with `onpar label`. A shape whose case
rests only on judge scores cannot advance.

## Why looking every night costs something

![How often a nightly loop wrongly proposes an advance, with and without a stricter interval at each look](../../assets/looks.svg)

A candidate sitting exactly at the bar gets through by luck about 40% of the time
over 30 looks. So each pass of `onpar migrate` demands a wider interval than the last
([ADR-0021](../../adr/0021-an-advance-pays-for-every-look.md)). `onpar prove
--stop-early` stops asking about a shape that is clearly failing, and never stops
early to call one on par
([ADR-0029](../../adr/0029-stop-asking-early-only-to-say-no.md)).

## Moving, and moving back

An advance is a proposal: 5%, 25%, 50%, then everyone. A person moves the traffic
each time. With automatic rollback on, the gateway goes back to shadow by itself when
the candidate's errors run 2 points above the incumbent's, or its p95 latency doubles
([ADR-0030](../../adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)).
Later, `onpar guard receipt.json` says whether the receipt still holds.

## What it does not do

The incumbent does not always repeat itself. `--incumbent-endpoint` shows how often it
matches its own recording
([ADR-0022](../../adr/0022-hold-the-incumbent-to-its-own-bar.md)), and
`--require-non-inferior` can hold traffic back on that basis
([ADR-0028](../../adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md)).
Neither has met a live incumbent. A receipt says nothing about traffic you never
captured. Details: [prove](../loop/50-prove.md), [migrate](../loop/60-migrate.md),
[guard](../loop/70-guard.md).

Next: [agents that propose while code decides](65-agents.md).
