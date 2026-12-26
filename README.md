<p align="center"><img src="docs/assets/brand/logo-banner.svg" alt="onpar. Run your own AI. Prove it is on par." width="960"></p>

onpar finds an open-weight AI model your own hardware can run, sets it up, and tests it on your real requests against the one you pay for.

```bash
pip install onpar
onpar                                           # asks what you need, then plans it
onpar crew "a support chat assistant for 40 people"
```

**From your coding agent.** This shows the change for each agent it finds, and writes nothing until you name one:

```bash
onpar mcp install
onpar mcp install --client cursor               # or claude-code, codex, gemini and eight more
```

Then tell it: *“Use onpar to plan a model for this machine.”* It plans, sizes, prices and prepares the proof. It cannot start a model unless you allow that, and it can never move your traffic ([each agent](docs/guide/agents/05-any-agent.md)).

<img src="docs/assets/crew-live.svg" alt="Four agents work through one goal in turn: Profiler, Scout, Tuner, Critic. Each shows the result onpar printed for an Apple M4 Max." width="100%">

[**Try it in your browser**](https://dshakes.github.io/onpar/) · [Learn how it works](https://dshakes.github.io/onpar/learn/) · [Docs](https://dshakes.github.io/onpar/docs/) · [![status](https://img.shields.io/badge/status-beta-0B6A55?style=flat-square)](#what-is-not-proven) [![tests](https://img.shields.io/badge/tests-3898-0B6A55?style=flat-square)](#details)

<table><tr>
<td width="33%"><a href="https://dshakes.github.io/onpar/demos/#start"><img src="site/assets/demos/start.gif" alt="Typing onpar and choosing a chat assistant. Four agents plan it and say what is not proven."></a><br>Ask, get a plan</td>
<td width="33%"><a href="https://dshakes.github.io/onpar/demos/#app-use"><img src="site/assets/demos/app-use.gif" alt="A prompt sent in the app. The reply streams in with its timing."></a><br>Send it a prompt</td>
<td width="33%"><a href="https://dshakes.github.io/onpar/demos/#prove"><img src="site/assets/demos/prove.gif" alt="197 test requests replayed. The receipt shows one task proven and six not."></a><br>Test it against the paid model</td>
</tr></table>

Recorded on a real machine, not staged. [**Watch all six demos**](https://dshakes.github.io/onpar/demos/) · [Check every claim yourself](docs/trust.md)

## It runs on real hardware

<img src="docs/assets/inference-live.svg" alt="32 requests stream into an NVIDIA L40S, its memory fills, and 1,006 tokens a second stream out. Measured on 2026-12-25." width="100%">

<table>
<tr><td width="33%"><a href="docs/assets/app/home-dark.png"><img src="docs/assets/app/home-dark.png" alt="Say what you want"></a><br>Say what you want</td><td width="33%"><a href="docs/assets/app/explore-dark.png"><img src="docs/assets/app/explore-dark.png" alt="See what fits"></a><br>See what fits</td><td width="33%"><a href="docs/assets/app/deploy-dark.png"><img src="docs/assets/app/deploy-dark.png" alt="Start it"></a><br>Start it</td></tr>
<tr><td width="33%"><a href="docs/assets/shots/term-nvidia-smi.svg"><img src="docs/assets/shots/term-nvidia-smi.svg" alt="The GPU it ran on"></a><br>The GPU it ran on</td><td width="33%"><a href="docs/assets/shots/term-vllm-load.svg"><img src="docs/assets/shots/term-vllm-load.svg" alt="32 streams at once"></a><br>32 streams at once</td><td width="33%"><a href="docs/assets/shots/term-not-proven.svg"><img src="docs/assets/shots/term-not-proven.svg" alt="One task proven, six not"></a><br>One task proven, six not</td></tr>
</table>

| | Verified on | Recording |
|---|---|---|
| <img src="docs/assets/illus/chip.svg" width="40" alt=""> | NVIDIA L40S, with vLLM and SGLang | [2026-12-25](docs/guide/_runs/aws-l40s-2026-12-25/) |
| <img src="docs/assets/illus/gpus.svg" width="40" alt=""> | NVIDIA L4, one and four together | [2026-12-25](docs/guide/_runs/aws-second-run-2026-12-25/) |
| <img src="docs/assets/illus/laptop.svg" width="40" alt=""> | Apple M4 Max, with MLX and llama.cpp | [llama.cpp](docs/guide/_runs/measure.txt), [MLX](docs/guide/_runs/app-2026-12-25.txt) |

## It says no when the answer is no

<img src="docs/assets/proof.svg" alt="Seven tasks with 95% intervals against a 90% bar. One clears it." width="100%">

A test of 197 requests (196 from a script, one typed by hand), not a customer's traffic. One task may move. The rest stays with the paid model.

## What is not proven

- **No real users yet.** The gateway and its automatic rollback have met test servers only.
- **No AMD, Intel or TPU run.** Those plans are sized, not tested.
- **Speeds are estimates** until you run `onpar measure`.
- **Windows and Linux are checked by CI only.** It installs the package there and runs sizing, `doctor` and the MCP server. Nobody has used the app's page on either. Windows cannot start a model yet ([what runs where](docs/guide/start/10-install.md#which-systems)).

[Everything left before general availability](docs/95-ga-readiness.md).

## Details

<details><summary><b>Install options and exact versions</b></summary>

You need Python 3.11 or newer. Sizing is one package with no dependencies. Capture and proof need two more.

```bash
pip install onpar onpar-gateway onpar-core     # adds observe, distill and prove
brew install dshakes/tap/onpar                 # macOS
npx onpar-cli@1.10.0 fit                        # through npm
uvx --from onpar==1.10.0 onpar fit              # one exact build
```

Unpinned commands fetch the newest release — currently **1.10.0**. `npx onpar-cli@1.10.0` runs `onpar` 1.10.0 and nothing else. Receipts written through 0.1.4 carry the wrong version. Fixed in 0.1.5, so a receipt now names the build that produced it.

| Then run | You get |
|---|---|
| `onpar doctor` | what is installed, what is missing, and the next command |
| `onpar learn basics` | thirty-six lessons in five tracks, using your machine's numbers |

**Coming from 1.6.0:** it planned NVIDIA, AMD and TPU weights at 8 or 4 bits for models published at 16. Size those again. [What is new in 1.7.0](docs/50-roadmap.md#what-is-new-in-170).

</details>

<details><summary><b>What <code>onpar fit</code> prints</b></summary>

`onpar fit --context 32k --concurrency 8` on an Apple M4 Max, trimmed to four of the 19 models that fit and one of the nine that do not:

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

`kv` is the memory that holds conversations in progress. `~tok/s` is an estimate, not a measurement. `--explain <model-id>` shows the arithmetic behind a row.

There are seven engines with adapters: vLLM, SGLang, llm-d, vLLM-TPU, llama.cpp, MLX and Ollama. onpar writes the engine's own command, which keeps working if you uninstall onpar. On Kubernetes, `kubectl onpar` reads your nodes and an [operator](deploy/README.md) creates the Deployment.

</details>

<details><summary><b>Capture, prove, then move gradually</b></summary>

The gateway removes personal data it recognises before writing anything to disk, encrypts the file, and stops at Ctrl-C. It added +0.07 ms at p95 against a 15 ms budget, on loopback, which is a lower bound ([test](onpar-gateway/tests/latency.rs)).

```text
$ onpar observe --upstream https://api.openai.com/v1

  In your request path from now until Ctrl-C, and not after (ADR-0015).
  capture   ~/.onpar/captures.log (key: ~/.onpar/capture.key)
  control   POST /control/* needs the admin token in ~/.onpar/captures.admin-token (owner-only)
  upstream  https://api.openai.com/v1
  listening http://127.0.0.1:8787
  point your base_url at http://127.0.0.1:8787/v1 and nothing else changes.
```

`onpar distill` groups the requests by task. `onpar prove` replays them and writes a receipt, trimmed here to three of seven tasks:

```text
$ onpar receipt receipt.json

NOT PROVEN either way — not enough evidence:
  · tools offered, unused · free text · <=1k context 100% [76%–100%] over 12 items — needs 35 to clear the bar at this rate
  · free text · <=1k context #2  81% [66%–91%] over 37 items (3 duplicate prompt(s) merged)

Proven at or above the 90% bar:
  · structured JSON · <=1k context 100% [91%–100%] over 40 items

Movable: 20% of captured traffic
```

A task passes only when its whole 95% interval clears the bar. The one pass would not survive a correction for testing seven tasks, and the report says so.

Give it your costs and it prices the move as a range. These inputs are an example, not a result:

```text
$ onpar prove evalset.json --candidate-endpoint http://127.0.0.1:8000/v1 \
    --incumbent-cost 2847 --candidate-cost 317 --traffic-window '14 days'

  Saving: $2,506–$2,530/mo (~89%) on traffic proven at or above the 90% bar
```

The open model then gets a copy of each request, and after that 5%, 25%, 50% and all of them. A person approves every increase. The gateway goes back by itself when the open model fails more often or slows down ([the rule](docs/adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)). A drop in answer quality is proposed to a person instead.

**Not a load balancer**, an inference engine, a chat app or a hosting service. The gateway is in your request path only while you migrate ([ADR-0015](docs/adr/0015-in-the-path-only-while-migrating.md)). There is no telemetry, and captures stay on your machine.

</details>

<details><summary><b>For coding agents</b></summary>

Any agent that speaks MCP can use onpar, whoever makes it. `onpar mcp install --client NAME` sets it up for twelve of them ([blocks for each](docs/guide/agents/05-any-agent.md)), and `skills/` holds two skills: when to use onpar, and how to move a codebase off a closed model.

`onpar-mcp` serves twenty tools that read or plan: `onpar_next`, `onpar_fit`, `onpar_explain`, `onpar_where`, `onpar_catalog`, `onpar_advise`, `onpar_build`, `onpar_distill`, `onpar_prove`, `onpar_receipt`, `onpar_guard`, `onpar_learn`, `onpar_crew`, `onpar_guide`, `onpar_weights`, `onpar_local_status`, `onpar_measure`, `onpar_cost`, `onpar_providers` and `onpar_scan`. Two more start and stop a local model, only if you pass `--allow-local-actions`. None of them can move traffic ([what an agent may call](docs/guide/agents/10-mcp.md)).

The model you pay for can come from sixteen kinds of API, from OpenAI and Anthropic to Bedrock and any OpenAI-compatible address ([the matrix](docs/guide/reference/50-providers.md), tested on stubs only).

</details>

<details><summary><b>All the documents</b></summary>

| | |
|---|---|
| Start | [Install](docs/guide/start/10-install.md) · [First proof](docs/guide/start/30-walkthrough.md) · [Commands](docs/guide/reference/cli.md) |
| Learn | [Memory](docs/guide/learn/20-memory.md) · [Speed](docs/guide/learn/25-speed.md) ([picture](docs/assets/hero-weights.svg)) · [Engines](docs/guide/learn/50-engines.md) · [Proof](docs/guide/learn/60-proving-on-par.md) |
| Design | [Architecture](docs/30-architecture.md) · [Field guide](docs/05-field-guide.md) · [UX](docs/40-ux.md) · [CI gating](docs/90-ci-gating.md) |
| Product | [Verdict](docs/00-verdict.md) · [Landscape](docs/10-landscape.md) · [PRD](docs/20-prd.md) · [Pitch](docs/60-pitch.md) · [Naming](docs/70-naming.md) |
| Status | [Roadmap](docs/50-roadmap.md) · [Plan](docs/80-implementation-plan.md) · [GA readiness](docs/95-ga-readiness.md) |
| [ADRs](docs/adr/) | 35 decisions, including the ones later reversed |

</details>

<details><summary><b>Work on onpar</b></summary>

```bash
cargo test --all                                   # 348 Rust
cargo clippy --all-targets -- -D warnings
uv run --with pytest --with pyyaml --python 3.13 pytest -q   # 3550 Python
```

**3898 tests.** 3550 Python, 348 Rust. Read [`CLAUDE.md`](CLAUDE.md) before you contribute. Report a vulnerability privately, as [SECURITY.md](SECURITY.md) describes.

</details>

Licence: [Apache-2.0](LICENSE).
