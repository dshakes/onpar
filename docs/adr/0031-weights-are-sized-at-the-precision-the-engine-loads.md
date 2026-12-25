# ADR-0031 — Weights are sized at the precision the engine loads

**Status:** accepted · 2026-12-25

## Context

On 2026-12-25 onpar ran on a datacenter GPU for the first time: an NVIDIA L40S
on EKS, with vLLM 0.35.0 and SGLang 1.0.1
([recordings](../guide/_runs/aws-l40s-2026-12-25/)).

`onpar run qwen3.5-9b --context 32k --concurrency 8` planned this:

```
weights   9.65B params x 8 bits / 8   =  9.0 GB
kv cache  32,768 B/tok x 32,768 tok x 8 =  8.4 GB
```

and printed `vllm serve Qwen/Qwen3.5-9B ...`. Both engines started with that
command unchanged. Both loaded **17.6 GiB** of weights, because
`Qwen/Qwen3.5-9B` is a 16-bit checkpoint and neither engine quantises on load.
With the memory fraction onpar set, vLLM had 5.4 GiB left for KV and reported
`Maximum concurrency for 32,768 tokens per request: 4.92x`. The plan promised 8.

The cause is one sentence in `launch.candidates`: "vLLM and SGLang take the base
repo — they quantise on load". They do not. `q8` and `q4` are GGUF and MLX
file formats. On vLLM, SGLang, llm-d and vLLM-TPU a lower precision is a
different checkpoint (AWQ, GPTQ, FP8) under a different repo name, and onpar
names none. The plan already said so under NOT EXPRESSED, and sized the weights
as if it had been expressed.

The KV arithmetic held. SGLang allocated 171,847 tokens in 2 x 2.62 GiB, which
is 32,742 bytes per token against onpar's 32,768, and 1.55 GiB of fixed state
for 32 sequences, which is onpar's 0.049 GB each
([ADR-0025](0025-kv-grows-only-in-full-attention-layers.md)).

## Decision

**1. A precision is a property of the engine's file format.** Each engine
declares the precisions it can load. llama.cpp and Ollama load GGUF: `q3` to
`q8`, and `fp16`. MLX loads its own `-4bit` to `-8bit` repos and the original.
vLLM, SGLang, llm-d and vLLM-TPU load the checkpoint as published: `fp16` or
`bf16`, and `fp8` only where the catalogue names such a repo.

**2. The solver sizes at a precision the chosen engine loads.** Where the
engine is vLLM, SGLang, llm-d or vLLM-TPU, weights are counted at 16 bits. A
catalogue entry that lists `fp8` but names no repo is still sized at 16 bits
there. An entry that lists nothing at 8 bits or wider is a repo published
quantised (gpt-oss ships MXFP4 only: 13.8 GB on the Hub for 20.9B parameters)
and is sized at the widest precision it lists.

**3. When the 16-bit checkpoint does not fit, say so and offer what does.** The
refusal names the size at 16 bits and the two ways out: a GGUF engine
(`--engine llama.cpp`) at the precision that fits, or a pre-quantised repo the
user names. onpar does not switch engines silently.

**4. `--quant q4` with vLLM is a usage error** until a quantised repo can be
named. It was accepted and sized, and served at 16 bits.

**5. The memory fraction follows the corrected total.** It is computed from
weights + KV + overhead, so it rises with the weights.

## Consequences

- Every NVIDIA, AMD and TPU row in `fit`, `where`, `host`, the Kubernetes plan
  and the box changes. Fewer models fit a given GPU, and the ones that do are
  the ones that would actually start.
- Throughput estimates on those rows fall: decode reads 16-bit weights.
- A 24 GB consumer card fits little at 16 bits. That is true of vLLM on such a
  card; the refusal points at llama.cpp, which is what most people run there.
- Apple silicon and llama.cpp rows do not change.
- Cost-per-token figures in `host` and `where` change with the rows.

## Verification

- A test pins the recorded case: `qwen3.5-9b` on an L40S profile with vLLM
  sizes weights within 3% of the 17.57 GiB vLLM reported loading.
- A test asserts no plan for vLLM, SGLang, llm-d or vLLM-TPU carries a GGUF or
  MLX precision.
- A test asserts the refusal for a model whose 16-bit weights exceed the device
  names both ways out.
- **Measured, gpt-oss-20b (2026-12-25, L4):** vLLM loaded 13.8 GiB where bits
  per weight planned 10.9. The catalogue's `checkpoint_gb` now carries that
  measured load (14.8e9 bytes; the Hub's file total is 13.76e9) and is the
  floor for engines that load the checkpoint as published.
- **Not verified:** any other pre-quantised repo on vLLM; gpt-oss-120b; AMD and
  TPU hardware.

## References

- [ADR-0013](0013-the-operator-must-size-what-it-applies.md), [ADR-0025](0025-kv-grows-only-in-full-attention-layers.md)
- `src/onpar/fit.py`, `src/onpar/launch.py`, `src/onpar/plan.py`, `src/onpar/engines.py`
