# How does one server handle many requests?

**[Try it: fill the seats](https://dshakes.github.io/onpar/learn/#batching)** · **[then reuse a prompt](https://dshakes.github.io/onpar/learn/#caching)**

**Batching** writes a token for many requests in one pass, so the weights are read
once for all of them. Each request still needs its own KV cache.

**Continuous batching** changes the batch at every step. A finished request leaves
and a waiting one takes its slot, so nobody waits for the slowest.

On an NVIDIA L40S on 2026-12-25, vLLM served Qwen3.5 9B with short prompts
([recording](../_runs/aws-l40s-2026-12-25/10-load.txt)):

| Requests at once | All together, tokens a second | Each request | First token |
|---|---|---|---|
| 1 | 44.5 | 44.7 | 34 ms |
| 4 | 161.9 | 41.2 | 78 ms |
| 16 | 588.0 | 37.6 | 88 ms |
| 32 | 1005.9 | 32.5 | 158 ms |

The limit is memory: `onpar fit` prints how many requests your machine can hold.

A long new prompt can stall everyone else's next token. **Chunked prefill** splits
it up ([arXiv 2403.02310](https://arxiv.org/abs/2403.02310)). onpar plans
2,048-token chunks for interactive work and 8,192 for batch.

## Three things called "the cache"

- **The KV cache**: one conversation's notes.
- **The prefix cache**: notes kept for a beginning that many requests share. It
  matches from the first token, so a timestamp at the top loses everything after it.
- **The eviction rule**: which notes go when memory is full. Usually the least
  recently used.

Agents share a lot, because each step sends the whole conversation again. In our
recorded sample `onpar distill` estimated that about 56% of prompt tokens were a
re-sent prefix ([recording](../_runs/distill.txt)). It is a lower bound for that
sample, and yours will differ.

## What onpar does about it

- Below 15% shared prefix, the planner turns prefix caching off.
- At 55% or more on NVIDIA, it picks SGLang.
- It starts from 0%. State yours with `--prefix-sharing` on `onpar build` or
  `onpar advise`, or the command it writes disables the cache.

The thresholds are knobs in `src/onpar/plan.py`. onpar has not measured them.

## What it does not do

onpar writes no load balancer. With several replicas, a request should go to the one
that already holds its prefix. llm-d's endpoint picker does that.

Next: [which optimisation fits which work](45-use-cases.md).
