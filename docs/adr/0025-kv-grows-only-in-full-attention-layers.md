# ADR-0025 — KV grows only in full-attention layers

**Status:** accepted · 2026-12-23

## Context

The solver sized the KV cache as `layers × per-layer bytes × context`. That
was right for every model in the catalogue until the 2026 generations, which
mix layer kinds. Read from each model's own `config.json` on 2026-12-23:

| Model | Layers | Full attention | The rest |
|---|---|---|---|
| Qwen3.5, 3.6, 3.8, Qwen4 | 32 to 64 | 1 in 4 | linear attention |
| Gemma 4 31B | 60 | 10 | sliding window, 1024 tokens |
| gpt-oss 20B and 120B | 24 and 36 | half | sliding window, 128 tokens |

Charging every layer for the whole context overstated Qwen3.5 by 4x. For
Gemma 4 31B at 32k context and 8 requests it gave 240 GB of KV where the
layout gives 26 GB. The error is in the safe direction, a model that fits is
reported as not fitting, but it is still a wrong number printed with a
`verified` flag beside it.

## Decision

A catalogue entry may declare how its layers differ. All four fields are
optional, and an entry without them is sized exactly as before.

- `kv_full_layers`: how many layers keep a cache that grows with context.
- `kv_window`: what each other layer keeps, in tokens. 0 for linear attention.
- `kv_full_heads`, `kv_full_head_dim`: the full layers' own shape, when the
  config gives them one (Gemma 4's global heads).
- `kv_state_elems`: elements of recurrent state a sequence holds across its
  linear-attention layers.
- `kv_shared_layers`: layers that reuse another layer's cache and keep none.

KV for one sequence is then
`full layers × per-layer × context + sliding layers × per-layer × (window +
slack) + linear state`. Slack is `WINDOW_SLACK_TOKENS`, 512: the engine keeps
a batch beyond the window. Linear state is charged at 4 bytes an element.
Every caller goes through `ModelSpec.kv_bytes(context)`.

`catalog_update.parse_config` reads the fields from `layer_types`,
`sliding_window`, `num_global_key_value_heads` and `global_head_dim`, looking
inside `text_config` when the config nests the language model there. A layer
type it does not know is refused, not sized.

## Two questions settled by reading engine source

Both were open when this was first written. Read in vLLM v0.35.0 on
2026-12-23; neither was run.

- **Linear-attention state is counted.** Each linear layer keeps a short
  convolution history and one matrix per value head, for every sequence:
  `(2·hk·nk + hv·nv)·(kernel − 1) + nv·hv·hk` elements, from
  `gated_delta_net_state_shape` in
  `vllm/model_executor/layers/mamba/mamba_utils.py`. For Qwen3.5 9B that is
  25 MB per sequence at 16 bits: nothing for one user, 6 GB for 256. It does
  not include vLLM's optional replay buffers, or state snapshots an engine
  keeps for prefix caching.
- **Gemma 4's `attention_k_eq_v` does not halve the cache.** The flag means
  keys and values share projection weights. `vllm/model_executor/models/gemma4.py`
  loads the one projection into both the K and V shards, so both are still
  computed and cached. Charging both is right.

## What this does not count

- **Short contexts.** The window term is charged in full even when the
  context is shorter than the window. That overstates by at most the window
  term itself (0.78 GB per sequence for Gemma 4 31B).
- **The Rust `ModelSpec`** in `onpar-core/src/spec.rs` still uses the
  all-layers formula. No catalogue entry reaches it today.

## Checked against a running engine

llama.cpp build 10210 on an M4 Max, 2026-12-23, `--ctx-size 8192 --parallel 1`.
The engine prints what it allocates; onpar's figure is from the formula above
applied to the model's own config.

| Model | What | llama.cpp printed | onpar computes |
|---|---|---|---|
| Qwen3-4B (dense, 36 layers) | KV | 1152.00 MiB | 1152.00 MiB |
| Qwen3.5-4B (8 of 32 full) | KV | 256.00 MiB, 8 layers | 256.00 MiB |
| Qwen3.5-4B | linear state | 50.25 MiB, 32-bit | 50.25 MiB |
| Gemma 4 E2B (3 full, 12 sliding, 20 shared) | full layers | 48.00 MiB, 3 layers | 48.00 MiB |
| Gemma 4 E2B | sliding layers | 12.00 MiB, 1024 cells | 12.00 MiB |

The same five figures are asserted in `catalog.demo()`.

Two of the five were wrong before the measurement and are why it was worth
making. The linear state was charged at 2 bytes an element; the engine keeps
it in 32 bits. The sliding layers were charged the window alone; the engine
allocated 1024 cells for a 512-token window, the window plus one micro-batch.

Not checked: vLLM, SGLang or MLX allocation for any of these; concurrency
above 1; and Gemma 4 26B and 31B themselves, whose config has no shared
layers and a 1024-token window. Their figures follow from the same formula.

## Consequences

Models with hybrid attention fit where they were refused, and their roofline
throughput rises, because decode reads less cache per token. Fourteen models
enter the catalogue with this change, all with architecture read from their
own configs.
