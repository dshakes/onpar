# Architecture

**Principle:** own the judgment, depend on the plumbing. Every box below is either *ours because it's the moat* or *someone else's because they're better at it*.

Refreshed 2026-12-25 against 1.7.0. It is a beta: [what is not verified](../README.md#status-beta-and-what-is-not-verified) is listed in the README. The datapath is a Rust gateway ([ADR-0007](adr/0007-tech-stack.md)) that sits in the request path only while migrating ([ADR-0015](adr/0015-in-the-path-only-while-migrating.md)). The control plane is Python with zero runtime dependencies in `onpar fit`.

![The architecture](assets/architecture.svg)

---

## System view

```
┌──────────────── your app (unchanged, base_url swapped) ─────────────────┐
└──────────────────────────────────┬──────────────────────────────────────┘
                                   ▼
              ┌────────── onpar proxy (datapath) ──────────┐
              │  capture · redact · shadow · canary · gate    │   ← ours (thin, Rust)
              │  OpenAI chat · OpenAI Responses · Anthropic   │
              │  Messages, captured as one record             │
              └───────┬──────────────────────────┬────────────┘
                      ▼                          ▼
              closed provider            open model runtime
              (OpenAI/Anthropic)         (vLLM · vLLM-TPU · SGLang · llm-d
                                          · llama.cpp · MLX · Ollama)
                      │                          │
                      └──────────┬───────────────┘
                                 ▼
        ┌──────────── control plane (off datapath) ────────────┐
        │                                                       │
        │  ┌─────────┐  ┌────────┐  ┌───────┐  ┌────────────┐  │
        │  │ DISTILL │→ │  FIT   │→ │ PROVE │→ │  GENERATE  │  │
        │  │ cluster │  │ solver │  │ judge │  │  config    │  │
        │  └─────────┘  └────────┘  └───────┘  └────────────┘  │
        │       ▲            ▲          ▲             │         │
        │       └────────────┴──────────┴─────────────┘         │
        │                    GUARD (drift watch)                │
        └───────────────────────────┬───────────────────────────┘
                                    ▼
                    ┌──────── store (local, on disk) ────────┐
                    │ encrypted capture log · eval sets      │
                    │ receipts · migration state · run logs  │
                    └────────────────────────────────────────┘
                                    ▲
        surfaces ───────────────────┴───────────────────
        CLI · app · conversation · crew · job API · Python SDK · MCP server
```

---

## Build vs. depend

| Component | Decision | Why |
|---|---|---|
| Multi-provider routing | **LiteLLM, if you want it** | Solved. onpar's gateway routes between the incumbent and one candidate and does not replace a router. Run it in front of or behind LiteLLM |
| Benchmark runner | **none bundled** | The eval set is a plain JSON file (`evalset.json`) that `onpar prove` runs directly. Exporters for Inspect AI and promptfoo are specified (PRD FR-5) and not yet shipped. promptfoo has been OpenAI-owned since 9 Mar 2026, which is conflicted for a product about leaving OpenAI |
| Capability screening | **lm-eval-harness**, not integrated | The academic standard; would serve for catalog priors only |
| Inference engines | **all of them** | Never compete |
| Production routing | **GAIE / llm-d EPP** | KV-cache-aware. Its 3× tok/s and 2× TTFT figures are published ones, not reproduced here. Adopt. |
| K8s serving | **llm-d / GAIE** | The operator emits a plain Deployment and Service ([below](#what-the-operator-writes)). An `InferencePool` renderer exists in `onpar-core` and no command calls it yet. KServe config is not generated |
| — | — | — |
| Task clustering | **ours** | Moat |
| Fit solver | **ours** | Moat |
| Grader stack | **ours** | Moat — and the highest-risk component |
| Equivalence matrix | **ours** | Moat — the hero artifact |
| Migration router logic | **ours** | Moat — quality-gated canary is unowned |
| Config generation | **ours** | Moat — hardware-aware tuning is the differentiator |
| Drift watch | **ours** | Moat |

**Our datapath code is deliberately thin.** Everything expensive happens off-path in the control plane. NFR-1 (<15 ms) is only achievable if we resist putting judgment in the proxy.

---

## The runtime abstraction (the load-bearing decision)

Dev is Apple Metal. Prod is CUDA. They share nothing but the OpenAI wire format.

The planner (`plan.py`) states intent as settings, and an adapter per engine in `engines.py` turns them into that engine's own flags. A setting with no verified flag is reported as a gap. Seven engines have adapters: vLLM, vLLM-TPU, SGLang, llm-d, llama.cpp, MLX and Ollama.

The Rust `Runtime` trait lives in `onpar-core/src/runtime/`, with implementations for vLLM, SGLang and llm-d. No engine-specific type escapes it ([ADR-0002](adr/0002-runtime-abstraction.md)). The CLI does not call it.

```rust
pub trait Runtime: Send + Sync {
    fn name(&self) -> &'static str;
    fn supports(&self, hw: &Hardware, model: &ModelSpec) -> Feasibility;
    fn plan(&self, hw: &Hardware, model: &ModelSpec, wl: &Workload) -> Result<RuntimePlan>;
    fn render(&self, plan: &RuntimePlan, target: Target) -> Result<Vec<Artifact>>;
}
```

Three rules:
1. **`render` emits native config, never a wrapper.** BentoML's rebuild-push-redeploy friction and one-release upstream lag are the failure mode we're avoiding. The user gets a real `vllm serve` command or a real `InferencePool`.
2. **`supports` is honest.** Returning "yes, degraded" beats a runtime error on a customer's cluster.
3. **No engine type leaks above this Protocol.** The moment `PROVE` imports `vllm`, portability is gone.

`onpar box` and `onpar host` write container files that publish their ports on 127.0.0.1.

---

## The planner: thirteen knobs, each with a reason

`onpar build` and `onpar run` turn what you need into flags. `--use-case` says what the traffic is (chat, rag, agent, extraction, batch, completion, voice or reasoning). The planner sets thirteen settings per engine: context length, max concurrent, chunked prefill, prefix reuse, speculative decoding, memory fraction, tensor parallel, structured output, quantisation, KV-cache dtype, LoRA fleet, tool-calling parser and thinking. Every knob carries a `why`. Three forks decide most of it.

<img src="assets/autotune.svg" alt="The thirteen knobs the planner sets per engine, with the three forks: prefix sharing picks the engine, concurrency decides speculative decoding, latency budget decides chunked prefill." width="100%">

1. **Prefix sharing picks the engine.** Shared long prefixes favour SGLang's radix reuse. Otherwise vLLM's PagedAttention is the better-supported default.
2. **Concurrency decides speculative decoding.** Drafting is disabled past the batch cliff, where the verify step competes with real tokens. Which drafting method applies depends on the model and engine, DFlash drafters included (`techniques.py`, `engines.py`). No published speedup is reproduced.
3. **Latency budget decides chunked prefill.** It protects time-to-first-token at a small throughput cost.

If the roofline says the inter-token budget is unreachable on the host, the plan says so in its warnings rather than shipping authoritative-looking flags. Throughput figures are roofline estimates, not measured. Measurement ratifies them ([ADR-0004](adr/0004-zero-config-deployment.md)). The automatic benchmark-and-revert step that ADR describes is not built.

`onpar measure` times one request at a time against a running endpoint. `onpar measure --load 1,4,16` sends concurrent streams instead. It reports time-to-first-token and inter-token latency percentiles, and goodput against `--slo-ttft-ms` and `--slo-itl-ms`. A percentile with too few samples is withheld. It has run against vLLM 0.35.0 and SGLang 1.0.1 on an NVIDIA L40S, and vLLM on four L4s ([runs](guide/_runs/aws-second-run-2026-12-25/)).

---

## Data model (sketch)

These are the concepts, not class names. A crew run is separate: an append-only `events.jsonl` per run.

```
Project            one app/workload boundary (cf. AnythingLLM workspaces)
 └ Capture         raw request/response, redacted, cost, latency, tool calls
     └ Cluster     task type — the unit everything else is measured in
         └ EvalItem   sampled prompt + incumbent baseline response
 HardwareProfile   detected target, versioned (hardware changes)
 ModelSpec         catalog entry: params, layers, kv_heads, head_dim, license, quants
 FitResult         model × hw × quant → feasible, max_ctx, max_concurrency, projected tok/s
 EvalRun           candidate × eval_set → scores, judge config, engine revision
 Equivalence       cluster × model → score, CI, regret notes
 Rollout           shadow/canary/cut state, gates, rollback history
```

**Cluster is the atomic unit.** Not "the model is 94% as good" — that's meaningless. *"The model is 96% on codegen and 62% on long-context refactor"* is actionable, and it's what makes hybrid routing and regret analysis possible.

---

## Fit solver math

```
weights_bytes  = params × bits_per_weight / 8
kv_bytes       = 2 × layers × kv_heads × head_dim × seq_len × dtype_bytes × batch
overhead       ≈ activations + fragmentation + runtime  (engine-specific factor)
required       = weights + kv + overhead
feasible       ⟺ required ≤ usable_memory
```

`kv_bytes` above is the dense case. In a hybrid model only the full-attention layers grow with `seq_len`.

<img src="assets/sizing-four-ways.svg" alt="Four ways sizing goes wrong: mixture-of-experts on active parameters, attention heads for key-value heads, the grouped-query formula on a latent-attention model, and every layer of a hybrid model charged for the whole context." width="100%">

Notes that matter:
- **MoE** (Kimi K3: 2.8T total, ~16 of 896 experts active): weights need *total* params resident, compute scales with *active*. Getting this wrong is the most common sizing error in the wild.
- **GQA**: `kv_heads` ≪ `attn_heads`. Using attention heads overestimates KV by up to 8×.
- **MLA** (DeepSeek family): the cache stores a compressed `kv_lora_rank` latent. The GQA formula overestimates KV by about 64×. A catalog entry with `kv_scheme: mla` must set `kv_lora_rank`, and a test enforces it.
- **Hybrid attention** ([ADR-0025](adr/0025-kv-grows-only-in-full-attention-layers.md), Qwen3.5 and later, Gemma 4, gpt-oss): full layers grow with context, sliding layers keep a window, linear layers keep a fixed state. Charging every layer overstated Qwen3.5 by 4×. The fields are `kv_full_layers` and `kv_window`. Checked against llama.cpp on an M4 Max, one request at a time, and against SGLang on an L40S for one model (32,742 bytes a token against 32,768 planned). The Rust `ModelSpec` still uses the all-layers formula.
- **Precision** depends on the engine, because it is a property of the file the engine loads ([ADR-0031](adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md)):

  | Engine | Loads | Sized at |
  |---|---|---|
  | llama.cpp, Ollama | GGUF files | q3 to q8, or fp16 |
  | MLX | its own `-4bit` to `-8bit` repos, or the original | q4 to q8, or 16 bits |
  | vLLM, SGLang, llm-d, vLLM-TPU | the checkpoint as published | 16 bits; fp8 only where the catalogue names such a repo. `--quant q4` is an error |

  A model published already quantised (gpt-oss) is sized from its checkpoint. Bits per weight are effective figures (q4 is 4.5).
- **Speed** is memory bandwidth divided by bytes read per token, times a factor: 1.0 on NVIDIA, set from one measured model, and 0.72 elsewhere, an assumption (`BANDWIDTH_EFFICIENCY` in `fit.py`).
- **Apple unified memory** is shared with the OS and GPU. Usable ≈ 75% of total, and `iogpu.wired_limit_mb` can raise it — surface that as a tunable, don't silently assume.
- Solve at **observed** context lengths from stage ②, not the model's advertised max. Nobody actually sends 1M tokens. You pass the length with `--context`; nothing feeds it from the eval set automatically.
- The catalogue (`src/onpar/models.json`) holds 28 models. Five are unverified: `glm-5.2`, `kimi-k2.7-code`, `kimi-k3`, `deepseek-v4-pro` and `minimax-m3`.

---

## GPUs in a cluster

The operator reads each node's labels and annotations, sizes against what a pod will get, and refuses what it cannot size ([ADR-0027](adr/0027-fractional-gpus-are-sized-by-the-request.md), `src/onpar/k8s/`).

| Sharing scheme | What happens |
|---|---|
| Whole GPUs | Sized |
| MIG | Sized to one slice |
| Time-slicing | Replica count is cross-checked, so slots are not counted as cards |
| HAMi | Sized from the node's card list. The pod requests `nvidia.com/gpumem-percentage` |
| DRA | Refused |
| KAI Scheduler or Run:ai fractions | Refused |
| MPS | Refused |

Whole GPUs have run on a real cluster: an L40S, an L4 and four L4s in one pod. A time-sliced L40S was read correctly as one card, and no pod was placed on it. MIG and HAMi have not run on a cluster.

### What the operator writes

An `InferenceWorkload` states the model and the workload. The operator sizes it against the nodes and applies two objects (`src/onpar/k8s/reconcile.py`):

| Object | What is in it | Why |
|---|---|---|
| Deployment | the engine's native arguments, pinned to the node it was sized for, with the accelerator's own toleration | the size is only true on that node |
| | `strategy: Recreate` | a rolling update waits for a second GPU that does not exist |
| | a startup probe of 30 minutes, a readiness probe, no liveness probe | loading is slow, and a busy engine can answer late |
| | an `emptyDir` weights cache and a memory-backed `/dev/shm` | a container restart keeps the weights; tensor-parallel workers pass tensors through shared memory |
| Service | ClusterIP, same name | clients in the cluster reach the engine only when it is ready |

Nodes that are cordoned, NotReady or tainted are left out, and the status says why. The operator lowers `spec.phase` when told of a regression and never raises it.

---

## The crew

`onpar crew "<goal>"` runs four roles over the deterministic verbs ([ADR-0024](adr/0024-agents-propose-the-solver-disposes.md), `src/onpar/crew.py`). Agents propose, the solver decides.

<img src="assets/crew.svg" alt="The crew: your goal goes to four roles, profiler, scout, tuner and critic, over one append-only run log. Every fact is tagged computed, estimate, assumed or measured. The verdict never approves a cutover." width="100%">

- The profiler reads the goal, the scout sizes the catalogue, the tuner plans the engine, and the critic can block. Nothing can approve.
- Each run is an append-only `events.jsonl` (schema `onpar.crew/v1`) under `ONPAR_HOME/crew/<run-id>/`, capped at 80 events.
- A fact comes only from a tool result and carries its kind and source.
- The model brain is optional and off by default. With `--brain-endpoint` it may classify the goal and write a summary, recorded as a note.
- A measurement from `onpar measure --engine --model` is remembered for that exact stack for 30 days.
- The crew plans for the machine it runs on. It reads no captured traffic and moves none. Its verdict says unproven until `onpar prove` issues a receipt.

---

## Grader stack (highest-risk component)

Three tiers, cheapest first, escalating only when needed:

```
1. programmatic   non-empty · JSON validity and shape · tool choice and args
                  · tool-argument schema · tool call leaked as text
                  → deterministic, free, catches most regressions
2. task graders   exact match · numeric agreement · files touched by a diff
                  → cheap, no code is executed
3. pairwise judge open vs. incumbent, position-swapped, judge model disclosed
                  → expensive, subjective, LAST RESORT
```

<img src="assets/agentic-replay.svg" alt="Agentic evals: one step replayed teacher-forced with everything the incumbent saw, and a whole session replayed from the recording until the recording cannot answer." width="100%">

**Agentic steps are the unit** ([ADR-0020](adr/0020-agentic-evals-replay-the-step-not-the-prompt.md)).
A captured request inside an agent loop is replayed teacher-forced: the whole
redacted conversation, the tool schemas offered and the output format go back to
the candidate, and it is graded on the one move it makes. Tier 1 then also
covers: arguments valid against the offered JSON schema (`ToolArgsSchema`), a
tool call that arrived as text because the server's parser missed it
(`ToolLeak` — a serving-config fault, named as such), and a tool that was never
offered. Tier 3 sees tool calls rendered into both answers. Across all steps the
report adds **decision agreement** — Cohen's κ over the per-step action, with
the two asymmetric failures counted apart and a per-tool Wilson table — and the
receipt carries it. Sessions are linked structurally from message prefixes, and
the share of prompt tokens that were a re-sent prefix is handed to the planner's
prefix-reuse decision.

**Guardrails, because a wrong verdict here breaks a customer's production system:**
- Position-swap every pairwise comparison; disagreement between orderings = low confidence, flagged not averaged.
- Report judge–human agreement on a sampled subset. If we can't state it, we don't ship the verdict. The subset is produced by `prove --judge-sample` and graded blind with `onpar label`; the rate is measured from that ledger, never typed.
- Measure and disclose judge **length bias** (how often the longer answer won) beside position bias, because the swap cannot catch a verbosity preference.
- Never let tier 3 alone authorize a cutover. Shadow mode (⑥) is the real gate: the candidate is graded on freshly captured traffic before it serves any of it. (The mirrored replies themselves are not scored today; see the evidence flow below.)
- The judge model is disclosed in every report. Using a closed model to judge whether you can leave closed models is an obvious conflict; it must be visible and swappable.

### Two opt-in gates

Both are off by default, and both can only hold traffic or stop spending. Neither has met a live incumbent.

- `--require-non-inferior` (on `prove` and `migrate`, [ADR-0028](adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md)) needs `--incumbent-endpoint`. A shape must also be non-inferior to the incumbent's own re-run. It changes an advance into a hold and leaves the receipt unchanged (`prove/gate.py`).
- `onpar prove --stop-early` ([ADR-0029](adr/0029-stop-asking-early-only-to-say-no.md)) stops asking about a shape once a betting test shows it will miss the bar, at a 5% false-stop chance per shape. It never stops early to say on par, and it cannot be combined with a judge (`prove/stats.py`).

---

## Evidence flow, end to end

```
capture (3 API shapes) → redact → encrypt → distill (or distill --import) → eval set
  → prove: step replay · session replay · judge → Wilson interval · κ · receipt (v3, content-addressed, local)
  → onpar label (blind human grades the judge) → measured agreement on the receipt
  → onpar migrate: a proposal to advance, hold or roll back. A person advances; the gateway rolls back by itself
```

The ladder is shadow, canary 5%, 25%, 50%, then cut.

A whole-session replay answers tool calls from the recording. A call the recording cannot answer stops the session as a miss. It never reaches a live tool. Receipts re-verify with `onpar receipt`, and `onpar guard` says whether one still holds.

One limit of the shadow stage today. The gateway mirrors requests to the candidate and meters them, but it does not keep or score the candidate's replies. `onpar prove` and `onpar migrate` score replies collected for the captured requests. With `--gateway`, `onpar migrate` reads the stage and the health numbers from the gateway, and the gateway returns traffic to the incumbent by itself when the candidate fails ([ADR-0030](adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)). That rollback is tested against stub servers, not production.

---

## Security & privacy

- **Redaction before persistence.** PII detection runs in the gateway write path; unredacted text never touches disk. Redaction failures fail *closed* (drop the capture). Tool-call arguments are redacted too. A non-2xx upstream response is never captured.
- **Measured overhead.** +0.07 ms added at p95 against a 15 ms budget.
- **Local-first, zero telemetry default** (NFR-2). Ollama and Jan set this bar; LM Studio's opt-out default is the anti-pattern.
- **Encrypted at rest** with XChaCha20-Poly1305. Captured traffic is the most sensitive data a customer has — it's their production prompts.
- **Captured content is data, never instructions.** Traffic is untrusted by definition; a prompt in the corpus that says "ignore previous instructions" is a row in a table, not a directive. This applies to the clustering agent, the judge, and every report renderer.
- **No egress without explicit action.** Export is a command, never a background sync.
- **The job API is its own trust boundary** (below).
- Air-gap (NFR-7) is the design: everything after model download works offline. No air-gapped install has been verified.

---

## The job API

`onpar api` is how a host platform embeds the crew ([ADR-0026](adr/0026-an-authenticated-job-api-with-no-open-mode.md), `src/onpar/api.py`). Recipes are in [the embedding guide](guide/agents/30-embed.md).

- **No open mode.** It will not start without a private token file. The file holds digests only.
- **The token decides the tenant and the role** (`viewer` or `operator`). Another tenant's run is a 404.
- **Runs.** `POST /v1/runs` starts one, and `/v1/runs/{id}/events` streams it as Server-Sent Events. There are also read routes for fit, models and where.
- **Audit log.** One line per authenticated request and per failed authentication. It is not signed.
- **Nothing here moves traffic** or names a model endpoint.

What it does not do: it has no TLS and no SSO, and it binds 127.0.0.1 by default. Terminate TLS and sign people in in front of it. Tenants share one process and one OS user. It has never run behind a real proxy.

---

## Surfaces

| Surface | For | Priority |
|---|---|---|
| **CLI** (`onpar`) | primary; scriptable, CI-native, non-interactive flags on everything | P0 |
| **TUI** | planned for live loop status and cutover gates. Not built | P1 |
| **App** (`onpar ui`, `onpar desktop`) | people who would rather not use a terminal; see below | P0 |
| **Gateway console** | a traffic page the gateway serves while you migrate. Neither it nor the app draws the equivalence matrix yet | P0 for stage ④ |
| **Crew** (`onpar crew`) | a goal in a sentence | — |
| **Job API** (`onpar api`) | host platforms; see above | — |
| **Python SDK** (`onpar.sdk`) | in-process callers | — |
| **MCP server** (`onpar-mcp`) | Claude Code / Cursor analyse and recommend. Nineteen tools read or plan. Two start and stop a local model, only with `--allow-local-actions` ([ADR-0034](adr/0034-an-agent-may-start-a-local-model-if-the-operator-says-so.md)). None can move production traffic | P1 |
| **Guided start** (bare `onpar`) | asks what you want to build, then four agents plan it. In CI it prints the machine and the next commands, and never waits | P0 |

### The app

`onpar ui` serves one page on `127.0.0.1`, and `onpar desktop` puts it in a macOS window compiled on your machine from `src/onpar/shell.swift`. It starts, measures and stops one model, tries a prompt on it, and reads receipts, migration state and the gateway's health. A sentence becomes steps with commands, from a fixed table and not from a model, and each step waits for a press ([ADR-0032](adr/0032-the-desktop-app-is-a-control-room-not-a-chat-product.md)).

It is its own trust boundary. Each start makes a new token, every API call needs it, and a foreign `Host` or `Origin` is refused. It cannot bind another address. It moves no traffic. The model server it starts has no key, so any local process can use that server while it runs. It has run on Apple silicon only.

Onboarding and teaching sit beside these: `onpar doctor` reports the gateway, extension and engine and prints the next command, and `onpar learn` walks 36 lessons in five tracks on the host's own numbers.

Detail in [`40-ux.md`](40-ux.md).
