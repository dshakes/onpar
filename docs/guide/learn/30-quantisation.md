# What does quantisation buy, and what does it cost?

Can you fit the model by storing each weight in fewer bits?

Yes, and that is **quantisation**. The model keeps the same number of weights.
Each one is stored less precisely.

| Label | Bits onpar charges per weight | What it is |
|---|---|---|
| `fp16`, `bf16` | 16 | the 16-bit formats models are usually published in |
| `fp8` | 8 | 8-bit floating point |
| `q8` | 8 | an 8-bit checkpoint |
| `q4` | 4.5 | a 4-bit checkpoint, plus the scale factors it carries |

A **checkpoint** is the set of weight files you download. These labels are
sizing labels from `QUANT_BITS` in `src/onpar/catalog.py`. They do not name a
method. AWQ, GPTQ and GGUF Q4_K_M are all "4-bit" and are not interchangeable.

## Why does the engine decide?

A precision is a property of the file, and each engine reads certain files.

| Engine | What it loads | What onpar counts |
|---|---|---|
| llama.cpp, Ollama | GGUF files, converted to 3 to 8 bits or left at 16 | the file you pick |
| MLX | `-4bit` to `-8bit` repos, or the original | the repo you pick |
| vLLM, SGLang, llm-d, vLLM-TPU | the checkpoint as published | 16 bits, unless the model is published smaller |

vLLM does not shrink a model when it loads it. onpar once assumed it did, and on a
real GPU the weights came out twice the planned size
([ADR-0031](../../adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md)).
So `--quant q4` with vLLM is now an error that names two ways out: llama.cpp, or a
repo somebody has already quantised.

## One worked example

From a checkout of the repository:

```bash
PYTHONPATH=src python3 - <<'PY'
from onpar.catalog import get
m = get("llama-3.1-8b")
for q in m.quants:
    print(f"{q:5} {m.weight_bytes(q) / 2**30:5.1f} GB")
PY
```

Run on 2026-12-25 on an Apple M4 Max with 128 GB:

```text
fp16   15.0 GB
q8      7.5 GB
q4      4.2 GB
```

Fewer bytes also means fewer bytes read per token, so the
[roofline](25-speed.md) rises too. The measured speed gain depends on the
engine and the kernel, so measure yours with `onpar measure`.

## Why must quality be proven, not assumed?

The loss is not the same for every task. Published measurements:

- On long-context tasks, the average drop was 0.2% for FP8 and 1.8% for 4-bit
  AWQ. The 4-bit drop reached 23% at 128K tokens
  ([arXiv 2505.20276](https://arxiv.org/abs/2505.20276)).
- On a coding-agent benchmark, AWQ and GPTQ showed no significant loss in
  total. One 7B model still changed which tasks it solved, and needed more
  turns ([arXiv 2611.02368](https://arxiv.org/abs/2611.02368)).
- For GGUF files of an 8B model on a grade-school maths test, Q4 stayed close
  to 16-bit and Q3 fell away
  ([arXiv 2601.14277](https://arxiv.org/abs/2601.14277)).

None of those is your model on your traffic. onpar has reproduced none of them.

## What onpar does about it

- On engines that read converted files, `onpar fit` picks the highest precision
  that fits and stops at 8 bits, because 16 bits reads twice the data for every
  token. On vLLM, SGLang, llm-d and vLLM-TPU it counts what is published.
- `onpar advise` marks 4-bit and FP8 per [use case](45-use-cases.md), and marks
  3-bit and lower `avoid`.
- `onpar prove --versus` compares two builds item by item, so you see which
  answers changed and not only the pass rate. See [prove](../loop/50-prove.md).

## What it does not do

onpar does not quantise a model. You choose a checkpoint that already exists.
The KV cache can be stored in 8 bits too. That is a separate setting with its
own quality risk. The planner turns it on only when the cache is at least 45%
of the memory needed.

Next: [drafting tokens ahead](35-speculative-decoding.md).
