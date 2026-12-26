# onpar

**Run open-weight AI models on your own hardware, and test them against the API you pay for.**

onpar reads your machine, shows which models fit, starts one, and measures it.
Then it replays your own prompts and tells you, task by task, whether the open
model matches the paid one.

```bash
uvx --from onpar onpar fit --context 32k --concurrency 8
```

Two of the 19 rows that fit, on an M4 Max, 2026-12-25, release 1.7.0:

```
  M4 Max · 16 cores · 128 GB · 546 GB/s
  usable for inference: 96 GB

  FEASIBLE at 32,768 context, concurrency 8

  model                     quant   weights      kv   total    free  ~tok/s  license
  ----------------------------------------------------------------------------------
  Qwen3 30B-A3B (MoE)       q8        28.4G   24.0G   56.2G   39.8G      60  Apache-2.0 OK
  Phi-4 14B                 q8        13.7G   50.0G   66.3G   29.7G      18  MIT OK
```

`--explain` prints the arithmetic behind every number. Throughput is a
memory-bandwidth estimate, not a measurement, and the output says so.

## State a goal in one sentence

```bash
onpar crew "a support agent with tool calls for 20 people"
```

Four roles size and configure a deployment and tag every value as measured,
derived or assumed. A deterministic solver makes each decision; the agents
propose. Nothing moves traffic. `onpar` with no arguments asks one question at a
time and does the same.

## Then prove it on your own traffic

```bash
onpar observe --upstream https://api.openai.com/v1   # record, redacted before storage
onpar distill                                        # cluster it into an eval set
onpar prove evalset.json --candidate-endpoint http://127.0.0.1:8000/v1
onpar migrate --candidate <model> --candidate-endpoint <url>   # shadow first
onpar guard receipt.json                             # does the receipt still hold?
```

The verdict is per task shape, never one average. A shape is proven only when
its whole 95% interval clears the bar. In one recorded run (197 captures, 7
shapes) the weighted verdict was 95% [89–96]. One shape was proven, which clears
20% of traffic to move. The other six stay on the paid model.

Two optional gates can only hold traffic back. `--require-non-inferior` also
compares the candidate with the incumbent's own re-run. `--stop-early` stops
asking about a shape once it is shown to be failing.

## What is new in 1.7.0

- **An app:** `onpar ui` turns a sentence into steps and runs each one when you
  press it. On a Mac, `onpar desktop` gives it its own window. It answers only on
  your machine. Run on Apple silicon only so far.
- **Weights sized at the precision the engine loads.** vLLM, SGLang, llm-d and
  vLLM-TPU load what is published, usually 16 bits. 1.6.0 counted 8 or 4, so size
  NVIDIA, AMD and TPU machines again.
- **Automatic rollback:** the gateway returns traffic to the paid model by itself
  when the open one errors or slows. Tested against stub servers only.
- **48 hardware profiles,** 28 of them new, with GeForce, Radeon, Arc and Jetson.
- **Kubernetes:** the operator adds health probes, a weights cache and a Service,
  and skips nodes that cannot take a pod.

Also here: a load benchmark (`onpar measure --load 1,4,16`), a job API with tokens
and an audit log (`onpar api`), and `onpar-mcp`, which gives a coding agent twenty
tools that read or plan. No tool can move traffic. `onpar mcp install --client NAME`
adds it to twelve coding agents.

## Install

```bash
uv tool install onpar
pipx install onpar
pip install onpar onpar-core onpar-gateway   # adds capture and proof
```

The package and the command are both `onpar`. On npm the package is `onpar-cli`.

CI installs it and sizes a model on Linux, macOS and Windows. On Windows onpar
cannot start a model yet, and `onpar-core` and `onpar-gateway` are not built.

## Sizing, and the four ways it goes wrong

- **MoE** needs total parameters in memory. Sparsity cuts compute, not memory.
- **GQA** must use `kv_heads`, not attention heads. Otherwise up to 8× out.
- **MLA** stores a compressed latent. The GQA formula is about 64× out.
- **Hybrid attention** grows the cache only in some layers. Charging every
  layer is up to 4× out, and more.

The 28 models in the catalogue are sized with these rules. Five have unconfirmed
specifications and are marked `?`.

## Status: beta

Checked: on 2026-12-25 vLLM and SGLang served a model on an NVIDIA L40S from the
command onpar printed, and the operator ran on a real cluster with an L40S, an L4
and four L4s.

Not verified: no production traffic through `observe`, and no real cutover. No AMD,
Intel or TPU hardware. Conversation memory is checked on llama.cpp, and on SGLang
for one model. Throughput is an estimate unless you run `onpar measure`. No
published speedup is reproduced. A cell shows `?` when there is no evidence for
a score. [The full list](https://github.com/dshakes/onpar#status-beta-and-what-is-not-verified).

- **Source, docs and the full README:** https://github.com/dshakes/onpar
- **Site:** https://dshakes.github.io/onpar/
- **Licence:** Apache-2.0
