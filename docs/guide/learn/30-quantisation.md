# What does quantisation buy, and what does it cost?

**[Try it: drop from 16 bits to 4 and watch the rounding](https://dshakes.github.io/onpar/learn/#quantisation)**

**Quantisation** stores each weight in fewer bits. The number of weights stays the
same.

| Label | Bits onpar charges per weight | What it is |
|---|---|---|
| `fp16`, `bf16` | 16 | the formats models are usually published in |
| `fp8`, `q8` | 8 | an 8-bit checkpoint |
| `q4` | 4.5 | a 4-bit checkpoint, plus the scale factors it carries |

These are sizing labels from `QUANT_BITS` in `src/onpar/catalog.py`, not methods.
AWQ, GPTQ and GGUF Q4_K_M are all "4-bit" and are not interchangeable.

For Llama 3.1 8B that is 15.0 GB, 7.5 GB and 4.2 GB.

## Why does the engine decide?

A precision is a property of the file, and each engine reads certain files.

| Engine | What it loads | What onpar counts |
|---|---|---|
| llama.cpp, Ollama | GGUF files, converted or left at 16 bits | the file you pick |
| MLX | `-4bit` to `-8bit` repos, or the original | the repo you pick |
| vLLM, SGLang, llm-d, vLLM-TPU | the checkpoint as published | 16 bits, unless the model is published smaller |

onpar once assumed vLLM shrank a model as it loaded. On a real L40S it planned
9.0 GB, and vLLM loaded 17.57 GiB
([recording](../_runs/aws-l40s-2026-12-25/07-vllm-memory.txt),
[ADR-0031](../../adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md)).
So `--quant q4` with vLLM is now an error that names two ways out: llama.cpp, or a
repo somebody has already quantised.

## Why must quality be proven?

The loss is not the same for every model and task, and onpar has measured none of
it. `onpar prove --versus` compares two builds item by item on your own requests, so
you see which answers changed. See [prove](../loop/50-prove.md).

Fewer bytes also means fewer bytes read per token, so the [estimate](25-speed.md)
rises. Time the real gain with `onpar measure`.

## What it does not do

onpar does not quantise a model; you choose a checkpoint that exists. `onpar fit`
stops at 8 bits on engines that read converted files, because 16 bits reads twice
the data for every token.

Next: [drafting tokens ahead](35-speculative-decoding.md).
