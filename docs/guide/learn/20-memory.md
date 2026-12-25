# What does serving a model cost in memory?

**[Try it: fill a machine until it refuses](https://dshakes.github.io/onpar/learn/#memory)**

A served model holds three things in accelerator memory.

- **Weights**: the model's learned numbers. Parameters times bits per weight, divided
  by 8. The engine decides the bits: see [quantisation](30-quantisation.md).
- **KV cache**: a key and a value for every token already read. It grows with
  context length, and every concurrent request has its own.
- **Overhead**: working memory. onpar charges 8% of the weights plus 1.5 GB, a
  calibration knob rather than a law.

<!-- run: fit-explain -->

Read the KV line first. Halve the context or the concurrency and you halve that
term. The weights do not move.

## Four ways to size it wrong

**[Try it: size it right and wrong, side by side](https://dshakes.github.io/onpar/learn/#attention)**

![KV cache size per request against context length, for three attention layouts](../../assets/edu-kv-growth.svg)

The scale is logarithmic.

1. **Mixture of experts (MoE).** Each token uses a few experts, which saves compute
   and not memory: the next token may need different ones. Size on total parameters.
2. **Grouped-query attention (GQA).** Several heads share one key and value set. Use
   `kv_heads`, not the number of heads. The wrong count is up to 8 times too much.
3. **Multi-head latent attention (MLA).** DeepSeek-family models store one short
   vector of length `kv_lora_rank`. DeepSeek V3 costs 62,464 bytes a token. The GQA
   formula gives 3,997,696, which is 64 times too much.
4. **Hybrid attention.** Only the full-attention layers grow with context. The rest
   keep a fixed window or a fixed state. In Gemma 4 31B that is 10 layers of 60. At
   32k tokens and 8 requests they need 29 GB of cache; charging every layer gives 240
   ([ADR-0025](../../adr/0025-kv-grows-only-in-full-attention-layers.md)).

A catalogue entry that declares MLA without `kv_lora_rank` is refused.

## What has been checked

- llama.cpp on an M4 Max printed the same KV sizes onpar computes for Qwen3-4B
  (1152.00 MiB at 8,192 tokens) and Qwen3.5-4B (256.00 MiB, plus 50.25 MiB of fixed
  state). The Gemma 4 pair is in ADR-0025.
- SGLang 1.0.1 on an NVIDIA L40S allocated 32,742 bytes a token for Qwen3.5 9B.
  onpar computes 32,768 ([recordings](../_runs/aws-l40s-2026-12-25/)).

Not checked: the bytes per token vLLM or MLX allocate, SGLang on any other model,
and llama.cpp above one request at a time.

Next: [why speed depends on memory](25-speed.md).
