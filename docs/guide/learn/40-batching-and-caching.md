# How does one server handle many requests?

If each request needs the whole model, why do 8 users not need 8 machines?

**Batching** decodes many requests in one pass. The weights are read once for
all of them. Each request still needs its own KV cache.

**Continuous batching** changes the batch at every step. A finished request
leaves and a waiting one takes its slot at once, so the batch does not wait for
its slowest member.

A long new prompt can stall everyone else's next token. **Chunked prefill**
splits the prompt into pieces and runs them between decode steps
([arXiv 2403.02310](https://arxiv.org/abs/2403.02310)). onpar plans
2,048-token chunks for interactive work and 8,192 for batch.

## What is prefix caching?

Two requests often start with the same text: a system prompt, a list of tools.
The server can compute the KV cache for that start once and reuse it. That is
**prefix caching**. The match runs from the first token. One changed character
near the top, such as a timestamp, loses everything after it.

## Why does agent traffic share so much?

An agent works in a loop. Each step sends the whole conversation again, plus
one more tool result. Almost all of each prompt was in the one before. Two
published studies of coding agents found 90% or more of prompt tokens served
from cache
([GitHub Copilot traces](https://www.microsoft.com/en-us/research/wp-content/uploads/2026/08/ghcp_traces-6.pdf),
[TraceLab](https://arxiv.org/abs/2606.30560)). Your figure can differ.
onpar does not measure it for you today. Take it from your engine's cache
metrics or your provider's usage report.

## One worked example

Run on 2026-12-23 on an Apple M4 Max with 128 GB:

```text
$ onpar learn serving 6 --no-quiz

────────────────────────────────────────────────────────────
  [serving.6]  Continuous batching spends KV, not weights

  lesson serving·6 · continuous batching spends KV, not weights

  A batching engine decodes many requests in one pass. The weights
  are read once per step for the whole batch. Each request still
  holds its own KV cache.

  Qwen3.5 122B-A10B (MoE) at q4, 32k context, 96.0 GB usable:
    c=1   KV    0.8 GB  total   73.0 GB  fits               49 tok/s
    c=8   KV    6.0 GB  total   78.3 GB  fits              231 tok/s
    c=32  KV   24.0 GB  total   96.3 GB  DOES NOT FIT      382 tok/s

  tok/s is aggregate across the batch, roofline estimate, not measured.
  The KV budget runs out at 31 requests (fit.max_concurrency).
  For MoE the batched figure is optimistic: experts diverge per request.

  answer: No: 96.3 GB needed against 96.0 GB usable. The ceiling is 31.
```

Eight requests cost far less than eight machines. At 32 the caches no longer
fit, so the ceiling is memory, not the engine.

## What onpar does about it

- Below 15% shared prefix, the planner turns prefix caching off.
- At 55% or more on NVIDIA hardware, it picks SGLang.
- It caps the number of requests in a step by workload, because every extra one
  makes the step longer.
- The planner starts from 0% sharing. State yours with `--prefix-sharing` on
  `onpar build` or `onpar advise`, or the command it writes disables the cache.
  `--use-case agent` on `advise` assumes 90%.

The thresholds are calibration knobs in `src/onpar/plan.py`. onpar has not
measured them.

## What it does not do

onpar writes no load balancer. With two or more replicas, a request should go
to the one that already holds its prefix. llm-d's endpoint picker does that.
onpar does not configure it from a single server flag. The throughput figures
above are roofline estimates, not measurements under load.

Next: [which optimisation fits which work](45-use-cases.md).
