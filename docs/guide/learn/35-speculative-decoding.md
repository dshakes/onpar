# What is speculative decoding, and when does it hurt?

Can a model write more than one token for each read of its weights?

It can check more than one. Decode spends its time
[reading weights](25-speed.md), and checking several proposed tokens takes one
read. So something cheap proposes a few tokens, the **draft**. The large model,
the **target**, verifies them in one pass. It keeps the ones it agrees with and
drops the rest. With standard verification the output still follows the target
model. A wrong draft costs time, not quality.

## Who proposes the draft?

| Method | Where the draft comes from | Extra checkpoint |
|---|---|---|
| draft model | a smaller model with the same vocabulary | yes |
| `eagle3` | a small head trained for the target ([arXiv 2503.01840](https://arxiv.org/abs/2503.01840)) | yes |
| `mtp` | a multi-token-prediction head the model already ships with ([vLLM docs](https://github.com/vllm-project/vllm/blob/v0.35.0/docs/features/speculative_decoding/mtp.md)) | usually no |
| `ngram` | text copied from the prompt ([vLLM docs](https://github.com/vllm-project/vllm/blob/v0.35.0/docs/features/speculative_decoding/n_gram.md)) | no |
| `suffix` | patterns in earlier requests and this one ([arXiv 2411.04975](https://arxiv.org/abs/2411.04975)) | no |
| `dflash` | a block-diffusion drafter: it fills a whole block of tokens in one pass ([arXiv 2602.06036](https://arxiv.org/abs/2602.06036)) | yes |

## Why can it hurt under load?

Drafting spends spare compute. With one request, the chip has plenty. With a
full batch it has none, and the verify work competes with real tokens. In one
published test, suffix drafting at a fixed length was 1.49x the baseline with
one request and 0.84x with 32, on a 7B model
([vLLM, 2026-11-30](https://vllm.ai/blog/2026-11-30-suffix-decoding-mrv2)).
The crossover moves with the method, the model and the hardware.

## One worked example

onpar plans drafting up to 16 concurrent requests and turns it off above that,
and for batch work. It names a trained drafter only when one is registered for
the exact model and its weights times 1.25 fit in free memory. One drafter is
registered today, for `llama-3.1-8b`. Ask for an H100 at 8 and at 17 requests:

```bash
PYTHONPATH=src python3 - <<'PY'
from onpar.catalog import get
from onpar.hardware_catalog import PROFILES
from onpar.plan import Requirements, Workload, plan
hw = next(p for p in PROFILES if p.id == "h100").to_hardware()
for n in (8, 17):
    p = plan(hw, Requirements(Workload.INTERACTIVE, n), get("llama-3.1-8b"))
    argv, _ = p.command("meta-llama/Llama-3.1-8B-Instruct")
    print(f"--- {n} requests")
    print(" ".join(argv))
    print("why:", p.get("speculative").why)
PY
```

Run on 2026-12-25 on an Apple M4 Max with 128 GB:

```text
--- 8 requests
vllm serve meta-llama/Llama-3.1-8B-Instruct --max-model-len 32768 --max-num-seqs 32 --enable-chunked-prefill --max-num-batched-tokens 2048 --disable-prefix-caching --speculative-config {"method":"dflash","model":"z-lab/LLaMA3.1-8B-Instruct-DFlash-UltraChat","num_speculative_tokens":9} --kv-cache-dtype fp8_e4m3 --gpu-memory-utilization 0.77
why: a dflash drafter trained for this model is published (z-lab/LLaMA3.1-8B-Instruct-DFlash-UltraChat), and its 2.1 GB of weights fit in the 22.3 GB the sizing leaves free. Published speedups were measured on other hardware: benchmark it on against off before keeping it.
--- 17 requests
vllm serve meta-llama/Llama-3.1-8B-Instruct --max-model-len 32768 --max-num-seqs 34 --enable-chunked-prefill --max-num-batched-tokens 2048 --disable-prefix-caching --kv-cache-dtype fp8_e4m3 --gpu-memory-utilization 0.95
why: concurrency 17 is above 16: there is no spare compute for the draft pass, and published EAGLE numbers turn negative around batch 32.
```

Both commands also carry `--kv-cache-dtype`, explained under
[quantisation](30-quantisation.md). They were generated, not run. No GPU server was started.

## Which engine takes which flag?

| Engine | What onpar emits |
|---|---|
| vLLM, llm-d | `--speculative-config` with a JSON object |
| SGLang | `--speculative-algorithm`, plus `--speculative-draft-model-path` except for `ngram` |
| llama.cpp | `--spec-type`, plus `--model-draft` with a GGUF file |
| MLX | `--draft-model` with a model repository |
| Ollama | nothing |

A trained method with no checkpoint named is refused and listed as
`NOT EXPRESSED`. A draft model cannot be guessed from the target's name. On
MLX, loading a draft model turns batching off, so use it for one user at a time
(`src/onpar/engines.py`).

## What it does not do

Without a registered drafter or an MTP head, the planner can only write a
method name. The engine reports it as not expressed, and no drafting happens. The threshold of 16 is
a judgement call. No speedup here has been measured by onpar. Run your server
with drafting on and off and `onpar measure` both. That times one request at a
time, so test your real concurrency separately.

Next: [sharing work between requests](40-batching-and-caching.md).
