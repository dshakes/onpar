# How do you prove a model is on par?

A benchmark says the open model is as good. Why is that not enough?

A benchmark is someone else's exam. The question is whether the candidate
matches your current model on your tasks. The **incumbent** is what you pay for
today. The **candidate** is what you want to move to.

The proof runs in two places.

- **Offline**, `onpar prove` sends your recorded requests to the candidate and
  grades each reply against the incumbent's. The comparison is **paired**: both
  answer the same item.
- **Live**, **shadow traffic** copies each request to the candidate while users
  still get the incumbent's answer. The copy is timed, not graded: the grades
  come from re-asking the candidate the requests you captured.

Code grades first: is there an answer, is the JSON valid, was the same tool
called. An LLM **judge** is asked only where code cannot decide.

## Why is a percentage not enough?

A **confidence interval** is the range the true pass rate plausibly sits in,
given how many items you graded. onpar uses the Wilson score interval. A task
shape is proven only when the whole interval clears the bar, 90% by default.

Fifteen items, all passed, give an interval of about 80% to 100%. That does not
clear 90%. It takes 35 flawless items.

## One worked example

<!-- run: receipt -->

A **receipt** is the record of what was proven, on which eval set. Read the top
block first. It lists what is not proven, and how many items each line needs. A
line with no such number, like free text #2, has a pass rate below the bar, and
more items will not help it. Only one shape clears the bar, so only 20% of traffic
can move. A shape whose whole interval sits below the bar would be printed first of
all, under `MUST STAY`.

## Why can a judge alone never move traffic?

A judge is a model with its own errors. onpar asks it twice with the answers
swapped. A judge that changes its mind with the order counts as uncertain. Its
agreement with a human stays `UNMEASURED` until you label a sample with
`onpar label`. A shape whose case rests only on judge scores cannot advance.
The judge model is named in every report.

## Why looking every night costs something

![How often a nightly loop wrongly proposes an advance, with and without a stricter interval at each look](../../assets/looks.svg)

Look at the line that climbs. A candidate sitting exactly at the bar gets
through by luck about 40% of the time over 30 looks. So each pass of
`onpar migrate` demands a wider interval than the last
([ADR-0021](../../adr/0021-an-advance-pays-for-every-look.md)).

The same trap is inside a single run. Grading as replies arrive and stopping
when the answer looks clear is another way of looking many times. `onpar prove
--stop-early` does it with a test built for that: it is allowed to be checked
after every item and still be wrong at most 5% of the time. onpar uses it in
one direction only, to stop asking about a shape that is clearly failing. It
never stops early to call a shape on par
([ADR-0029](../../adr/0029-stop-asking-early-only-to-say-no.md)).

An advance is a proposal. A person moves the traffic. Later,
`onpar guard receipt.json` says whether the receipt still holds: has the model
changed behind its name, or has your traffic moved?

## What it does not do

The incumbent does not always repeat itself. `--incumbent-endpoint` shows how
often it matches its own recording, as a disclosure that changes no verdict
([ADR-0022](../../adr/0022-hold-the-incumbent-to-its-own-bar.md)). Add
`--require-non-inferior` and a shape must also be shown to be within five
points of that re-run before it can advance, which can only hold traffic back
([ADR-0028](../../adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md)).
Neither has met a live incumbent. A receipt says nothing about traffic you never
captured. Details: [prove](../loop/50-prove.md),
[migrate](../loop/60-migrate.md), [guard](../loop/70-guard.md).

Next: [agents that propose while code decides](65-agents.md).
