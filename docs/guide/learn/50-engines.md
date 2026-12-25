# Which engine, and why are there several?

Why can you not learn one server and use it everywhere?

An **inference engine** is the program that loads the weights and answers
requests. They differ in the hardware they run on, the file formats they read
and the names of their settings.

| Engine | What onpar uses it for |
|---|---|
| vLLM | the default on NVIDIA and AMD Instinct; also the TPU path (`vllm-tpu`) |
| SGLang | NVIDIA, when at least 55% of prompt tokens are shared |
| llm-d | NVIDIA, batch work at 64 requests or more. It is a Kubernetes control plane that schedules vLLM pods |
| llama.cpp | Apple silicon, one to three requests or when output must match a schema. Also a machine with no GPU, Intel Arc and consumer Radeon cards. Reads GGUF files |
| MLX | Apple silicon, four or more requests |
| Ollama | configured by environment variables; the planner does not pick it on its own |

These are onpar's choices, written in `_pick_engine` in `src/onpar/plan.py`.
They are not a ranking. Upstream projects support more hardware than this table
shows.

![The planner turns requirements into settings, then into each engine's own config](../../assets/autotune.svg)

Look at the right-hand column. One intent becomes a different spelling per
engine.

## Why a translation layer?

The same wish has different names, and sometimes the opposite polarity. vLLM
and SGLang both reuse prefixes. In vLLM you control it with
`--enable-prefix-caching` or `--disable-prefix-caching`. SGLang has it on, and
the flag turns it off: `--disable-radix-cache`. Swap the names blindly and you
get a server that starts cleanly and runs slower.

## One worked example

The same model and load, on two machines. First, this Mac:

Run on 2026-12-25 on an Apple M4 Max with 128 GB:

```text
$ onpar run qwen3-30b-a3b --concurrency 8 --dry-run

  MODEL     Qwen3 30B-A3B (MoE) @ q8   (56.2 GB of 96.0 GB usable)
  WEIGHTS   mlx-community/Qwen3-30B-A3B-8bit   (confirmed; 1 candidate(s) checked)
  ENGINE    mlx   Apple silicon: the CUDA engines cannot run here at all. MLX has the better batching story of the two Metal options.
  ENDPOINT  http://127.0.0.1:8000/v1
  SPEED     ~60 tok/s single-stream   (roofline estimate, not measured)

  RUN
    mlx_lm.server --model mlx-community/Qwen3-30B-A3B-8bit --decode-concurrency 32 --prompt-concurrency 32 --prefill-step-size 2048 --chat-template-args '{"enable_thinking":false}' --host 127.0.0.1 --port 8000

  NOT EXPRESSED
    · context_length: mlx_lm.server takes no context-length flag; context is bounded by the model config and by unified memory
    · speculative: --draft-model needs a draft model repo (org/name), not 'eagle3'; mlx has no method-name speculative flag
    · memory_fraction: unified memory: there is no separate VRAM pool to reserve a fraction of
    · quantization: mlx bakes precision into the weights: serve an -q8 repo rather than converting at start-up

  NOTES
    · weights repo came from the local cache; nothing was fetched to plan this
    · the engine downloads the weights itself on first start; this does not

  --dry-run: nothing was started.
```

`NOT EXPRESSED` is the important part. It lists what you asked for that this
engine has no verified flag for. onpar prints the gap instead of guessing a
flag.

## The two rules that keep it portable

**onpar never builds an engine.** Engines have strong projects behind them, and
a new one would close no gap. The same goes for load balancers and chat
interfaces.

**No engine type leaks.** On the Rust side, nothing engine-specific crosses the
`Runtime` trait
([ADR-0002](../../adr/0002-runtime-abstraction.md)). The config onpar writes is
the engine's own command. It runs with onpar uninstalled.

## What is not verified

Flag names come from engine documentation, source and, for some engines, the
installed binary. On 2026-12-25 vLLM 0.35.0 and SGLang 1.0.1 served a model on an
NVIDIA L40S from the command onpar printed
([recordings](../_runs/aws-l40s-2026-12-25/)). No generated llm-d or vLLM-TPU command
has been run, and nothing has run on AMD or Intel hardware. SGLang and llm-d are
treated as NVIDIA-only here. Engines change their flags often, so check the `SOURCES`
dates in `src/onpar/engines.py`.

Next: [sharing one GPU](55-gpu-sharing.md).
