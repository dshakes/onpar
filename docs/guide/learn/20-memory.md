# What does serving a model cost in memory?

Why does a 30 GB model need 56 GB, and why can a bigger model need less than a
smaller one?

A served model holds three things in accelerator memory.

- **Weights** are the model's learned numbers. Their size is the number of
  parameters times the bits used for each one, divided by 8. The engine decides the
  bits: see [quantisation](30-quantisation.md).
- **KV cache** is what the model remembers about the text it has already read.
  Attention stores a key and a value for every token, so it never reads that
  token from scratch again. The cache grows with context length, and every
  concurrent request has its own.
- **Overhead** is working memory: activations and allocator gaps. onpar charges
  8% of the weights plus 1.5 GB. That figure is a calibration knob, not a law.

## One worked example

<!-- run: fit-explain -->

Read the KV line first. One token costs 98,304 bytes. Multiply by 32,768 tokens
of context and by 8 requests, and the cache is nearly as large as the weights.
Halve the context or the concurrency and you halve that term. The weights do
not move.

## Four ways to size it wrong

![KV cache size per request against context length, for three attention layouts](../../assets/edu-kv-growth.svg)

Look at the gap between the lines. It is a log scale.

**Mixture of experts (MoE).** The model is split into many "experts", and each
token uses a few of them. That saves compute. It does not save memory, because
the next token may need a different expert. All of them stay loaded.

**Grouped-query attention (GQA).** Classic attention keeps one key and value
set per attention head. GQA lets several heads share one set. Size the cache
with `kv_heads`, the number of sets, not with the number of heads. The wrong
count overstates the cache by up to 8 times.

**Multi-head latent attention (MLA).** DeepSeek-family models compress keys and
values into one short vector, the latent. Its length is `kv_lora_rank`. For
DeepSeek V3 the latent costs 62,464 bytes per token. The GQA formula gives
3,997,696, which is 64 times too much.

**Hybrid attention.** Some models keep a growing cache in only a few layers.
The other layers keep a fixed window of recent tokens, or a fixed-size state.
Only the full-attention layers grow with context.

Run on 2026-12-25 on an Apple M4 Max with 128 GB:

```text
$ onpar fit --explain gemma-4-31b --context 32k --concurrency 8

Gemma 4 31B @ q8, 32,768 ctx, concurrency 8

  weights   31.3B params x 8 bits / 8           =   29.2 GB
            8 bits: mlx loads weights already converted to q8
  kv cache  81,920 B/tok x 32,768 tok x 8   =   29.4 GB   (GQA)
            10 of 60 layers are full attention; the rest keep a 1,024-token window, 1.17 GB per sequence (included)
  overhead  8% of weights + 1.5 GB floor      =    3.8 GB
  --------------------------------------------------------------
  required                                            62.4 GB
  usable                                              96.0 GB
  headroom                                            33.6 GB

  decode is bandwidth-bound, and reads both:
    weights   29.2 GB/token  (31.3B active)
    kv cache   3.7 GB/token  (the whole cache, every token)
    total     32.8 GB/token at 72% of peak
  ~11 tok/s single-stream  (roofline estimate, not measured)

  verdict: FITS
```

Charging all 60 layers for the whole context gives 240 GB of cache for this
request instead of 29 GB
([ADR-0025](../../adr/0025-kv-grows-only-in-full-attention-layers.md)).

## What onpar does about it

`onpar fit` adds the three terms for every catalogue model and compares the sum
with usable memory. `--explain` prints the arithmetic with your machine's
values. A catalogue entry that declares MLA without `kv_lora_rank` is refused.

## What has been checked

Five of these figures were compared with what a running engine allocates.
llama.cpp printed 1152.00 MiB of KV for Qwen3-4B at an 8192-token context,
256.00 MiB for Qwen3.5-4B, whose full attention is in 8 of 32 layers, and
50.25 MiB for that model's linear-attention state. onpar computes the same
three numbers. The Gemma 4 pair is in
[ADR-0025](../../adr/0025-kv-grows-only-in-full-attention-layers.md), with
the two terms the measurement corrected.

On an NVIDIA L40S, SGLang 1.0.1 allocated 32,742 bytes per token for Qwen3.5 9B.
onpar computes 32,768. The same run showed the weights were wrong: onpar counted 8
bits and both vLLM and SGLang loaded the 16 the model is published at. onpar now
counts weights at the precision the engine loads
([ADR-0031](../../adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md)).

Not checked: the bytes per token vLLM or MLX allocate, SGLang on any other model,
and llama.cpp above one request at a time.

Next: [why speed depends on memory](25-speed.md).
