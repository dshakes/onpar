# Can an AI agent run this for you?

**[Try it: watch the crew work, then try to make it overstep](https://dshakes.github.io/onpar/learn/#agents)**

If an agent sizes the deployment, how do you know it did not invent a number? It
cannot write one
([ADR-0024](../../adr/0024-agents-propose-the-solver-disposes.md)).

`onpar crew` runs four roles over one log.

| Role | Job |
|---|---|
| profiler | turns your sentence into a use case and requirements |
| scout | sizes the catalogue against the hardware |
| tuner | plans the engine, settings and techniques |
| critic | checks the result and can block it. It cannot approve |

Each **fact** is a value plus the tool that produced it, tagged `computed`,
`estimate`, `assumed` (nobody stated it) or `measured` (timed on a server).

## One worked example

Run on 2026-12-25 on an Apple M4 Max with 128 GB. This is an excerpt: the models that
fit, the settings, the technique lists and the run log path are left out.

```text
$ onpar crew "a support agent with tool calls for 20 people"

  goal      "a support agent with tool calls for 20 people"

  PROFILER
    use case           agent
      from "agent"
    workload           interactive
    people             20
    concurrency        4  [assumed]
      4 of 20 people are taken to be waiting for an answer at the same moment. That is an assumed 1 in 5, not a measurement; say "20 at once" to plan for all of them
    context            32768  [assumed]
      not stated in the goal; say it to change the sizing
    (assumed) tool calling on: agent loops call tools
    (assumed) prefix sharing assumed 0.9: an agent sends its instructions and history again on every step. Nobody measured yours; `onpar distill` does, and `onpar advise --prefix-sharing` takes it
  SCOUT
    hardware           M4 Max · 96 GB usable
    candidate          qwen3.5-122b-a10b at q4
      75.9 GB needed, 20.1 GB free after it
    decode tok/s       48.3  [estimate]
      memory-bandwidth roofline, not measured
  TUNER
    engine             mlx
      Apple silicon: the CUDA engines cannot run here at all. MLX has the better batching story of the two Metal options.
    (memory) no measurement is stored for this exact stack

  READY TO SERVE, NOT TO CUT OVER
    Sized and configured. UNPROVEN: nothing here says this model is on par with the one you pay for. Only a receipt from `onpar prove` on your own traffic does. Assumed, not stated: concurrency, context.

  next, and it is yours to run:
    onpar run qwen3.5-122b-a10b --context 32768 --concurrency 4 --use-case agent   # serve it
    onpar measure   # turn the estimate into a measurement
    onpar observe --upstream <your API>   # record real traffic, redacted
    onpar distill && onpar prove   # the proof, with intervals
```

`[assumed]` is a sentence to confirm. `[estimate]` is a number nothing has timed.
Lines with no tag are computed. The four requests are an
assumption: one person in five is taken to be waiting for an answer at the same moment.
Say "20 at once" in the goal to plan for everyone.

## What does it remember?

A usable `onpar measure` result, stored against that exact hardware, engine, model and
quantisation for 30 days. An expired one is reported as expired and never used.

## Where is the AI?

Nowhere, by default. Each role runs ordinary code and nothing leaves your machine.
With `--brain-endpoint` you can name a model server. It may classify your goal and
write a summary. Its words are labelled as model-written, and a choice it makes is
tagged `assumed`.

## What may an agent never do?

- Move traffic.
- Read captured prompts as instructions. The crew reads no captured traffic.
- Send anything anywhere unless you name an endpoint.
- Declare a model on par.

It also does not start a server, tune by trial, or resume a run from its log.

Next: [training, adapters, chips and kernels](70-training-adapters-chips-kernels.md).
