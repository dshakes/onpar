# Prove: per task, with intervals, or `?`

Is the open model on par with the one you pay for, task by task, and how sure
can you be?

`onpar prove` replays every eval item against the candidate and grades the reply
against your incumbent's answer. A replay is the whole step, not the bare prompt:
the system prompt, the earlier turns, the tool results and the tools offered all
go back exactly as the incumbent saw them. Grading is deterministic first.
Structural checks ask whether there is an answer and whether JSON is valid.
Task checks compare tool choice, arguments, exact matches and numbers. An LLM
judge is consulted only where those cannot decide, and only if you name one.

Every task shape gets a pass rate and a 95% Wilson score interval. A shape is
proven only when the whole interval clears the bar, 90% by default. The interval
is the point. At a perfect score the Wilson lower bound is n / (n + z²), with z²
about 3.84. Fifteen flawless items give a lower bound of about 0.80. It takes 35
flawless items, at about 0.901, to clear 90%. `samples_needed` in
`src/onpar/prove/stats.py` carries that arithmetic, and the report prints it for
every open shape.

The headline is a traffic-weighted verdict across shapes. Wilson does not cover
a weighted sum of proportions, so that figure is simulated from Jeffreys
posteriors and labelled as such. Scoring several shapes against one bar also
raises the chance that one passes by luck, so the report adds a Bonferroni line.

## The run

The candidate is qwen3-30b-a3b, served on this machine through llama.cpp at q8,
with thinking off and structured output enforced by grammar. The server was
started by hand with the flags `onpar run` prints, but with fewer slots
([serve](40-serve.md)).
`--replay-sessions` adds the whole-session check for the refund agent.

<!-- run: prove -->

## How to read it

- **Structured JSON is the one proven shape.** `100% [91–100]` over 40 items,
  every reply the JSON object the request asked for. The collector sends a
  captured `json_object` request as a `json_schema` for any object, which is
  the form grammar-constrained engines enforce. Had the server ignored it, the
  warning line would say so, and the shape would score as a server finding,
  not a model verdict.
- **The weighted verdict is `95% [89–96]`.** It is a sum over shapes, each counted
  by its share of traffic. The multiplicity line is the honest footnote: seven
  shapes scored against one bar, and under Bonferroni the one that clears it
  would not.
- **Free text #1 scored `92% [80–97]`.** It needs 525 graded items to clear a 90%
  bar at that rate.
- **Free text #2 scored `81% [66–91]`.** Its rate is below the bar, so more items
  will not clear it. The interval still reaches past 90%, so it is not proven off
  par either. On 2026-12-24 the same model and eval set gave `78% [63–89]`, one
  answer fewer, and the report called it off par. Two runs can differ by an answer,
  and that is enough to move a label. The shape stays on the incumbent both times.
- **Free text #3 scored `100% [88–100]` over 29.** It needs 35 items, so 6 more.
- **26 duplicate prompts were collapsed.** A prompt repeated within a shape is
  one observation asked twice. Every interval assumes independent items, so the
  copies merge, and an item passes only if every copy passed.
- **The judge was not used.** Every verdict above comes from deterministic
  graders.
- **COLLECTED reads 82 s** for 197 replies. `--resume` records each one under
  that prefix as it lands, so a second run asks nothing twice.

The engine probe confirms, in three requests to the same server, that it
answers, enforces the format and returns structured tool calls:

<!-- run: engine-probe -->

## The agentic block asks whether it made the same moves

![Agentic evals: one step teacher-forced on the left, the whole session replayed from the recording on the right](../../assets/agentic-replay.svg)

On the left, look at what goes back to the candidate: everything the incumbent
saw. On the right, look at where the session stops: at the first call the
recording cannot answer.

Each agent step is teacher-forced
([ADR-0020](../../adr/0020-agentic-evals-replay-the-step-not-the-prompt.md)).
The candidate gets the exact prefix the incumbent saw and is asked for one move.
Three graders read that move:

- **Tool choice.** Did it call the same tool, or answer in text where the
  incumbent called one?
- **Arguments against the schema.** Every argument object must satisfy the tool
  schema the request offered. A right tool with a wrong argument fails here.
- **Tool leak.** A call that arrives as text, with no `tool_calls`, is a server
  parser fault. The detail names the server flag, not the model.

Decision agreement is Cohen's kappa over the action at each step, so a workload
dominated by one action cannot flatter it. Here it is `100% [90–100]` over 36
steps, κ=1.00. Both tools were called on all 12 of their steps.

`--replay-sessions` then runs each session end to end. When the candidate makes
the incumbent's call, the recorded tool result is fed back and the next step is
asked. A different call, a text answer where a tool was called, or a call the
recording cannot answer ends the session there. A miss is a stop, never a live
tool call. It is a path metric: a different route to the same outcome reads as
diverged, and the report says so. Here 12 of 12 sessions followed the
incumbent's path to the end.

## The collector names server faults

Collection is the one step that sends anything, to the one endpoint you name.
A failed collection is not a failed answer. An item that got no reply is dropped,
the interval widens, and the count lost is printed beside the verdict. Two
faults get their own lines, from `src/onpar/prove/collect.py`:

- **Format not enforced.** Replies that ignore `response_format` are counted and
  named as a server setting.
- **Thinking exhausted the token budget.** A reasoning model that spends the
  whole budget thinking returns no content. The collector counts those replies
  and says to serve with thinking off, which `onpar run` does by default, or to
  raise the token limit. Only `content` is ever graded, never the reasoning.

## A judge, and what this run's judge did

No judge is built in. `--judge-endpoint URL --judge-model NAME` names one, and
the model is stamped on the receipt. Each comparison runs twice with positions
swapped, and a judge that changes its answer with the order is recorded as
uncertain, never averaged. This run added one, at no cost: the candidate's own
server, scoring the candidate against the incumbent.

<!-- run: prove-judge -->

The cells did not move, and the three judge lines say why. The judge agreed with
the deterministic graders on all 79 items both could score, so it is calibrated.
Its human agreement is unmeasured, so nothing it says can advance a cluster. And
it produced one decisive verdict in the whole run. The ledger `--judge-sample` wrote shows
what happened: across 374 comparisons, each pair asked in both orders, the judge
chose position A 153 times, position B once, and called the rest ties. One
preference survived the swap. For 67 pairs it picked the first reply in both
orders. For 18 it picked the first reply in one order and called a tie in the
other. The swap check turned all of those into "uncertain". A 30B model with
thinking off, judging its own family, leans to whatever it was shown first. The
product's answer to that is the right one: count nothing.

A judge's word counts only once a human has checked it:

1. `onpar prove ... --judge-sample judged.jsonl` appends every comparison the
   judge sees, and its answer, to a ledger.
2. `onpar label judged.jsonl` walks you through those comparisons blind, in the
   same order, with no sight of the judge's answer.
3. `onpar prove ... --judge-labels judged.jsonl` measures the human-agreement
   rate from that ledger.

Below 20 labelled comparisons or 75% agreement, judge cells render as unknown.
An unmeasured judge is reported as `UNMEASURED`, and the gate refuses to
advance on it. Evidence that rests on the judge alone never moves traffic.

### The judge's rate, corrected with your labels

Agreement says how often the judge matched you. It does not say which way it
errs: a judge can pass more than you would, or less. When `--judge-labels` is
given, `onpar prove` adds one line beside the judge's own rate. It is the pass
rate you would have got by labelling every decisive item yourself, estimated
from the judge's verdicts plus the labels you did make (prediction-powered
inference, normal approximation, 95% interval). It needs 30 usable labels. Below
that the line says how many more it needs and prints no number.

A label counts once per item. If you labelled both orderings and contradicted
yourself across the swap, the item is left out and the line counts it.

The limits, from a simulation (an estimate, not a measurement of your judge):

- At 30 labels the interval is about as wide as a Wilson interval on the labels
  alone: 0.22 against 0.20 for a judge that falsely passes 30% of the time, and
  0.19 against 0.20 for a perfect judge.
- It narrows usefully only when the judge is good and judged items far outnumber
  labels.
- Its main value is removing the judge's bias from the headline, not shrinking
  the interval.

It is a disclosure. No cell, verdict or decision reads it, and the receipt does
not carry it. Label a random sample: `onpar label` shows comparisons in key
order, which is effectively random, so stopping early still gives you one.

## Two builds can pass the same items or different ones

Two builds of one model can score the same headline rate and still get
different items right. A decision flip is an item whose verdict changed
between them: one build passes it, the other fails it.

Run it when you change something that should not matter. Two quantisations of
one model, two engines serving it, a serving flag on and off. Record the first
build with `--resume a`, record the second the same way, then pass the second
ledger back:

```
onpar prove evalset.json --resume a --versus b --versus-name q8 \
  --candidate-endpoint URL --candidate q4
```

`--versus` reads `b.candidate.jsonl` and contacts nothing. The verdict, the
receipt and the gate come from the primary run alone, unchanged.

The report gives one headline, "N of M paired items changed verdict", split by
which build passed. It adds an exact McNemar test on those flips, then one row
per task shape that has any, with both-pass, only-A, only-B and both-fail
counts and up to ten flipped item ids. A shape with fewer than six flips shows
no p-value, because no split that small can reach one worth reading. Items only
one build answered are counted as left out, never as failures.

Read a lopsided shape first. A shape that flips almost entirely one way is a
setting that changed what the model can do, such as an engine that enforces a
JSON schema where the other ignored the request. A scatter of flips both ways
under an equal headline is noise the rate was hiding.

It does not tell you which build is right in production. Both are graded
against the incumbent's recorded answers, by the same deterministic graders,
and two builds that fail the same item together read as agreement.

## When it says no

Look at the agentic block again: 100% decision agreement, κ=1.00, 12 of 12
sessions to the end, and five shapes at 100%. The verdict moves 20% of traffic,
the one shape with 40 items, and holds the rest.

A perfect score over 12 items is a lower bound of 76%, not a pass. Each open
shape says how many more graded items would settle it. Free text #2 is the
exception: at 81% [66–91] more items will not clear it.
The saving reads unknown because no cost was passed.

## What the incumbent scores against its own bar

The incumbent does not always repeat itself. Ask it the same request twice and
it will sometimes answer differently enough to fail the same graders. If it
matches its own recording 85% of the time on a shape, a 90% bar there asks the
candidate for more than the incumbent delivers. A candidate can still clear it,
by matching the recording more often than the re-run does, but a score just
under the bar no longer reads as a shortfall.

Pass `--incumbent-endpoint` and `prove` re-asks the incumbent. Where an item also
carries a recorded incumbent answer, the fresh reply is graded against the
recording with the same deterministic graders the candidate faces. Per shape the
report then prints that rate with its interval next to the candidate's, the
paired gap between them with a 95% interval, and a reading against a margin:
non-inferior, inferior, or not proven. When the incumbent's own re-run does not
clear the bar, it says so in plain words.

```
  INCUMBENT NOISE FLOOR  (disclosure only: no verdict above reads it)
    qa: incumbent re-run matches its recording on 80% [49–94] (n=10); candidate 100% [72–100]
      candidate − incumbent re-run +20.0 pts [-14.6–+47.9]: not proven at a 5-point margin
```

That block is synthetic: it comes from stubbed replies, not from a live
incumbent, and the feature has not met one yet. It changes no verdict and no
receipt. `--margin` sets the five-point tolerance, which is a judgement call;
re-asking costs money, so nothing here runs without `--incumbent-endpoint`
([ADR-0022](../../adr/0022-hold-the-incumbent-to-its-own-bar.md)).

### Requiring it

Add `--require-non-inferior` and a shape that clears the bar must also read
non-inferior, or it is held back. This can only hold traffic: it never moves a
shape the bar refused. "Not proven" holds too, so expect to need more items.
With no disagreement at all between the candidate and the re-run, about 54
paired items clear a five-point margin.

```
  NON-INFERIORITY REQUIRED  (5-point margin, against the incumbent's own re-run)
    0 of 1 shape(s) that cleared the 90% bar also read non-inferior
    held back: qa
    the receipt is unchanged: it records the bar, not this requirement
```

That is also from stubbed replies: a candidate at 190 of 200 against a re-run
that repeated itself every time. It clears a 90% bar and is five points behind,
which is not shown to be within five. `prove` exits 1 only when every shape
is held; with some held and some kept it exits 0 and names the held ones.
`onpar migrate` is stricter: it proposes an advance only when no shape is held.
The receipt is byte-identical with and without the flag
([ADR-0028](../../adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md)).

## Stopping early on a failing shape

Collection is the expensive step, and by default every item is asked before
any is graded. `--stop-early` asks eight items per shape at a time, grades them
as they land, and stops asking about a shape once it is shown to be off par.

```
    stopped early: bad after 8 of 80 items, at 0/8 graded. It will not clear the 90% bar (5% chance of a false stop across the run); 72 request(s) per side were not sent, and its interval below is over the items graded before the stop
```

It only ever stops to say no. A shape is never stopped early to call it on
par, so the flag cannot put anything in the receipt's proven set that a full
run would not. The 5% holds however often the test looks, which an ordinary
interval does not. It helps most on a clearly failing candidate: in simulation
a shape passing 50% of the time stops after a median of about 8 items, one at
70% after 23, one at 80% after 83. It needs deterministic graders, so it cannot be
combined with a judge
([ADR-0029](../../adr/0029-stop-asking-early-only-to-say-no.md)).

## The knobs that matter

- `--candidate-endpoint URL` collects the candidate's replies. Without it, a
  freshly distilled set has nothing to grade and is refused.
- `--candidate-model NAME` is the name the endpoint knows the model by, when it
  differs from `--candidate`.
- `--replay-sessions` adds the whole-session replay for agent workloads.
- `--resume PREFIX` records each reply as it lands and reuses it next time.
  Collection is the only step that spends real money.
- `--versus PREFIX` adds the decision-flips report against a second recorded
  ledger. `--versus-name` labels it.
- `--bar` sets the equivalence bar. The default is 0.9.
- `--incumbent-endpoint URL` re-asks the incumbent and prints its noise floor
  beside the bar; `--margin` sets the non-inferiority tolerance (default 0.05).
- `--require-non-inferior` holds back a shape that clears the bar without
  reading non-inferior. It changes the exit code, not the receipt.
- `--stop-early` stops asking about a shape once it is shown to be off par.
- `--incumbent-cost`, `--candidate-cost` and `--traffic-window` turn the saving
  into a range. Without them the saving reads unknown.
- `--fingerprints FILE` records what identified each model, so `onpar guard`
  can catch a silent swap later.
- `--out receipt.json` writes [the receipt](../reference/20-receipt.md).

Next: [migrate](60-migrate.md), shadow first.
