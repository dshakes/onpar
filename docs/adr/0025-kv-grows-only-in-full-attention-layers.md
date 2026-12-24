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

KV for one sequence is then
`full layers × per-layer × context + other layers × per-layer × window`.
Every caller goes through `ModelSpec.kv_bytes(context)`.

`catalog_update.parse_config` reads the fields from `layer_types`,
`sliding_window`, `num_global_key_value_heads` and `global_head_dim`, looking
inside `text_config` when the config nests the language model there. A layer
type it does not know is refused, not sized.

## What this does not count

- **Linear-attention state.** A linear layer keeps a fixed-size recurrent
  state per sequence. Its size was not derived from the config and is not
  counted; it does not grow with context and sits inside the overhead
  allowance. Measuring a Qwen3.5 server is the way to replace this sentence
  with a number.
- **Short contexts.** The window term is charged in full even when the
  context is shorter than the window. That overstates by at most the window
  term itself (0.78 GB per sequence for Gemma 4 31B).
- **Gemma 4's `attention_k_eq_v`.** If keys and values share storage the
  full-layer figure is up to 2x high. The flag's effect on the cache was not
  confirmed, so both are still charged.
- **The Rust `ModelSpec`** in `onpar-core/src/spec.rs` still uses the
  all-layers formula. No catalogue entry reaches it today.

None of this has been checked against a running engine's reported KV usage.

## Consequences

Models with hybrid attention fit where they were refused, and their roofline
throughput rises, because decode reads less cache per token. Fourteen models
enter the catalogue with this change, all with architecture read from their
own configs.
