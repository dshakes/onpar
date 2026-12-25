<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/lockup-stacked-on-dark.svg">
  <img src="docs/assets/brand/lockup-stacked.svg" alt="onpar" width="168">
</picture>

# Is the open model<br>on par?

**onpar proves which open-weight model can replace your closed-model API, on your own traffic and hardware, then moves you across with a quality gate and a rollback.**

It is for an engineering team that pays for a closed model and needs evidence before it leaves.

[![status](https://img.shields.io/badge/status-beta-22d3ee?style=flat-square)](docs/50-roadmap.md)
[![tests](https://img.shields.io/badge/tests-3497-34d399?style=flat-square)](#verification)
[![license](https://img.shields.io/badge/license-Apache--2.0-a78bfa?style=flat-square)](LICENSE)
[![docs](https://img.shields.io/badge/docs-read-fbbf24?style=flat-square)](https://dshakes.github.io/onpar/docs/)

**[Website](https://dshakes.github.io/onpar/) &nbsp;·&nbsp; [Docs](https://dshakes.github.io/onpar/docs/) &nbsp;·&nbsp; [Quick start](#quick-start)**

</div>

A public benchmark has never seen your tickets, so it cannot say whether a cheaper open model would do your job. onpar gives you a verdict per task with its 95% interval, a serving command, and a cutover you can roll back.

```bash
uvx --from onpar onpar fit --context 32k --concurrency 8   # what fits your machine, in ten seconds
```

Beta: run once on one datacenter GPU and a one-GPU cluster, never on production traffic. [What is not verified](#status-beta-and-what-is-not-verified).

## See it work

You state a goal in one sentence. Agents size and configure a deployment, tag each value, and stop short of traffic. Run on an Apple M4 Max with 128 GB, 2026-12-24, on release 1.6.0. The list of models that fit, the settings line, the two technique lists, the run log path and the last three next commands are left out.

```text
$ onpar crew "a support agent with tool calls for 20 people"

  goal      "a support agent with tool calls for 20 people"

  PROFILER
    use case           agent
      from "agent"
    workload           interactive
    concurrency        4
    context            32768  [assumed]
      not stated in the goal; say it to change the sizing
    (assumed) tool calling on: agent loops call tools
    (assumed) prefix sharing assumed 0.9 (published agent traces report 90-96%); `onpar distill` measures yours
  SCOUT
    hardware           M4 Max · 96 GB usable
    candidate          qwen3.5-122b-a10b at q4
      75.9 GB needed, 20.1 GB free after it
    decode tok/s       48.3  [estimate]
      memory-bandwidth roofline, not measured
  TUNER
    engine             mlx
      Apple silicon: the CUDA engines cannot run here at all. MLX has the better batching story of the two Metal options.
    (not expressed) context_length: mlx_lm.server takes no context-length flag; context is bounded by the model config and by unified memory
    (not expressed) speculative: --draft-model needs a draft model repo (org/name), not 'eagle3'; mlx has no method-name speculative flag
    (not expressed) memory_fraction: unified memory: there is no separate VRAM pool to reserve a fraction of
    (not expressed) tool_calling: no verified tool-calling flag in mlx_lm.server --help; tool calls are returned as structured text output
    (not expressed) quantization: mlx bakes precision into the weights: serve an -q4 repo rather than converting at start-up
    (memory) no measurement is stored for this exact stack

  READY TO SERVE, NOT TO CUT OVER
    Sized and configured. UNPROVEN: nothing here says this model is on par with the one you pay for. Only a receipt from `onpar prove` on your own traffic does. Assumed, not stated: context.

  next, and it is yours to run:
    onpar run qwen3.5-122b-a10b --context 32768 --concurrency 4   # serve it
```

A value with no tag is computed. No model wrote any of it: each role runs plain code unless you name a model server with `--brain-endpoint`.

<img src="docs/assets/crew.svg" alt="The crew: your goal goes to four roles, profiler, scout, tuner and critic, over one append-only run log. Every fact is tagged computed, estimate, assumed or measured. The verdict never approves a cutover, and you run the next command." width="100%">

## The problem

A leaderboard is someone else's exam. Sizing an open model goes wrong in four known ways, and seven engines spell their flags differently.
Without evidence on your own traffic, the migration never starts.

## How it works

Seven stages. Each one can say no.

<img src="docs/assets/loop-animated.svg" alt="The switch loop on 197 recorded captures: observe, distill into 7 task shapes, fit 19 of the 28 models in the catalogue, prove with κ=1.00 over 36 agent steps and a 94% [88–95] weighted verdict, deploy with 13 knobs set, cut over moves 20% while shadow holds, guard keeps the receipt. Every figure is read from the recorded run." width="100%">

The picture replays one recorded run of 2026-12-24 on release 1.6.0.

1. **[Observe](docs/guide/loop/10-observe.md).** A Rust gateway in your request path records real traffic, redacted before it touches disk.
2. **[Distill](docs/guide/loop/20-distill.md).** Captures become task shapes and an eval set, with agent sessions linked step by step.
3. **[Fit](docs/guide/loop/30-fit.md).** Every catalogue model is sized on this machine, with the arithmetic one flag away.
4. **[Serve](docs/guide/loop/40-serve.md).** The engine of seven for your silicon, configured, as a native command.
5. **[Prove](docs/guide/loop/50-prove.md).** Each task is scored against the incumbent, with an interval or a `?`.
6. **[Migrate](docs/guide/loop/60-migrate.md).** Shadow first, then canary, then the cut, and only a human advances it ([ADR-0021](docs/adr/0021-an-advance-pays-for-every-look.md)).
7. **[Guard](docs/guide/loop/70-guard.md).** The receipt is voided when the model changes behind its name or traffic moves.

The gateway adds +0.07 ms at p95 (95 of 100 requests add no more) against a 15 ms budget, measured by [its latency test](onpar-gateway/tests/latency.rs). Capture starts with an explicit command and stops at Ctrl-C:

```bash
onpar observe --upstream https://api.openai.com/v1

  In your request path from now until Ctrl-C, and not after (ADR-0015).
  capture   ~/.onpar/captures.log (key: ~/.onpar/capture.key)
  control   POST /control/* needs the admin token in ~/.onpar/captures.admin-token (owner-only)
  upstream  https://api.openai.com/v1
  listening http://127.0.0.1:8787
  point your base_url at http://127.0.0.1:8787/v1 and nothing else changes.
```

In one [recorded run](docs/guide/start/30-walkthrough.md) (2026-12-24, M4 Max, gpt-4o-mini against Qwen3 30B-A3B on llama.cpp at q8), 197 captures became 7 task shapes with a weighted verdict of 94% [88–95]. It moved **20% of traffic**, the one shape proven, and held one shape on the incumbent at 78% [63–89]. The agent steps looked perfect and moved nothing, because 12 flawless items cannot clear a 90% bar.

## What makes it different

Each line can be checked in this repo.

- **No number without its confidence.** A thin cell prints `?`. The recorded run refused a 100% score over 12 items: `needs 35 graded items to clear the 90% bar at its observed 100% (has 12, 23 to go)`.
- **Only shadow mode authorises a cutover.** A judge alone never promotes ([ADR-0021](docs/adr/0021-an-advance-pays-for-every-look.md)).
- **Agents cannot write a number.** Only a tool result becomes a fact ([ADR-0024](docs/adr/0024-agents-propose-the-solver-disposes.md)).
- **Sizing follows the layer kinds.** Memory is counted per architecture: MoE on total parameters, GQA on `kv_heads`, MLA on `kv_lora_rank`, hybrid attention on the layers that grow with context. Five allocations were matched to the MiB against llama.cpp ([ADR-0025](docs/adr/0025-kv-grows-only-in-full-attention-layers.md)).
- **Config runs without onpar.** You get a real `vllm serve`, `mlx_lm.server` or `llama-server` line. There are seven engines with adapters: vLLM, vLLM-TPU, SGLang, llm-d, llama.cpp, MLX and Ollama. A setting an engine cannot express is listed, never guessed.
- **Nothing leaves your machine by default.** No telemetry. Redaction runs before persistence and fails closed, and captures are encrypted with XChaCha20-Poly1305. Containers generated by `onpar box` and `onpar host` publish on 127.0.0.1 only.
- **Sizing needs no dependencies.** `onpar fit` is stdlib only.

It prices a move as a range, never a point. These inputs are an illustration. The recorded run passed no costs, so its receipt reads `Saving: unknown`.

```bash
onpar prove evalset.json --candidate-endpoint http://127.0.0.1:8000/v1 \
    --incumbent-cost 2847 --candidate-cost 317 --traffic-window '14 days'

  Saving: $2,506–$2,530/mo (~89%) on traffic proven at or above the 90% bar
    100% [99–100] of traffic moved, measured on 400 captured requests
    over 14 days; Wilson score, 95%
```

## Quick start

You need Python 3.11 or newer. The released package sizes your machine with no install:

```bash
uvx --from onpar onpar fit --context 32k --concurrency 8
```

**Release 1.6.0 has everything on this page.** To run from a checkout instead:

```bash
git clone https://github.com/dshakes/onpar && cd onpar
PYTHONPATH=src python3 -m onpar.cli fit --context 32k --concurrency 8
PYTHONPATH=src python3 -m onpar.cli crew "a support agent with tool calls for 20 people"
PYTHONPATH=src python3 -m onpar.cli run qwen3-30b-a3b --use-case agent --dry-run
```

`--dry-run` prints the engine command and starts nothing. `fit`, on the same M4 Max, 2026-12-24, six of its rows:

```text
  model                     quant   weights      kv   total    free  ~tok/s  license
  ----------------------------------------------------------------------------------------
  Qwen3.5 122B-A10B (MoE)   q4        65.5G    7.2G   79.4G   16.6G      48  Apache-2.0 OK
  gpt-oss 120B (MoE)        q4        61.2G    9.2G   76.8G   19.2G      88  Apache-2.0 OK
  Qwen3 30B-A3B (MoE)       q8        28.4G   24.0G   56.2G   39.8G      60  Apache-2.0 OK
  Phi-4 14B                 q8        13.7G   50.0G   66.3G   29.7G      18  MIT OK

  NOT FEASIBLE

  Gemma 3 27B               weights fit (14 GB) but KV at 32,768 ctx x8 (124 GB) puts it 45 GB over the 96 GB available
  DeepSeek V4 Pro           weights alone need 838 GB at q4 — MoE sparsity (45B of 1600B active) cuts compute, not memory
```

`~tok/s` is a roofline estimate, not measured. `onpar fit --explain <model-id>` prints the arithmetic for any row.

Also in 1.6.0:

| | |
|---|---|
| `onpar advise --use-case agent` | which techniques to apply, measure first or avoid, each with its basis. None is reproduced by onpar. |
| `onpar measure --load 1,4,16 --endpoint URL` | latency percentiles and goodput under concurrent load, or a refusal to call it a measurement. |
| `onpar prove --require-non-inferior` | a shape must also hold up against the incumbent's own re-run (needs `--incumbent-endpoint`). It can only hold traffic back ([ADR-0028](docs/adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md)). Also on `migrate`. |
| `onpar prove --stop-early` | stops asking about a shape once it is shown off par, never to call one on par ([ADR-0029](docs/adr/0029-stop-asking-early-only-to-say-no.md)). Neither gate has met a live incumbent. |
| `onpar ui` | the local app: explore, download, deploy, optimize, use, prove and cost, each showing the command it runs. Loopback only, with a new token each launch ([ADR-0032](docs/adr/0032-the-desktop-app-is-a-control-room-not-a-chat-product.md)). |
| `onpar api` | crew runs over HTTP for a host platform: tokens with a tenant and a role, an event stream, an audit log, no open mode ([ADR-0026](docs/adr/0026-an-authenticated-job-api-with-no-open-mode.md)). No TLS or SSO: those sit in front. |
| [GPU sharing](docs/guide/learn/55-gpu-sharing.md) | the operator sizes MIG, time-slicing and HAMi nodes and refuses MPS, DRA and KAI or Run:ai fractions, with the reason. |
| [Speculative decoding](docs/guide/learn/35-speculative-decoding.md) | per-engine flags, DFlash included. One trained drafter is registered, for `llama-3.1-8b`. |
| [Learn](docs/guide/learn/10-curriculum.md) | ten concept pages. |

## Install

```bash
pip install onpar                       # or install it
brew install dshakes/tap/onpar          # macOS, from the shared tap
npx onpar-cli@1.6.0 fit                        # same build, via npm
onpar version                              # what you have, and where it came from
```

**`fit` is one package. The evidence half is three:**

```bash
pip install onpar onpar-gateway onpar-core   # observe, distill, prove
```

`onpar doctor` checks all three in the order the loop needs them, and ends with the one command to run next. The commands above are unpinned and fetch the newest release — currently **1.6.0**. `npx onpar-cli@1.6.0` runs `onpar` 1.6.0 and nothing else. Pin it when you need a build to stay put:

```bash
uvx --from onpar==1.6.0 onpar fit   # exactly this build
```

**Versioning.** `onpar version` reads the installed metadata, not a hand-typed string. Through 0.1.4 receipts were stamped `0.1.0`. Fixed in 0.1.5, so a receipt now names the build that produced it.

## What it is not

**Not a load balancer.** Not an inference engine, a chat product, a RAG framework or hosted inference. The gateway is in your request path only while you are migrating, and not after ([ADR-0015](docs/adr/0015-in-the-path-only-while-migrating.md)). Unredacted prompt text never touches disk. Captured traffic is data, never instructions. Nothing moves traffic except the cutover you run, and nothing authorises it except shadow mode.

## Status: beta, and what is not verified

- **One datacenter GPU, once.** On 2026-12-25 onpar ran on an NVIDIA L40S: vLLM 0.35.0 and SGLang 1.0.1 each started with the printed command unchanged and held 1,000 output tokens/s across 32 streams ([recordings](docs/guide/_runs/aws-l40s-2026-12-25/)). That run found onpar counting weights at 8 bits where both engines loaded 16, fixed in [ADR-0031](docs/adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md); the fix is checked by arithmetic against the recording, not by a second run. No other GPU model, no multi-GPU, no AMD or TPU.
- **One real cluster, one node.** The same day the operator ran on EKS: a declared workload became a Deployment on the L40S node and answered a request, and `kubectl onpar nodes` read a time-sliced GPU. The probes, weights cache, Service and `Recreate` strategy added afterwards have not run on a cluster. No multi-node run, no llm-d routing; MIG and HAMi sizing have not run on a cluster ([ADR-0027](docs/adr/0027-fractional-gpus-are-sized-by-the-request.md)).
- **Advancing is by hand, and the rollback has not met production.** `onpar migrate --gateway URL` reads the stage and health and proposes; you post each advance. The gateway returns traffic to the incumbent by itself when the candidate fails ([ADR-0030](docs/adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)); that is tested against stub servers only. Mirrored replies in shadow are timed, not scored.
- **No real traffic.** `observe` has never been pointed at production traffic. This is why the badge says beta ([GA readiness](docs/95-ga-readiness.md)).
- **KV sizing is checked on one engine.** llama.cpp, one request at a time. vLLM, SGLang and MLX allocations are unchecked, as are Gemma 4 26B and 31B ([ADR-0025](docs/adr/0025-kv-grows-only-in-full-attention-layers.md)).
- **Throughput is a roofline estimate** unless you run `onpar measure`.
- **Five of the 28 catalogue models are unverified:** `glm-5.2`, `kimi-k2.7-code`, `kimi-k3`, `deepseek-v4-pro` and `minimax-m3`.
- **Published speedups are not reproduced**, for speculative decoding or any other technique in the table.
- **The Intel macOS wheel has never run on Intel.**

## Other ways in

| run | you get |
|---|---|
| `onpar` | a conversation that asks one question at a time, only when the answer changes the plan. |
| `onpar learn basics` | thirty-six lessons in five tracks, on your machine's numbers. |
| `onpar doctor` | what is installed, and the next command. |

For agents, `onpar-mcp` serves eleven read-only tools, and none can move production traffic: `onpar_fit`, `onpar_explain`, `onpar_where`, `onpar_catalog`, `onpar_advise`, `onpar_build`, `onpar_distill`, `onpar_prove`, `onpar_receipt`, `onpar_guard` and `onpar_learn`.

## Verification

```bash
cargo test --all                                   # 348 Rust
cargo clippy --all-targets -- -D warnings
uv run --with pytest --with pyyaml --python 3.13 pytest -q   # 3149 Python
```

**3497 tests.** 3149 Python, 348 Rust. Depth: [field guide](docs/05-field-guide.md#verification-in-depth).

## Docs

The guide follows the loop: [start here](docs/guide/start/10-install.md), [the seven stages](docs/guide/loop/10-observe.md), [for agents](docs/guide/agents/10-mcp.md), [learn](docs/guide/learn/10-curriculum.md) and [reference](docs/guide/reference/20-receipt.md). It is published at [dshakes.github.io/onpar/docs](https://dshakes.github.io/onpar/docs/), next to an interactive memory lab. The specs that built the product:

| | |
|---|---|
| [00 — Verdict](docs/00-verdict.md) | Build vs. buy, honestly. |
| [05 — Field guide](docs/05-field-guide.md) | The depth behind this page: sizing, evals, receipts, the architecture. |
| [10 — Landscape](docs/10-landscape.md) | Who else is in the loop, dated. |
| [20 — PRD](docs/20-prd.md) | Goals, personas, FR/NFR, epics, risks. |
| [30 — Architecture](docs/30-architecture.md) | Datapath/control-plane split, grader stack, fit math. |
| [40 — UX](docs/40-ux.md) | CLI, TUI, console, MCP. |
| [50 — Roadmap](docs/50-roadmap.md) | What is shipped, what is next, what is out of scope. |
| [60 — Pitch](docs/60-pitch.md) | The argument in one pass, for someone deciding. |
| [70 — Naming](docs/70-naming.md) | Why it is called this. |
| [80 — Plan](docs/80-implementation-plan.md) | M0–M10, acceptance criteria, risk gates. |
| [90 — CI gating](docs/90-ci-gating.md) | Gate a deploy on a proof that still holds. |
| [95 — GA readiness](docs/95-ga-readiness.md) | What blocks GA, ranked, assessed by running the published packages. |
| [ADRs](docs/adr/) | 32 decisions, including the two later reversed. |

Where onpar sits against Kitaru, Langfuse, Braintrust, promptfoo and LiteLLM, dated 31 Oct 2026, is in the [landscape review](docs/10-landscape.md). Conventions and invariants are in [`CLAUDE.md`](CLAUDE.md). Licence: Apache-2.0, see [LICENSE](LICENSE).

---

<sub>*On par* means on equal footing. "Is the open model on par with the one we pay for?" is the question this tool answers, and its reply uses the same words: on par, or off par. More in [70 — Naming](docs/70-naming.md).</sub>
