# Implementation plan

How the founding ADRs and every named capability were planned to be built. Milestones are ordered so each one **ships something usable** and each one **de-risks the next**.

**Status refreshed 2026-12-25 (1.7.0).** Each milestone now says what was built. Where the plan was overtaken, it says what replaced it. "Done when" lines are the original targets, not claims that they were met. [GA readiness](95-ga-readiness.md) lists what is unverified.

Traceability matrix at the bottom — every capability you've named maps to a milestone. Nothing is dropped.

---

## Stack

**Rust** for the datapath and weights path · **Python** for the control plane · PyO3 between them ([ADR-0007](adr/0007-tech-stack.md)). **No third-party fit dependency** — the whole stack is ours ([ADR-0008](adr/0008-build-from-scratch.md)).

## Package map

```
onpar-core/src/          RUST: sizing and runtime config
  spec.rs · licence.rs · model_ref.rs · pack.rs · error.rs
  runtime/               mod.rs (Runtime trait) · vllm · sglang · llmd

onpar-gateway/src/       RUST: the datapath
  proxy · router · control · sse · meter · host · telemetry
  capture/               mod · normalize · redact · store   (redact before write)

onpar-py/src/lib.rs      PyO3 boundary

src/onpar/               PYTHON: control plane and CLI
  hardware · hardware_catalog · catalog · fit          sizing
  engines · plan · techniques · launch · box · host    serving config
  measure · cache                                      benchmarks and weights cache
  distill/               cluster · shape · name · trajectory · importers
  prove/                 collect · graders · judge · equivalence · stats · gate
                         noise · agentic · replay · receipt · label · cost · flips
  migrate · gateway_read · guard · watch               cutover and after
  crew · api · events    agents and the job API
  k8s/                   controller · nodes · reconcile
  cli · sdk · mcp · session · learn                    surfaces
  ui · app · desktop · workbench.* · shell.swift       the app
```

The planned `weights/`, `hw/`, `catalog/`, `tune/`, `box/`, `gateway/`, `capture/` and `cutover/` folders inside `onpar-core` were not built that way. The table above is what exists.

**Why the split lands here:** capture and routing sit in Rust because they are *on* the datapath. Distill, prove and guard sit in Python because they are off it and I/O-bound. See [ADR-0007](adr/0007-tech-stack.md).

---

## The two Protocols everything hangs off

```rust
// onpar-core — ADR-0002: no engine-specific type escapes this trait
pub trait Runtime {
    fn name(&self) -> &'static str;
    fn supports(&self, hw: &Hardware, model: &ModelSpec) -> Feasibility;
    fn plan(&self, hw: &Hardware, model: &ModelSpec, wl: &Workload) -> Result<RuntimePlan>;
    fn render(&self, plan: &RuntimePlan, target: Target) -> Result<Vec<Artifact>>;  // config out
    // launching lives in src/onpar/launch.py, not on the trait
}
```
```python
# onpar (Python) — M8, the highest-risk component
class Grader(Protocol):   # src/onpar/prove/graders.py
    ...
```

If an engine-specific type ever escapes `Runtime`, portability is gone and dogfooding on Metal stops working. The Python engine adapters are in `src/onpar/engines.py`.

---

## Milestones

### M0 · Hardware + catalogue *(2 wks — restored by [ADR-0008](adr/0008-build-from-scratch.md))*
**Status:** built, in Python (`hardware.py`, `catalog.py`, `fit.py`). 28 models, 48 hardware profiles. Weights are sized at the precision the engine loads ([ADR-0031](adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md)), checked on NVIDIA L40S and L4. AMD, Intel and TPU are unverified.

Detection across Apple / NVIDIA / AMD / Intel / CPU: memory, bandwidth, device count, backend. Catalogue with geometry, quant availability, licences. Bandwidth-roofline throughput estimation, **labelled as an estimate until a benchmark replaces it**.

**Done when:** detection is correct on hardware we do not own, or reports *unsupported* rather than guessing. CI exercises the non-Apple paths.

### M1 · Weights — acquire, convert, cache *(2 wks)*
**Status:** overtaken. The Rust weights crate was built, then retired ([ADR-0010](adr/0010-retire-the-weights-crate.md)). Engines download their own weights. `launch.py` resolves the repo and `onpar cache` lists and evicts. There is no `onpar pull` and no conversion step.

Nothing downstream can run without local weights.

- Resolve `hf:org/model`, `s3://`, `oci://`, local path → canonical ref
- **Resumable** download, checksum verify, parallel shards
- **Licence gate before bytes move** — refuse or warn on Llama-style MAU caps and non-commercial terms, matching `catalog.license_ok`
- Quantize/convert once per (model, quant, format): GGUF, MLX, AWQ/GPTQ. Cache keyed by content hash, shared across boxes
- Disk budget with LRU eviction

**Done when:** `onpar pull glm-5.2 --quant q4` resumes after `^C`, verifies, and a second box reuses the cache.

### M2 · Runtimes — the Protocol and six backends *(3 wks)*
**Status:** built. Adapters for seven engines in `engines.py`; the Rust trait covers vLLM, SGLang and llm-d. `onpar run` launches local engines. vLLM and SGLang have served on NVIDIA GPUs from its command. llm-d has not.

- `Runtime` trait + `Feasibility`/`RuntimePlan`/`Endpoint` types
- CUDA: **vLLM**, **SGLang**; multi-node: **llm-d** + GAIE `InferencePool`
- Metal: **mlx**, **llama.cpp**, **Ollama**; CPU fallback
- Both `render()` (config artifact) and `launch()` (supervised process/container)
- CI import-guard: no engine-specific type escapes `runtimes/`

**Done when:** the same `RuntimePlan` produces a working endpoint on an M4 Max and on a CUDA box, with no branching above the Protocol.

### M3 · Tune — auto-tune, then *prove the tune* *(2 wks)* — **ADR-0004**
**Status:** partly built. `plan.py` and `techniques.py` choose knobs by rule, with reasons. `onpar measure` benchmarks, including `--load`. The benchmark-and-revert loop is not built.

- `solve` derives candidate knobs from hardware + workload: quantization, spec-decode method/draft length, prefix/radix caching, TP/PP, `max_model_len`, `max_num_seqs`, chunked prefill, KV dtype, memory utilization
- `bench` runs the observed workload shape against the candidate and a no-optimization baseline
- `revert` drops anything that didn't help **on this hardware**, and says so
- Every knob answers `--explain`

**Done when:** on a machine where EAGLE-3 hurts (batch past the acceptance cliff), spec-decode is disabled automatically and the log says why. That negative case is the acceptance test — a tuner that only ever adds optimizations hasn't been tested.

### M4 · Box — pack, push, run, re-profile *(3 wks)* — **ADR-0005**
**Status:** partly built. `onpar box` writes the files and prints the push commands. It does not push, benchmark or re-profile on arrival.

- `pack` → OCI artifact: manifest, weights lock, per-target bindings, `bench.json`, human README
- `push`/`pull` via any OCI registry; `cosign`-signable; air-gap mirror
- `run`: container on Linux/Windows/k8s; supervised native on macOS
- `reprofile`: on arrival, detect → compare to pack-time class → re-solve → re-bench → revert → **report what changed**
- Published, CI-tested support matrix (architecture × runtime × platform); unsupported → clear message, never a crash

**Done when:** a box packed on CUDA runs on the M4 Max, re-quantizes itself, and prints the delta. And when a box for an unsupported architecture fails with one readable sentence.

### M5 · Gateway — router, fleet, providers *(3 wks)*
**Status:** partly built, and narrowed. `onpar-gateway` splits traffic by percentage and task cluster, mirrors, meters and can fail over from candidate to incumbent. It has no LiteLLM adapters and no multi-model hosting. It is in the path only while migrating ([ADR-0015](adr/0015-in-the-path-only-while-migrating.md)).

- OpenAI-compatible proxy; `<15ms` p95 verified under load (NFR-1)
- **All major providers** via LiteLLM adapters — OpenAI, Anthropic, Google, Bedrock, Azure, +100
- **Router**: model→backend, per-cluster policy, weighted split, failover
- **Multi-model hosting**: N models on one host with a shared memory budget, on-demand load, LRU eviction of idle models, per-model URLs
- Post-cutover: hand balancing to GAIE/llm-d and get out of the datapath
- `meter`: cost + latency + tokens per route

**Done when:** three models serve concurrently from one 128 GB host under a shared budget, an idle one evicts under pressure, and a dead backend fails over without a dropped request.

### M6 · Capture *(2 wks)*
**Status:** built (`onpar-gateway/src/capture/`). Never pointed at production traffic.

- Record request/response/latency/tokens/cost/tool-calls
- **Redact before persistence, fail closed** — a redaction failure drops the capture (NFR-3)
- Encrypted at rest; zero telemetry; cost dashboard standalone-useful

### M7 · Distill *(3 wks)*
**Status:** built (`distill/`). Clustering is structural, without embeddings. There is no Inspect AI or promptfoo export.

- Cluster by task shape (embeddings + structural: system prompt, tool schema, output format, context length)
- Representative sampling; versioned, human-editable eval sets
- Export to Inspect AI / promptfoo — **your eval set is portable on day one**
- Manual cluster editing from v1; don't pretend the algorithm is right

### M8 · Prove *(6 wks)* — **the hero, and the biggest risk**
**Status:** built (`prove/`). Added since the plan: `--require-non-inferior` ([ADR-0028](adr/0028-non-inferiority-can-hold-an-advance-and-nothing-else.md)) and `--stop-early` ([ADR-0029](adr/0029-stop-asking-early-only-to-say-no.md)). Neither has met a live incumbent.

- Three-tier `Grader` stack: programmatic assertions → task graders (incl. unit-test execution for codegen) → position-swapped pairwise judge
- Equivalence matrix, traffic-weighted, with confidence intervals
- Regret analysis: cluster and *name* the failure modes; recommend hybrid policy
- Publish judge–human agreement on a sampled subset; a cell with no confidence shows `?`
- Shareable exported report
- Agentic: every step replayed teacher-forced with the captured conversation and tool schemas; schema-validated arguments; tool-leak detection; Cohen's κ decision agreement; whole-session replay from the recording ([ADR-0020](adr/0020-agentic-evals-replay-the-step-not-the-prompt.md)) — *shipped*
- The agreement subset is produced by `prove --judge-sample` and graded blind by `onpar label` — *shipped*

**Longest milestone, deliberately.** Budget more time for grader calibration than for code.

### M9 · Cutover *(4 wks)*
**Status:** built (`prove/gate.py`, `migrate.py`, the gateway's `control.rs`), without the TUI cockpit. The gateway rolls back by itself on errors or latency, not on an eval regression ([ADR-0030](adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)). No real cutover has been run.

Shadow → quality-gated canary → cut, auto-rollback `<10s` on **eval** regression, hybrid per-cluster routing, TUI cockpit.

### M10 · Guard *(3 wks)*
**Status:** partly built. `guard.py` says when a receipt stops holding. `watch.py` stages new models. A person re-runs `prove`.

Release watcher → auto re-prove on your set → promotion proposal with cost/quality delta. Also catches regressions from your own prompt changes.

### ‖ Surfaces *(continuous, not a phase)*
**Status:** CLI, Python SDK, `onpar-mcp`, since 1.6.0 `onpar crew` and `onpar api`, and since 1.7.0 the app (`onpar ui`, and `onpar desktop` on macOS). No TUI and no TypeScript SDK.

CLI from day one · TUI at M3 · web console at M8 (the matrix needs pixels) · MCP server at M4 · Python + TypeScript SDKs at M5.

MCP stays **read/plan-heavy, write-light**: `cutover_advance` and `deploy_apply` are not tools. An agent recommends; a human pushes the button.

---

## Build order, and why

```
M1 weights ─→ M2 runtimes ─→ M3 tune ─→ M4 box ──────────────┐
                                 │                            ├─→ demo: "any model, any hardware, one command"
                    M5 gateway ──┴─→ M6 capture ─→ M7 distill ─→ M8 PROVE ─→ M9 cutover ─→ M10 guard
```

**M1–M4 first** delivers "inference in a box" as a standalone product — hardware scan, model suggestion, weights, optimization, portable artifact, endpoint URL. It is demoable, shareable, and useful to someone who never intends to run the migration.

**M5–M8** is the migration, and M8 is where the company is won or lost.

Two independently useful products, one shared spine. If M8's graders can't produce verdicts people trust, **stop and fix them** — M1–M5 still stand on their own, and shipping M9 on bad graders actively harms users.

---

## Risk gates

| Gate | Before proceeding to | Test |
|---|---|---|
| Auto-tune never makes things worse | M4 | The disable-spec-decode negative case passes |
| Box runs where it wasn't packed | M5 | CUDA-packed box re-solves and runs on Metal |
| Gateway overhead within budget | M6 | p95 `<15ms` under sustained load |
| Redaction fails closed | M7 | Fault injection: no unredacted byte reaches disk |
| **Graders agree with humans** | **M9** | **Published agreement rate on a sampled subset** |

The last gate is the one that matters. Everything downstream of it moves production traffic.

---

## Traceability — every capability you named

The milestone column is the plan. The status lines above say what was built.

| Capability | Milestone |
|---|---|
| Download model weights | M1 |
| Optimizations abstracted from the user | M3 · ADR-0004 |
| vLLM · SGLang · llm-d | M2 |
| Speculative decoding (EAGLE-3 / P-EAGLE / mlx) | M3 |
| Scan hardware, suggest what fits | M0 |
| Deploy seamlessly, zero-config | M3 + M4 |
| Inference in a box, portable | M4 · ADR-0005 |
| Agentic proactive suggestions | M4 re-profile · MCP · M10 |
| Endpoint URLs | M4 + M5 |
| Router capability | M5 |
| Multi-model hosting | M5 |
| Acts as a gateway | M5 |
| Connect to all major providers | M5 |
| Kubernetes | M2 (llm-d/KServe) + M4 |
| Eval suite | M7 + M8 |
| Load balancing across models | M5, then GAIE post-cutover |
| Custom router | M5 + M9 hybrid policy |
| Best-in-class UX / web interface | ‖ surfaces, console at M8 |
| Self-service / kiosk | CLI `onpar switch` from M4 |
| SDK support | ‖ M5 |
| Suggestions on what LLM fits | M0 · + M8 evidence |
| Suggestions on what optimizations to apply | M3 |
| Eval set to validate | M7 + M8 |
| Multiple hardware infra | M2 + M4 support matrix |
| Customizable / guided | `--set` overrides, `--ask`, `--explain` throughout |

---

## Estimate

The original estimate, kept as written.

~33 engineering weeks to M10 for one focused engineer; **M0–M4 is ~10 weeks** and is the first thing worth showing anyone.

Treat M8 as elastic. It is the only milestone where "done" is a judgement about trustworthiness rather than a passing test, and the only one where shipping early does damage.
