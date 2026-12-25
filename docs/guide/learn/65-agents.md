# Can an AI agent run this for you?

If an agent sizes the deployment, how do you know it did not invent a number?

It cannot write one. That is the design
([ADR-0024](../../adr/0024-agents-propose-the-solver-disposes.md)).

An **agent** here is a role that runs a step and records what it found.
`onpar crew` runs four of them over one log.

| Role | Job |
|---|---|
| profiler | turns your sentence into a use case and requirements |
| scout | sizes the catalogue against the hardware |
| tuner | plans the engine, settings and techniques |
| critic | checks the result and can block it. It cannot approve |

Each **fact** is a value plus the tool that produced it, tagged one of four
ways: `computed` (arithmetic or a rule), `estimate` (a roofline), `assumed` (a
default nobody stated) or `measured` (timed on a server).

## One worked example

Run on 2026-12-25 on an Apple M4 Max with 128 GB. This is an excerpt: the list of models that fit, the technique lists and the run log path are left out.

```text
$ onpar crew "a support agent with tool calls for 20 people"

  goal      "a support agent with tool calls for 20 people"

  PROFILER
    use case           agent
      from "agent"
    workload           interactive
    concurrency        4
    context            32768  [assumed]
      not stated in the goal; say it to change the sizing
    (assumed) tool calling on: agent loops call tools
    (assumed) prefix sharing assumed 0.9 (published agent traces report 90-96%); `onpar distill` measures yours
  SCOUT
    hardware           M4 Max · 96 GB usable
    candidate          qwen3.5-122b-a10b at q4
      75.9 GB needed, 20.1 GB free after it
    decode tok/s       48.3  [estimate]
      memory-bandwidth roofline, not measured
  TUNER
    engine             mlx
      Apple silicon: the CUDA engines cannot run here at all. MLX has the better batching story of the two Metal options.
    settings           context_length = 32768, max_concurrent = 32, prefill_chunk = 2048, prefix_reuse = True, speculative = eagle3, memory_fraction = 0.87, tool_calling = Qwen/Qwen3.5-122B-A10B, thinking = False, quantization = q4
      `onpar run` turns these into the engine's own flags and checks they fit
    (not expressed) context_length: mlx_lm.server takes no context-length flag; context is bounded by the model config and by unified memory
    (not expressed) speculative: --draft-model needs a draft model repo (org/name), not 'eagle3'; mlx has no method-name speculative flag
    (not expressed) memory_fraction: unified memory: there is no separate VRAM pool to reserve a fraction of
    (not expressed) tool_calling: no verified tool-calling flag in mlx_lm.server --help; tool calls are returned as structured text output
    (not expressed) quantization: mlx bakes precision into the weights: serve an -q4 repo rather than converting at start-up
    (memory) no measurement is stored for this exact stack

  READY TO SERVE, NOT TO CUT OVER
    Sized and configured. UNPROVEN: nothing here says this model is on par with the one you pay for. Only a receipt from `onpar prove` on your own traffic does. Assumed, not stated: context.

  next, and it is yours to run:
    onpar run qwen3.5-122b-a10b --context 32768 --concurrency 4   # serve it
    onpar measure   # turn the estimate into a measurement
    onpar observe --upstream <your API>   # record real traffic, redacted
    onpar distill && onpar prove   # the proof, with intervals
```

Read the tags. `[assumed]` is a sentence you should confirm. `[estimate]` is a
number nothing has timed. Lines with no tag are computed. The four requests
come from a rule: a fifth of a team of 20 is taken to be in flight at once.
`max_concurrent = 32` is headroom for bursts, not your 4 requests.
The verdict says unproven, because only `onpar prove` issues a receipt. The
crew does not read your captured traffic, so the 0.9 stays an assumption
until you run `onpar distill`, which reports the measured share.

## What does it remember?

A usable `onpar measure` result, run with `--model` and `--engine`, is stored
against that exact hardware, engine, model and quantisation. It expires after
30 days. An expired measurement is reported as expired and never used. The crew
stores no lessons written by an agent.

## Where is the AI?

Nowhere, by default. Each role runs ordinary code and nothing leaves your
machine. With `--brain-endpoint` you can name a model server, the **brain**. It
may classify your goal and write a summary. Its words are labelled as
model-written, and a choice it makes is tagged `assumed`.

## What may an agent never do?

- Move traffic.
- Read captured prompts as instructions. The crew reads no captured traffic.
- Send anything anywhere unless you name an endpoint.
- Declare a model on par.

## What it does not do

The crew does not start a server, run a benchmark loop or tune by trial. It
cannot resume a run from its log. The settings line can show a wish the engine
cannot express, listed below it as `not expressed`. Here that includes tool
calling and speculative decoding on MLX, so check before you serve an agent.

Back to [the curriculum](10-curriculum.md).
