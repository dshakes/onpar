# Roadmap

Sequenced so each phase ships something **independently useful** — no phase is scaffolding for a later phase.

---

> **Phase markers, refreshed 2026-12-25 (1.7.0).** Every phase below has shipping
> commands. Parts of some phases were not built, and each is marked. Sizing and
> serving have run on NVIDIA GPUs in a real cluster. No phase has been checked on
> production traffic. [GA readiness](95-ga-readiness.md) is the status page. onpar is
> a beta.

## What is new in 1.10.1

- **Windows and Linux are checked on every change.** CI installs the package on Linux, macOS and Windows and runs sizing, `doctor`, the MCP server and the app's server; the test suite also runs on Windows. Limit: nobody has used the app's page there, and Windows cannot start a model yet ([what runs where](guide/start/10-install.md#which-systems)).
- **A force-killed onpar no longer leaves its engine running.** A small watcher stops the engine if onpar dies before it can. Limit: run on macOS with stand-in engines only; a kill of the whole process tree is not covered.
- **Six coding agents have called the server, not two:** Claude Code, Gemini CLI, Codex, OpenCode, Copilot CLI and Continue ([recording](guide/_runs/agents-live.txt)). The six desktop apps have not.
- **Real Safari opened the landing page and the app's Home** ([what was checked](browser-accessibility.md)). Two pages looked at, nothing clicked.
- **The rejected logo designs are deleted,** with the code that drew them. `docs/brand/` holds only the current brand.
- **An install refuses** when `CODEX_HOME` or `COPILOT_HOME` points outside your home folder and the project.

## What is new in 1.10.0

- **A coding agent is a first-class way in.** Bare `onpar` finds the coding agents on your computer and offers to add itself, showing the file and the change first. The app's Home has "Connect your coding agent" ([ADR-0035](adr/0035-the-app-may-add-onpar-to-a-coding-agent-on-one-press.md)). `onpar doctor` reports which agents are connected.
- **One journey any agent can follow.** The new `onpar_next` tool reads the machine and returns the one next step: goal, plan, size, start, measure, cost, prove. Claude Code and Gemini CLI each followed it to the proof plan ([recording](guide/_runs/agent-onboarding.txt)). Limit: ten of the twelve supported clients have never called the server, and no run proved quality on real requests.
- **The old logos are gone.** 191 pictures were retaken or removed, the terminal mark is now `≡`, and a test fails if an old mark or colour returns. The rejected designs have been deleted, and a test fails if a picture reappears in `docs/brand/`.
- Everything listed under 1.9.1 below ships in this release; 1.9.1 was never published on its own.

## What is new in 1.9.1

- **Start from your coding agent.** `onpar` and the app offer to add onpar to the agents they find, after showing the change ([recording](guide/_runs/start-agent.txt), [ADR-0035](adr/0035-the-app-may-add-onpar-to-a-coding-agent-on-one-press.md)). `onpar_next` then takes the agent from a goal to a proof plan, one step at a time ([three runs](guide/_runs/agent-onboarding.txt)), and `onpar doctor` checks each agent's entry. Limit: no new user has tried it, and no run proved anything on real requests.
- **Four providers have now answered for real.** OpenAI (Chat and Responses), Anthropic and Gemini each returned one short prompt, plain and streamed ([recording](guide/_runs/providers-live.txt)). Limit: the other twelve rows are still tested on stubs only.
- **Two coding agents have driven the server from the inside:** Claude Code and Gemini CLI each called a tool on the installed `onpar-mcp` ([recording](guide/_runs/agents-live.txt)). Four more followed in 1.10.1.
- **Stopping a model stops all of it.** The engine runs in its own process group and stop signals the group, so a worker forked mid-stop no longer survives. If onpar itself is killed outright, a small watcher process stops the engine (POSIX). Limit: not if the watcher is killed with it, as when a whole process tree or cgroup is killed.
- **MCP tools refuse a file that is not an onpar artifact** without quoting any of it, and the installer refuses a config link that points outside your home folder.
- **A new mark, `strata`:** a brain cut into level sheets of silicon, half violet and half green ([brand](brand/README.md)). In a terminal it is `≡`. The Plain/Technical switch is gone from the landing page; in the app it is a "Show the working" button beside the plan, and in the course it sits above the text it changes.
- **A security review that runs out of budget says so** in a comment, and its ceiling is higher.

## What is new in 1.9.0

- **Any coding agent can drive onpar.** The MCP server grows from 11 to 21 tools (plan with the four agents, weights lookup, status, measure, cost), with prompts and resources. Starting or stopping a local model over MCP is off unless the server is started with `--allow-local-actions` ([ADR-0034](adr/0034-an-agent-may-start-a-local-model-if-the-operator-says-so.md)). Cutover and cluster apply have no tool. Recording: [mcp-session.txt](guide/_runs/mcp-session.txt).
- **`onpar mcp install`** writes the config for twelve agent clients, showing the change first and keeping a backup. Limit: tested in temporary home folders; no client was driven from the inside.
- **One skill for every agent**, plus a migrate skill and `onpar scan`, which lists paid-model calls in a codebase by provider, file and line without returning any code.
- **Any provider as the paid model.** One provider layer covers fifteen providers and any OpenAI-compatible endpoint ([ADR-0033](adr/0033-one-provider-layer-and-a-key-only-when-named.md)); `onpar providers` lists them and `onpar cost` compares against published prices with their source and date. Limit: every provider is tested on stubs only; no paid API was called.
- **New mark and a calmer palette** ([brand](brand/README.md)).

## What is new in 1.8.1

- **Models already on disk start without contacting anyone.** MLX and llama.cpp are started offline when a complete copy is cached. Evidence: [demo-egress.txt](guide/_runs/demo-egress.txt), [egress-llamacpp.txt](guide/_runs/egress-llamacpp.txt). Limit: not verified for vLLM and SGLang.
- **The plan says what it assumed.** "For 20 people" is planned as 4 requests at once (one in five mid-request), and the guided start now says so and offers to change it. Recording: [start-people.txt](guide/_runs/start-people.txt).
- **More downloads are found.** The weights lookup tries four publishers and checks the exact file exists. Recording: [weights-lookup.txt](guide/_runs/weights-lookup.txt).
- **Checked in three browser engines and on phone sizes**, with an automated accessibility audit; the app's goal box was unusable on phones and is fixed. Write-up: [browser-accessibility.md](browser-accessibility.md). Limit: scripted, with no person using a screen reader, no real Safari and no real phone.
- **The native macOS window is verified** with the new look ([capture](assets/shots/verify/native-window-dark.jpg)).
- **Four more lessons:** training, adapters, other chips, kernels (16 in all).

## What is new in 1.8.0

- **`onpar` with no arguments is a guided start.** It names the machine, asks what you want to build, runs the four agents (Profiler, Scout, Tuner, Critic) and offers the next step. Nothing starts or downloads until you choose it. Recording: [start-interactive.txt](guide/_runs/start-interactive.txt). Limit: run on one Apple silicon Mac. In a script it never prompts and exits 0, where it used to exit 2.
- **The app shows the agents working.** Home opens on "What do you want to build?" and shows each agent's result with its reasons. A Show the working button adds each agent's figures. Screenshots: [docs/assets/app](assets/app/). Limit: not checked in the native window, Safari or a screen reader.
- **A course you operate.** Sixteen lessons at `/learn/`, each an interactive simulation computed by the solver or labelled as an illustration. Limit: figures with no onpar recording were removed; onpar has never run on a TPU, and training and LoRA advice is a Python API with no command.
- **New look.** Logo, colours and type across the site, the app and the diagrams ([brand guide](brand/README.md)).
- **Fixed:** the crew's printed run command dropped the use case, so a plan made for one engine could start another.

## What is new in 1.7.0

What you can do now that 1.6.0 could not do, each with its evidence and its limit.

**Use it without a terminal**

| You can | Evidence | Limit |
|---|---|---|
| Type a goal in an app, see the steps and commands, and press each one: `onpar ui`, or `onpar desktop` for a macOS window | [ADR-0032](adr/0032-the-desktop-app-is-a-control-room-not-a-chat-product.md), [recording](guide/_runs/app-2026-12-25.txt), [#331](https://github.com/dshakes/onpar/pull/331) | Run on one M4 Max. Not on Windows, Linux or an Intel Mac. The model server it starts has no key |

**Trust the size on a GPU**

| You can | Evidence | Limit |
|---|---|---|
| Get weights sized at the precision the engine loads. vLLM, SGLang, llm-d and vLLM-TPU are counted at 16 bits, and `--quant q4` with them is an error | [ADR-0031](adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md), [second GPU run](guide/_runs/aws-second-run-2026-12-25/), [#327](https://github.com/dshakes/onpar/pull/327) | Fewer models fit a given GPU than 1.6.0 said. Two models checked on vLLM, one on SGLang |
| Read a speed estimate for NVIDIA set from a measurement: 44.5 tok/s, where onpar had planned 30 | [#329](https://github.com/dshakes/onpar/pull/329) | One model on one L40S. Not re-run since the change |
| Size 28 more machines, 48 in all: GeForce and Radeon cards, Intel Arc, Jetson, DGX Spark, laptops without a GPU | [#328](https://github.com/dshakes/onpar/pull/328) | Of the 28, none has been run on |

**Move traffic with a way back**

| You can | Evidence | Limit |
|---|---|---|
| Leave a canary alone. The gateway returns traffic to the paid model by itself when the open model's error rate is 2 points higher or its p95 latency is over twice as long | [ADR-0030](adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md), [#326](https://github.com/dshakes/onpar/pull/326) | Stub servers only. Needs 20 open-model requests first. Does not judge answer quality |
| Read the live stage and health into the decision with `onpar migrate --gateway` | the same | A person still applies every advance |

**Run it on Kubernetes**

| You can | Evidence | Limit |
|---|---|---|
| Get a pod that is ready only when the engine answers, keeps its weights across a container restart, and can be replaced on a single GPU | [deploy](../deploy/README.md), [second GPU run](guide/_runs/aws-second-run-2026-12-25/) | A new pod downloads the weights again. Writing status needs `kubectl` 1.24 |
| Have cordoned, NotReady and tainted nodes left out, with the reason in the status | [#329](https://github.com/dshakes/onpar/pull/329) | Offline tests only |

## Shipped in 1.6.0

| What | Where it is decided or merged |
|---|---|
| Agent crew, `onpar crew` | [ADR-0024](adr/0024-agents-propose-the-solver-disposes.md) |
| Job API, `onpar api` | [ADR-0026](adr/0026-an-authenticated-job-api-with-no-open-mode.md), [#320](https://github.com/dshakes/onpar/pull/320) |
| Fractional GPU sizing (HAMi sized; DRA, KAI, Run:ai and MPS refused) | [ADR-0027](adr/0027-fractional-gpus-are-sized-by-the-request.md), [#319](https://github.com/dshakes/onpar/pull/319) |
| Hybrid-attention KV sizing | [ADR-0025](adr/0025-kv-grows-only-in-full-attention-layers.md), [#317](https://github.com/dshakes/onpar/pull/317), [#318](https://github.com/dshakes/onpar/pull/318) |
| `--use-case` and engine-flag updates | [#316](https://github.com/dshakes/onpar/pull/316) |
| Load benchmark, `onpar measure --load` | [#319](https://github.com/dshakes/onpar/pull/319) |
| Non-inferiority gate | [ADR-0028](adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md), [#322](https://github.com/dshakes/onpar/pull/322) |
| Early stop for futility | [ADR-0029](adr/0029-stop-asking-early-only-to-say-no.md), [#322](https://github.com/dshakes/onpar/pull/322) |
| Catalogue of 28 models, five unverified | [#317](https://github.com/dshakes/onpar/pull/317) |

---

## Phase 0 — `onpar fit` (weeks 1–3) ← *shipped*

**Ships:** a free, zero-config CLI that answers *"what can I actually run on this machine?"*

- Hardware profiler (Apple unified / NVIDIA / AMD / CPU)
- Model catalog with license flags and MoE-correct sizing
- Fit solver with `--explain`
- Runtime recommendation across seven engines
- `onpar learn`: 36 lessons across five tracks (basics, intermediate, hardware, serving, hosting), every figure from the solver for the host
- `onpar doctor`: gateway, extension and engine status, and the next command to run

**Why first:** smallest thing with real standalone value. Correct MoE and GQA math alone beats most advice online. It's shareable, it builds the audience, and it validates the hardware layer everything else depends on. Nothing else in the loop needs to exist for this to be useful.

**Done when:** a stranger with an M-series Mac or a 4090 runs one command and gets a correct, auditable answer.

---

## Phase 1 — Observe (weeks 4–7) ← *shipped, not run on production traffic*

**Ships:** drop-in proxy + capture + cost dashboard. Useful even if you never switch.

- Rust gateway that captures OpenAI chat, OpenAI Responses and Anthropic Messages as one record
- Capture with **redaction-before-persistence, failing closed**. Tool-call arguments are redacted, a non-2xx upstream is never captured, and the log is encrypted at rest (XChaCha20-Poly1305)
- Cost/latency/volume dashboard by model and route
- 15 ms p95 budget (NFR-1), measured at +0.07 ms added

**Done when:** someone leaves it running for a week because the cost dashboard alone is worth it.

---

## Phase 2 — Distill (weeks 8–11) ← *shipped, except Inspect AI export*

**Ships:** production traffic → private eval set.

- Task clustering on structural features. Embedding features were not built
- Representative sampling per cluster
- Versioned eval sets, human-editable. Export to Inspect AI is not built
- `onpar distill --import` for a Langfuse generations export or OpenAI-compatible request/response pairs

**Risk:** clustering quality is subjective. Ship with manual cluster editing from day one — do not pretend the algorithm is right.

---

## Phase 3 — Prove (weeks 12–18) — **the hero** ← *shipped, not proven on a real migration*

**Ships:** the equivalence matrix, regret analysis and the app (`onpar ui`), which reads a receipt but does not draw the matrix.

- Three-tier grader stack
- Position-swapped pairwise judging with disclosed agreement rates, measured through blind human labelling (`onpar label`) and with judge length bias disclosed beside position bias
- Wilson intervals, `?` when the evidence is thin, receipt format v3 (content-addressed, local, re-verifiable)
- Agentic steps replayed with everything the incumbent saw; whole sessions replayed from the recording; decision agreement chance-corrected ([ADR-0020](adr/0020-agentic-evals-replay-the-step-not-the-prompt.md)) — *shipped 2026-10-31*
- Equivalence matrix view with full drill-down
- Regret clustering + hybrid policy recommendation
- Shareable exported report
- Optional gates that can only hold or decline: `--require-non-inferior` ([ADR-0028](adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md)) and `--stop-early` ([ADR-0029](adr/0029-stop-asking-early-only-to-say-no.md))

**Longest phase, and correctly so.** This is the product. Everything before it is setup; everything after is execution. Budget for grader calibration to take longer than the code.

**Done when:** a team makes a real migration decision from the report and it holds in production.

---

## Phase 4 — Deploy / "inference in a box" (weeks 19–25) ← *partly shipped*

**Ships:** `onpar box` + `onpar build` + `onpar run` — a portable box that serves an OpenAI-compatible endpoint on any hardware, plus native config generation for every target. Seven engines have adapters: vLLM, vLLM-TPU, SGLang, llm-d, llama.cpp, MLX and Ollama.

- Local: MLX, llama.cpp Metal, Ollama
- GPU and TPU: vLLM, vLLM-TPU, SGLang + RadixAttention
- K8s: llm-d + GAIE `InferencePool`
- Spec-decode and quantization tuned from Phase 0's solve and Phase 3's proof
- CI that checks generated flags against installed engines, and probes MLX and llama.cpp with a small model

- **Zero-config by default** — thirteen knobs auto-set from ③ hardware and ② observed traffic, each with a stated reason; no tuning flag is ever required ([ADR-0004](adr/0004-zero-config-deployment.md))
- **Benchmark-and-revert** — *not built.* `onpar measure` measures; nothing drops an optimization on its own
- **The box** — one command, one endpoint, two delivery mechanisms: container on Linux/CUDA/ROCm/k8s, supervised native on macOS/Metal ([ADR-0005](adr/0005-inference-in-a-box.md))
- **Re-tune on arrival** — *not built.* `onpar box` solves each target against its own host class

**Constraint:** generated artifacts must run with onpar uninstalled (NFR-4). Test that explicitly.

**Risk:** a wrong auto-tune is worse than no auto-tune — an untuned `num_speculative_tokens` at high concurrency makes users *slower* and they never learn why. Roofline estimates pick candidate settings; **measurement ratifies them**. Never ship a computed optimization unmeasured.

---

## Phase 5 — Cut over (weeks 24–30) ← *shipped, except the TUI; no real cutover yet*

**Ships:** the risk-removal layer.

- Shadow mode: mirror, time, serve nothing. Mirrored replies are not scored; `onpar migrate` scores replies to captured requests
- Canary at 5%, 25% and 50%. The gateway rolls back by itself on errors or latency ([ADR-0030](adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)). Rollback on an **eval** regression is proposed, and a person applies it
- Hybrid per-cluster routing (open here, closed for the regret set)
- TUI cockpit (*not built*); rollback < 10s (design target, see [UX](40-ux.md))
- Nothing authorises a cutover except shadow mode. A judge alone never promotes
- An advance pays for every look: the scheduled loop's false-advance rate is 5% across the migration, not per pass ([ADR-0021](adr/0021-an-advance-pays-for-every-look.md)) — *shipped 2026-12-15*
- Hand off to GAIE/llm-d post-cutover and exit the datapath ([ADR-0015](adr/0015-in-the-path-only-while-migrating.md))

---

## Phase 6 — Guard (weeks 31+) ← *shipped in part: `onpar guard` and `onpar watch` propose, a person re-proves*

**Ships:** the reason it's a subscription and not a one-shot tool.

- Model release watcher
- Auto re-eval on your set
- Promotion proposals with cost/quality delta
- Regression detection on your own prompt changes

---

## Parallel: surfaces

`onpar-mcp` (twenty tools that read or plan), the bare-`onpar` conversation and the docs-site curriculum with its interactive memory lab were built alongside, not after. The CLI is P0 from Phase 0. `onpar crew` and `onpar api` arrived in 1.6.0, and the app in 1.7.0.

---

## Next, ranked by what is still missing

Candidates, not commitments. Item 2 is partly done; the rest are not.

1. **A real end-to-end run on live traffic**, with the capture log inspected for readable prompt text.
2. **The rest of the hardware.** NVIDIA L40S and L4 have run, with vLLM, SGLang and the operator. Left: llm-d across nodes, a shared-GPU scheme, AMD, Intel and TPU, and KV sizing on vLLM and MLX.
3. **The gates against a live incumbent**, including its noise floor.
4. **A receipt format that can carry non-inferiority.** Today the flag changes the exit code and the receipt stays the same (ADR-0028).
5. **Early stopping for success.** `--stop-early` only says no. A stop that says *on par* needs a different bound in the receipt (ADR-0029).
6. **A TLS and SSO story for the job API.** A tested setup behind a proxy (ADR-0026).
7. **Integration with a first host platform**, over the job API.
8. **Refreshed landscape pricing.** The [landscape](10-landscape.md) pricing is from the 31 Oct 2026 scan.

Smaller candidates from that scan, also not built:

- Tool-call schema-validity rate as a headline metric beside quality.
- Prefix-overlap measurement on the captured corpus, turned into a predicted hit rate per runtime. Labelled an estimate.
- A protocol-translation diff between Responses or Messages and Chat Completions, reporting fields dropped.
- Trace import from Kitaru and LangSmith, beside the Langfuse import.
- A format-sensitivity test on your own traffic.

---

## Sequencing logic

```
fit ──────────────────────────────────────────►  standalone, free, shareable
      observe ────────────────────────────────►  standalone, cost value
              distill ────────────────────────►  needs observe
                      PROVE ──────────────────►  needs distill + fit   ★ hero
                            deploy ───────────►  needs prove (don't deploy unproven)
                                   cutover ───►  needs deploy
                                           guard  needs prove
```

Two independent on-ramps (`fit`, `observe`) converge on the hero. If Phase 3 fails to produce trustworthy verdicts, **stop** — there is no company without it, and shipping Phase 4+ on bad graders actively harms users.

---

## What we are explicitly not building

Restating, because scope creep here is fatal: no inference engine, no production load balancer, no chat product (a test bench is not one, [ADR-0032](adr/0032-the-desktop-app-is-a-control-room-not-a-chat-product.md)), no RAG framework, no fine-tuning, no hosted inference. Every one of these has a well-funded incumbent and none of them is the gap.
