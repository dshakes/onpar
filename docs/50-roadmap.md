# Roadmap

Sequenced so each phase ships something **independently useful** — no phase is scaffolding for a later phase.

---

## Phase 0 — `onpar fit` (weeks 1–3) ← *shipped*

> **Phase markers, refreshed 2026-12-24 (1.6.0).** Every phase below has shipping
> commands. Parts of some phases were not built, and each is marked. No phase has
> been checked on production traffic, a datacenter GPU or a real cluster.
> [GA readiness](95-ga-readiness.md) is the status page. onpar is a beta.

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

**Ships:** the equivalence matrix, regret analysis and the local workbench (`onpar ui`).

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

- Shadow mode: mirror + score + serve nothing
- Quality-gated canary with auto-rollback on **eval** regression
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

`onpar-mcp` (eleven read-only tools), the bare-`onpar` conversation and the docs-site curriculum with its interactive memory lab were built alongside, not after. The CLI is P0 from Phase 0. `onpar crew` and `onpar api` arrived in 1.6.0.

---

## Next, ranked by what is still missing

Candidates, not commitments. None is done.

1. **A real end-to-end run on live traffic**, with the capture log inspected for readable prompt text.
2. **Real hardware and a real cluster.** Serve generated configs on a datacenter GPU. Run the operator where pods schedule. Check KV sizing on vLLM, SGLang and MLX.
3. **The gates against a live incumbent**, including the noise floor and `measure --load` against a real engine.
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
