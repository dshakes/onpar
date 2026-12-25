# Which engine, and why are there several?

**[Try it: change the machine and the work, and see what onpar picks](https://dshakes.github.io/onpar/learn/#engines)**

An **inference engine** loads the weights and answers requests. Engines differ in the
hardware they run on, the files they read and the names of their settings.

| Engine | What onpar uses it for |
|---|---|
| vLLM | the default on NVIDIA and AMD Instinct; also the TPU path (`vllm-tpu`) |
| SGLang | NVIDIA, when at least 55% of prompt tokens are shared |
| llm-d | NVIDIA, batch work at 64 requests or more. It is a Kubernetes control plane that schedules vLLM pods |
| llama.cpp | Apple silicon, one to three requests or when output must match a schema. Also a machine with no GPU, Intel Arc and consumer Radeon cards. Reads GGUF files |
| MLX | Apple silicon, four or more requests |
| Ollama | configured by environment variables; the planner does not pick it on its own |

These are onpar's choices, written in `_pick_engine` in `src/onpar/plan.py`. They are
not a ranking, and upstream projects support more hardware than this.

![The planner turns requirements into settings, then into each engine's own config](../../assets/autotune.svg)

![TPU hosts and NVIDIA cards by the memory one host holds](../../assets/edu-tpu.svg)

On a TPU, onpar plans by the host and not the chip.

## Why a translation layer?

The same wish has different names, sometimes with the opposite polarity. vLLM has
`--enable-prefix-caching`. SGLang has it on already, and its flag turns it off:
`--disable-radix-cache`. Swap them blindly and you get a server that starts cleanly
and works everything out again.

When an engine has no verified flag for something you asked for, `onpar run
--dry-run` lists it under `NOT EXPRESSED` instead of guessing.

## The two rules that keep it portable

**onpar never builds an engine.** The same goes for load balancers and chat
interfaces.

**No engine type leaks.** Nothing engine-specific crosses the `Runtime` trait
([ADR-0002](../../adr/0002-runtime-abstraction.md)). The config onpar writes is the
engine's own command, and runs with onpar uninstalled.

## What is not verified

On 2026-12-25 vLLM 0.35.0 and SGLang 1.0.1 served a model on an NVIDIA L40S from the
command onpar printed ([recordings](../_runs/aws-l40s-2026-12-25/)). No generated
llm-d or vLLM-TPU command has been run, and nothing has run on AMD or Intel hardware.
Engines change their flags often, so check the `SOURCES` dates in
`src/onpar/engines.py`.

Next: [sharing one GPU](55-gpu-sharing.md).
