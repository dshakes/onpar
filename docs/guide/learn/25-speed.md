# Why is tokens per second a memory question?

Your accelerator does trillions of operations a second. Why does it write only
tens of tokens?

A request has two phases. **Prefill** reads your whole prompt, many tokens at
once. **Decode** then writes the answer, one token at a time. A **token** is a
piece of a word, the unit a model reads and writes.

To write one token, the chip reads the active weights and the request's whole
KV cache from memory. It does little arithmetic on each byte. So it spends the
time moving bytes, not computing. **Bandwidth** is how many bytes a second the
memory can deliver.

![One request: a short prefill phase, then many one-token decode steps](../../assets/edu-prefill-decode.svg)

Look at the right-hand side. Every one of those steps reads the weights again.

## One worked example

Divide bytes per second by bytes per token and you have a ceiling on tokens per
second. That ceiling is called a **roofline**. On Apple silicon onpar assumes a
decode loop reaches 72% of the memory's peak bandwidth (100% on NVIDIA).

Run on 2026-12-25 on an Apple M4 Max with 128 GB:

```text
$ onpar fit --explain llama-3.3-70b --context 32k

Llama 3.3 70B @ q8, 32,768 ctx, concurrency 1

  weights   70.6B params x 8 bits / 8           =   65.8 GB
            8 bits: llama.cpp loads weights already converted to q8
  kv cache  327,680 B/tok x 32,768 tok x 1   =   10.0 GB   (GQA)
  overhead  8% of weights + 1.5 GB floor      =    6.8 GB
  --------------------------------------------------------------
  required                                            82.5 GB
  usable                                              96.0 GB
  headroom                                            13.5 GB

  decode is bandwidth-bound, and reads both:
    weights   65.8 GB/token  (70.6B active)
    kv cache  10.0 GB/token  (the whole cache, every token)
    total     75.8 GB/token at 72% of peak
  ~5 tok/s single-stream  (roofline estimate, not measured)

  verdict: FITS
```

The M4 Max moves 546 GB a second. At 72% that is about 393 billion bytes a second. Each
token needs 75.8 GB of reading, so the answer is about 5 tokens a second. A
**GB** in the output is 2^30 bytes, while the bandwidth figure counts 10^9
bytes. onpar handles the conversion.

An MoE model reads only its active experts, so it can be larger and faster:

Run on 2026-12-25 on an Apple M4 Max with 128 GB:

```text
$ onpar fit --explain qwen3-30b-a3b --context 32k

Qwen3 30B-A3B (MoE) @ q8, 32,768 ctx, concurrency 1

  weights   30.5B params x 8 bits / 8           =   28.4 GB   (MoE: ALL experts resident)
            8 bits: llama.cpp loads weights already converted to q8
  kv cache  98,304 B/tok x 32,768 tok x 1   =    3.0 GB   (GQA)
  overhead  8% of weights + 1.5 GB floor      =    3.8 GB
  --------------------------------------------------------------
  required                                            35.2 GB
  usable                                              96.0 GB
  headroom                                            60.8 GB

  decode is bandwidth-bound, and reads both:
    weights    3.1 GB/token  (3.3B active)
    kv cache   3.0 GB/token  (the whole cache, every token)
    total      6.1 GB/token at 72% of peak
  ~60 tok/s single-stream  (roofline estimate, not measured)

  verdict: FITS
```

## Why is it labelled an estimate?

Nothing was timed. The 72% is one constant, `BANDWIDTH_EFFICIENCY` in
`src/onpar/fit.py`, used for every engine on hardware other than NVIDIA. It has not
been checked against a measurement that `onpar measure` accepted. The 100% for
NVIDIA was set from one model on one L40S, where vLLM decoded 44.7 tokens a second.
The figure also ignores prefill and scheduler overhead. At batch sizes above one, the figure for an MoE model is
optimistic, because different requests use different experts.

## How does an estimate become a measurement?

`onpar measure` sends timed requests to a running server. It times decode only,
from the first token to the last, and reports the median and the spread.

<!-- run: measure -->

On that run `measure` said no. It refuses a result when the samples spread by
more than 20%, or when the load per core is above 0.80. The samples agreed
within 0.4%, but the load was 1.44 per core before and 1.41 after. So the 89 tok/s
median is not a measurement, and the estimate stands. The day before, on the same
machine under a heavier load, the same command gave 35. A number taken on a busy
machine is worse than an estimate, because people trust it.

## What it does not do

By default `measure` sends one request at a time. `--load 1,4,16` sends concurrent
streams and reports latency percentiles instead: on that L40S, vLLM went from 44.5
tokens a second with one stream to 1,006 with 32
([run](../_runs/aws-l40s-2026-12-25/10-load.txt)). Either result describes one
machine, one moment and one prompt shape.

Next: [shrinking the weights](30-quantisation.md).
