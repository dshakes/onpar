# What is speculative decoding, and when does it hurt?

**[Try it: race a model that guesses ahead](https://dshakes.github.io/onpar/learn/#drafting)**

Something cheap proposes a few tokens, the **draft**. The large model, the
**target**, checks them all in one pass, keeps the ones it agrees with and drops the
rest. With standard verification the output still follows the target model. A wrong
draft costs time, not quality.

## Who proposes the draft?

| Method | Where the draft comes from | Extra checkpoint |
|---|---|---|
| draft model | a smaller model with the same vocabulary | yes |
| `eagle3` | a small head trained for the target ([arXiv 2503.01840](https://arxiv.org/abs/2503.01840)) | yes |
| `mtp` | a multi-token-prediction head the model ships with | usually no |
| `ngram` | text copied from the prompt | no |
| `suffix` | patterns in earlier requests and this one ([arXiv 2411.04975](https://arxiv.org/abs/2411.04975)) | no |
| `dflash` | a drafter that fills a whole block in one pass ([arXiv 2602.06036](https://arxiv.org/abs/2602.06036)) | yes |

## Why can it hurt under load?

Drafting spends spare compute. One request leaves plenty. A full batch leaves none,
and the checking competes with real tokens. Where that turns depends on the method,
the model and the hardware.

onpar plans drafting up to 16 concurrent requests, and never for batch work. Sixteen
is a judgement (`MAX_SPEC_DECODE_CONCURRENCY` in `src/onpar/plan.py`), not a
measurement.

## Which engine takes which flag?

| Engine | What onpar emits |
|---|---|
| vLLM, llm-d | `--speculative-config` with a JSON object |
| SGLang | `--speculative-algorithm`, plus `--speculative-draft-model-path` except for `ngram` |
| llama.cpp | `--spec-type`, plus `--model-draft` with a GGUF file |
| MLX | `--draft-model` with a model repository |
| Ollama | nothing |

A trained method with no checkpoint named is refused and listed as `NOT EXPRESSED`:
a drafter cannot be guessed from the target's name. On MLX, loading a draft model
turns batching off, so use it for one user at a time.

## What it does not do

onpar has measured no speed-up here. Run your server with drafting on and off, and
time both at the concurrency you will really have.

Next: [sharing work between requests](40-batching-and-caching.md).
