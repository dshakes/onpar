<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/lockup-horizontal-on-dark.svg">
  <img src="docs/assets/brand/lockup-horizontal.svg" alt="onpar" width="150">
</picture>

# Run open-weight AI models on your own hardware, and test them against the API you pay for

onpar reads your machine, shows which models fit, starts one, and measures it. Then it replays your own prompts and tells you, task by task, whether the open model matches the paid one.

It is for developers and teams who pay for a closed-model API, and for anyone choosing a model for a laptop, a workstation, a cloud GPU or a cluster.

```bash
uvx --from onpar onpar fit --context 32k --concurrency 8
```

That needs [uv](https://docs.astral.sh/uv/) and nothing else. It prints a table and exits. It starts no server and downloads no model.

**Checked on a real GPU:** on an NVIDIA L40S, vLLM started from the command onpar printed, unchanged, and held 1,006 output tokens per second across 32 streams ([recording](docs/guide/_runs/aws-l40s-2026-12-25/)).

[![status](https://img.shields.io/badge/status-beta-22d3ee?style=flat-square)](#status-beta-and-what-is-not-verified)
[![tests](https://img.shields.io/badge/tests-3584-34d399?style=flat-square)](#development)
[![license](https://img.shields.io/badge/license-Apache--2.0-a78bfa?style=flat-square)](LICENSE)
&nbsp; [Website](https://dshakes.github.io/onpar/) · [Docs](https://dshakes.github.io/onpar/docs/) · [Install](#install)

## What you see

That command on an Apple M4 Max, trimmed to four of the 19 models that fit and one of the nine that do not:

```text
  M4 Max · 16 cores · 128 GB · 546 GB/s
  usable for inference: 96 GB

  model                     quant   weights      kv   total    free  ~tok/s  license
  ----------------------------------------------------------------------------------------
  Qwen3.5 122B-A10B (MoE)   q4        65.5G    7.2G   79.4G   16.6G      48  Apache-2.0 OK
  gpt-oss 120B (MoE)        q4        61.2G    9.2G   76.8G   19.2G      88  Apache-2.0 OK
  Qwen3 30B-A3B (MoE)       q8        28.4G   24.0G   56.2G   39.8G      60  Apache-2.0 OK
  Phi-4 14B                 q8        13.7G   50.0G   66.3G   29.7G      18  MIT OK

  NOT FEASIBLE

  DeepSeek V4 Pro           weights alone need 838 GB at q4 — MoE sparsity (45B of 1600B active) cuts compute, not memory
```

`kv` is the memory that holds the conversations in progress. `~tok/s` is an estimate from memory bandwidth, not a measurement. Add `--explain <model-id>` to see the arithmetic behind any row.

## The problem

Open-weight models may already do your job for less. Three things make that hard to act on:

- **Fit.** The parameter count does not tell you how much memory a model needs with your context length and your number of users.
- **Setup.** Each serving engine names the same setting differently. Some are off until you turn them on, and the next engine has them on already.
- **Quality.** A public benchmark has never seen your prompts. You find out after you switch.

## How it works

| Step | Run | What happens |
|---|---|---|
| **Explore** | `onpar fit` | Detects your hardware and sizes 28 models on it. `onpar where <model>` answers the reverse: which hardware runs this model. |
| **Download** | `onpar run <model>` | Finds the right weights on Hugging Face. The engine downloads them on first start. `onpar cache` lists what is on disk and what you can delete. |
| **Deploy** | the same command | Picks the engine, writes its native command, starts it and waits until it is healthy. `--dry-run` prints the command and starts nothing. |
| **Optimize** | `onpar measure` | Times the running server, alone or with `--load 1,4,16` streams. `onpar advise --use-case agent` lists which techniques to try, each with its basis. |
| **Use** | your existing client | Set its base URL to `http://127.0.0.1:8000/v1`. The server speaks the OpenAI API. |
| **Prove** | `onpar prove` | Scores the model against your current one on your own prompts, with a confidence interval per task. |

Or state the goal, and onpar plans the steps and prints the commands for you to run:

```bash
onpar crew "a support agent with tool calls for 20 people"
```

No AI model is involved in that plan by default. Each value is marked as computed, estimated, assumed or measured, and nothing starts until you run it.

**The same thing in a window.** `onpar ui` opens an app in your browser, and on a Mac `onpar desktop` gives it its own window. You say what you want in a sentence; it shows the steps and the exact command behind each, and runs a step only when you press it. It answers only on your own machine and needs a key made at each start ([ADR-0032](docs/adr/0032-the-desktop-app-is-a-control-room-not-a-chat-product.md)). Not checked on Windows or Linux.

![The onpar app: a goal box, the next step with its command, and a plan that waits to be run](docs/assets/app/home-dark.png)

## Prove it on your own prompts

Put the capture gateway between your app and your provider. It removes personal data it recognises before writing anything to disk, encrypts the file, and stops at Ctrl-C.

```text
$ onpar observe --upstream https://api.openai.com/v1

  In your request path from now until Ctrl-C, and not after (ADR-0015).
  capture   ~/.onpar/captures.log (key: ~/.onpar/capture.key)
  control   POST /control/* needs the admin token in ~/.onpar/captures.admin-token (owner-only)
  upstream  https://api.openai.com/v1
  listening http://127.0.0.1:8787
  point your base_url at http://127.0.0.1:8787/v1 and nothing else changes.
```

`onpar distill` groups the captured requests by task. `onpar prove` replays them on the open model and writes a receipt. This one compares gpt-4o-mini with Qwen3 30B-A3B on an M4 Max, trimmed to three of seven tasks:

```text
$ onpar receipt receipt.json

NOT PROVEN either way — not enough evidence:
  · tools offered, unused · free text · <=1k context 100% [76%–100%] over 12 items — needs 35 to clear the bar at this rate
  · free text · <=1k context #2  81% [66%–91%] over 37 items (3 duplicate prompt(s) merged)

Proven at or above the 90% bar:
  · structured JSON · <=1k context 100% [91%–100%] over 40 items

Movable: 20% of captured traffic
```

A task passes only when its whole 95% interval clears the bar. That is why 12 perfect answers are not enough. The second task has 81% and no target, because at that rate more items will not help. The 197 requests came from a script that imitates a support product, and the report notes that the one pass would not survive a correction for testing seven tasks. [Read the whole run](docs/guide/start/30-walkthrough.md), or [see it in one picture](docs/assets/loop-animated.svg); its 20% is what the proof cleared, and no live traffic moved.

**Then move gradually.** The open model first gets a copy of each request while users still get the old answers. After that it takes 5%, 25%, 50%, then all. A person approves every increase. Going back needs nobody: when the open model fails more often than the paid one, or answers much more slowly, the gateway returns its traffic to the paid model by itself ([how](docs/guide/loop/60-migrate.md), [the rule](docs/adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)). A drop in answer quality does not trigger that; `onpar migrate` proposes it and a person decides.

Give `prove` your costs and it prices the move as a range. These inputs are an example, not a result:

```text
$ onpar prove evalset.json --candidate-endpoint http://127.0.0.1:8000/v1 \
    --incumbent-cost 2847 --candidate-cost 317 --traffic-window '14 days'

  Saving: $2,506–$2,530/mo (~89%) on traffic proven at or above the 90% bar
```

## Measured so far

| What | Result | Where |
|---|---|---|
| vLLM 0.35.0, 32 streams | 1,005.9 output tokens/s, all 128 requests inside the latency targets | L40S, Qwen3.5 9B ([run](docs/guide/_runs/aws-l40s-2026-12-25/10-load.txt)) |
| SGLang 1.0.1, 32 streams | 1,003.7 output tokens/s, all 128 inside the targets | same GPU and model ([run](docs/guide/_runs/aws-l40s-2026-12-25/45-load.txt)) |
| vLLM, one stream | 44.7 tokens/s, median of 5 | same ([run](docs/guide/_runs/aws-l40s-2026-12-25/09-measure.txt)) |
| Conversation memory | 32,742 bytes per token allocated, 32,768 planned | SGLang, same GPU ([ADR-0031](docs/adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md)) |
| Conversation memory | five allocations match to the MiB, after the run corrected two | llama.cpp, M4 Max ([ADR-0025](docs/adr/0025-kv-grows-only-in-full-attention-layers.md)) |
| Capture gateway | +0.07 ms at p95, against a 15 ms budget | loopback, a lower bound ([test](onpar-gateway/tests/latency.rs)) |

**The GPU run also found a mistake.** onpar planned 9.0 GB of weights and vLLM loaded 17.6, because that model is published at 16 bits and onpar had counted 8. The server had room for 4.9 full-length requests, not the 8 planned. 1.7.0 fixes that. A second run the same day checked the fix on three GPU shapes: the same plan now leaves room for 15.0 full-length requests on the L40S and 13.3 across four L4s, and the same model is refused on a single L4 before anything is started ([recording](docs/guide/_runs/aws-second-run-2026-12-25/)). That run found three more mistakes, also fixed in 1.7.0: speed was planned about a third too low on NVIDIA (30 tok/s planned, 44.5 measured), gpt-oss weights were planned 3 GiB under what loads, and a cordoned node was counted as available.

## Hardware and engines

There are seven engines with adapters: vLLM, SGLang, llm-d, vLLM-TPU, llama.cpp, MLX and Ollama. onpar writes the engine's own command, which keeps working if you uninstall onpar.

| Hardware | Sized profiles | Default engine | Run on it so far |
|---|---|---|---|
| Apple silicon | M1 to M4, 16 to 512 GB | MLX or llama.cpp | M4 Max |
| NVIDIA | RTX 3060 to eight H200s, DGX Spark, Jetson | vLLM, SGLang or llm-d | L40S, L4 and four L4s |
| AMD | MI300X, Radeon RX 7900 XTX and 9070 XT, Ryzen AI Max+ | vLLM or llama.cpp | none |
| Intel | Arc A770 and B580 | llama.cpp | none |
| Google TPU | v5e, v6e, v5p (planned with `where`, not detected) | vLLM-TPU | none |
| CPU only | 64 GB DDR5, Snapdragon X Elite | llama.cpp | none |

On Kubernetes, `kubectl onpar` reads your nodes and an operator turns a short workload file into a Deployment ([deploy](deploy/README.md)).

## Next to other tools

| If you want | Use | What onpar adds |
|---|---|---|
| To chat with a local model on a desktop | LM Studio. It is far better at this | Nothing. onpar is not a chat app |
| To browse what runs on this machine | [llmfit](https://github.com/AlexsJones/llmfit). It is ahead on interface and shared benchmarks | The steps after sizing |
| To serve a model you have already chosen | vLLM, SGLang, llama.cpp or Ollama | It picks, configures and starts them |
| To score prompts or trace an app | promptfoo or Langfuse | Hardware sizing, serving and a gated move |
| One gateway to many providers | LiteLLM | A quality verdict before traffic moves |
| To replay recorded steps on another model | rightmodeler or Kitaru, the closest to `onpar prove` | Hardware sizing, serving and rollback |

None of the products in our [dated review](docs/10-landscape.md) (23 December 2026) goes all the way from your own traffic to a statistical verdict to a rollback. That is what onpar is for.

**Not a load balancer**, an inference engine, a chat app or a hosting service. The gateway is in your request path only while you migrate ([ADR-0015](docs/adr/0015-in-the-path-only-while-migrating.md)). There is no telemetry, and captures stay on your machine.

## Status: beta, and what is not verified

- **No production traffic.** The capture gateway has never carried real users' requests. Its automatic rollback has met only stub servers, and it does not see a stream that breaks after the first byte.
- **Two NVIDIA GPU models, on one day.** An L40S, an L4 and a four-L4 node, one model per node, on one Kubernetes cluster. No AMD, Intel or TPU hardware, no llm-d routing, no two replicas across nodes, no MIG or HAMi sizing on a cluster. The last three fixes have not themselves been re-run on a GPU.
- **Speeds are estimates** until you run `onpar measure`. onpar has reproduced none of the published speedups that `advise` lists.
- **Conversation memory** is checked on llama.cpp for one request at a time, and on SGLang for one model. vLLM and MLX are unchecked.
- **Five of the 28 models** have unconfirmed specifications: `glm-5.2`, `kimi-k2.7-code`, `kimi-k3`, `deepseek-v4-pro` and `minimax-m3`.
- **Copied requests are timed, not scored.** Scoring re-asks the open model your captured requests.
- **The optional stricter checks** in `prove` have never met a live paid model, and `onpar api` has never run behind a real proxy.
- **The Intel macOS wheel** has never run on an Intel Mac.

- **The app** has run on one Apple silicon Mac only. Windows, Linux, a screen reader and a notarised build are untested.

**Coming from 1.6.0:** 1.6.0 planned NVIDIA, AMD and TPU weights at 8 or 4 bits for models published at 16, so size those again before you rely on them. [What is new in 1.7.0](docs/50-roadmap.md#what-is-new-in-170).

[GA readiness](docs/95-ga-readiness.md) ranks what is left.

## Install

You need Python 3.11 or newer. Sizing is one package with no dependencies. Capture and proof need two more:

```bash
pip install onpar                              # fit, run, measure, crew
pip install onpar onpar-gateway onpar-core     # adds observe, distill and prove
brew install dshakes/tap/onpar                 # macOS
npx onpar-cli@1.7.0 fit                        # through npm
uvx --from onpar==1.7.0 onpar fit              # one exact build
```

Unpinned commands fetch the newest release — currently **1.7.0**. `npx onpar-cli@1.7.0` runs `onpar` 1.7.0 and nothing else. Receipts written through 0.1.4 carry the wrong version. Fixed in 0.1.5, so a receipt now names the build that produced it.

| Then run | You get |
|---|---|
| `onpar doctor` | what is installed, what is missing, and the next command |
| `onpar` | a conversation that asks one question at a time and ends with a plan |
| `onpar learn basics` | thirty-six lessons in five tracks, using your machine's numbers |

**For coding agents,** `onpar-mcp` serves eleven read-only tools: `onpar_fit`, `onpar_explain`, `onpar_where`, `onpar_catalog`, `onpar_advise`, `onpar_build`, `onpar_distill`, `onpar_prove`, `onpar_receipt`, `onpar_guard` and `onpar_learn`. None of them can move traffic ([setup](docs/guide/agents/10-mcp.md)).

## Docs

| | |
|---|---|
| Start | [Install](docs/guide/start/10-install.md) · [First proof](docs/guide/start/30-walkthrough.md) · [Commands](docs/guide/reference/cli.md) |
| Learn | [Memory](docs/guide/learn/20-memory.md) · [Speed](docs/guide/learn/25-speed.md) ([picture](docs/assets/hero-weights.svg)) · [Engines](docs/guide/learn/50-engines.md) · [Proof](docs/guide/learn/60-proving-on-par.md) |
| Design | [Architecture](docs/30-architecture.md) · [Field guide](docs/05-field-guide.md) · [UX](docs/40-ux.md) · [CI gating](docs/90-ci-gating.md) |
| Product | [Verdict](docs/00-verdict.md) · [Landscape](docs/10-landscape.md) · [PRD](docs/20-prd.md) · [Pitch](docs/60-pitch.md) · [Naming](docs/70-naming.md) |
| Status | [Roadmap](docs/50-roadmap.md) · [Plan](docs/80-implementation-plan.md) · [GA readiness](docs/95-ga-readiness.md) |
| [ADRs](docs/adr/) | 32 decisions, including the ones later reversed |

## Development

```bash
cargo test --all                                   # 348 Rust
cargo clippy --all-targets -- -D warnings
uv run --with pytest --with pyyaml --python 3.13 pytest -q   # 3236 Python
```

**3584 tests.** 3236 Python, 348 Rust. Read [`CLAUDE.md`](CLAUDE.md) before you contribute: it holds the conventions and the rules that must not break. Report a vulnerability privately, as [SECURITY.md](SECURITY.md) describes. Licence: [Apache-2.0](LICENSE).
