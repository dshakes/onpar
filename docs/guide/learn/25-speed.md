# Why is tokens per second a memory question?

**[Try it: watch one request read, then write](https://dshakes.github.io/onpar/learn/#tokens)** · **[then change the machine](https://dshakes.github.io/onpar/learn/#speed)**

**Prefill** reads your whole prompt, many tokens at once. **Decode** writes the
answer one token at a time. A **token** is a word or a piece of one.

![One request: a short prefill phase, then many one-token decode steps](../../assets/edu-prefill-decode.svg)

To write one token, the chip reads the active weights and the request's whole KV
cache from memory, and does little arithmetic on each byte. So the limit is
**bandwidth**, the bytes a second its memory can deliver.

![One token on an H100: what is read, what is computed, and how many people fit](../../assets/edu-silicon.svg)

## One worked example

Divide bytes per second by bytes per token and you have a ceiling, called a
**roofline**. Run on 2026-12-25 on an Apple M4 Max with 128 GB:

```text
$ onpar fit --explain llama-3.3-70b --context 32k

  decode is bandwidth-bound, and reads both:
    weights   65.8 GB/token  (70.6B active)
    kv cache  10.0 GB/token  (the whole cache, every token)
    total     75.8 GB/token at 72% of peak
  ~5 tok/s single-stream  (roofline estimate, not measured)
```

On the same machine Qwen3 30B-A3B is estimated at ~60 tok/s: it is a mixture of
experts, and reads 3.1 GB of its 28.4 GB of weights for each token.

## Why is it labelled an estimate?

Nothing was timed. The 72% is one constant, `BANDWIDTH_EFFICIENCY` in
`src/onpar/fit.py`, and no measurement that `onpar measure` accepted has checked it.
On NVIDIA the figure is 100%, set from one model, so the agreement with that same
recording is no independent proof. Prefill and scheduling are ignored. In a batch,
the figure for an MoE model is optimistic, because requests use different experts.

## How does an estimate become a measurement?

`onpar measure` times decode on a running server and reports the median and spread.

<!-- run: measure -->

Here it said no. The samples agreed within 0.4%, but the machine was busy: load per
core was 1.44 before and 1.41 after, over the limit of 0.80. A number taken on a busy
machine is worse than an estimate, because people trust it. On an idle L40S it
accepted 44.72 tokens a second
([recording](../_runs/aws-l40s-2026-12-25/09-measure.txt)).

By default it sends one request at a time. `--load 1,4,16` sends concurrent streams
and reports latency percentiles. Either result describes one machine, one moment and
one prompt shape.

Next: [shrinking the weights](30-quantisation.md).
