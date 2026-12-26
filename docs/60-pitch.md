# onpar for investors

One page, checked on 2026-12-25 against onpar 1.8.0. Market facts are from the [landscape page](10-landscape.md), which links its sources. **There are no users, no revenue and no letters of intent.**

## What it is

onpar shows a team which of its AI work an open model can do as well as the paid one, on that team's own requests, and then moves that work across with a way back.

## The problem

A support product sends four kinds of request to a paid model: sorting tickets, reading invoices, writing summaries and issuing refunds. An open model could probably do some of that on hardware the company controls. Nobody can say which part, so nothing moves.

Public benchmarks do not settle it, because they are not the company's requests. A trial by hand does not settle it either. In [the recorded test](guide/_runs/receipt.txt) onpar sorted such requests into seven groups. The open model scored 81% or more on every one, and only one group could be called proven. The other six had too few examples, or missed the bar. onpar said so.

That test is a script imitating such a company. It is not a customer.

## Why now

- **The interfaces are splitting.** OpenAI's GPT-6 family needs its newer Responses API to call tools, and the Assistants API was removed on 26 August 2026. Open models are still trained on the older format. Moving now takes translation and testing, not a change of address.
- **Running your own got practical.** vLLM, SGLang and llama.cpp have all shipped releases this month, and llm-d reached 1.0 in October.
- **The neutral test tools changed hands.** promptfoo is now part of OpenAI, and OpenAI listed its hosted Evals for shutdown on 30 November 2026.

## What is built, and what backs it

| Built | Evidence |
|---|---|
| Sizing for 28 models, with the arithmetic shown | [Two GPU runs](guide/_runs/aws-second-run-2026-12-25/). The first run proved the sizing wrong. The second showed the fix |
| Starting a model on the right engine | [1,006 tokens a second](guide/_runs/aws-l40s-2026-12-25/10-load.txt) across 32 requests on one NVIDIA L40S |
| A verdict with an interval, and a receipt anyone can check again | [The receipt](guide/_runs/receipt.txt): one task proven, six not |
| An app and four planning agents | [Recordings](https://dshakes.github.io/onpar/demos/) on one Mac |
| Capture, gradual cutover and automatic way back | [Tests against stub servers](../onpar-gateway/tests/auto_rollback.rs) only |

Version 1.10.0. 3887 tests (3539 Python, 348 Rust). 35 decision records. Open source, Apache-2.0. [Every claim and how it was checked](trust.md).

## What is not

- Nobody has used it on real requests. **This is the largest risk, and it is open.**
- No real cutover, and no way back exercised on a real failure.
- No AMD, Intel or Google TPU run. The app has run on one Mac.
- One person builds it.

[The ranked list](95-ga-readiness.md).

## Who it is for first

Engineering teams with a large bill for a paid model, someone who can run a server, and a finance team asking about the bill. The way in is one free command, `uvx --from onpar onpar fit`, which needs no account and reads no requests.

After that, organisations that must keep data in-house and need a record of why they chose a model. A receipt is that record. Neither group has been interviewed in a way this repo records.

## How it could make money

These are guesses. None has been tested with a buyer, and none of the paid parts exists.

1. **Sell the control layer.** The full loop stays free. Teams pay for single sign-on, roles, a signed audit trail and many clusters in one view.
2. **Sell the watch.** A managed service re-checks receipts when a model, price or provider changes.
3. **Charge by spend moved.** Price follows the bill that was replaced, not the number of seats.

The first thing to learn is whether the pain comes back. A migration that happens once is a project, not a subscription. Hypothesis 2 depends on it.

## Who else does this

| Product | Where it is ahead | What it does not do |
|---|---|---|
| [rightmodeler](https://github.com/rightmodeler/rightmodeler) | The closest. It insists on a judge from another vendor, and delivers the change as a pull request | Size hardware, write serving config, move traffic |
| [Kitaru](https://github.com/zenml-io/kitaru) | Replays whole sessions, imports traces from six tools | Size hardware, state an interval, move traffic |
| [Langfuse](https://github.com/langfuse/langfuse), Braintrust | Established, and already run experiments on production traces | Capture as a proxy, size hardware, move traffic |
| [LiteLLM](https://github.com/BerriAI/litellm) | Already in the request path, 140+ providers. It could add this | Judge quality |
| [llmfit](https://github.com/AlexsJones/llmfit) | Better interfaces and shared benchmarks for "what fits this computer" | Test your requests |
| LM Studio | Far better at chat and browsing models | Compare with the model you pay for |

onpar's difference is the whole path in one tool: your requests, a verdict that can say "not proven", the hardware, the move and the way back. Any one step can be copied. No product on the landscape page has all of them.

## What could kill it

- **Paid models get cheap enough** that nobody bothers to move.
- **A tool already in the path adds it.** LiteLLM is the likeliest.
- **Too few examples per task.** Six of seven tasks came back unproven. If real teams see the same, the honest answer is slow, and a rival with a looser bar looks better.
- **Trust.** It asks to read a company's most private data. It has had no outside security audit.
- **One maintainer.**

## What the next 90 days should prove

| Question | What would answer it |
|---|---|
| Will a team point it at real requests? | Three teams do, and one lets the recording be published |
| Does it find work that can move? | At least one team gets a proven task it did not expect, or a refusal it agrees with |
| Does the way back work? | One real cutover through 5%, with the return exercised on purpose |
| Will anyone pay? | One paid pilot, at any price |

If no team will share requests in 90 days, the capture step is wrong, and the product should start from logs that teams already keep.
