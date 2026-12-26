# onpar — field guide

The depth behind the [README](../README.md). Read the README for what onpar
does. Read this for how each stage decides, and why it refuses more than it
reports.

<img src="assets/loop-animated.svg" alt="The seven stages, observe, distill, fit, prove, deploy, cut over and guard, each with its figure from one recorded run on an M4 Max. The proof cleared 20% of the traffic to move, and none was moved." width="100%">

---

## Contents

- [The gap it fills](#the-gap-it-fills)
- [Sizing: the four ways it goes wrong](#sizing-the-four-ways-it-goes-wrong)
- [Learn, and ask in English](#learn-and-ask-in-english)
- [The planner's forks](#the-planners-forks)
- [The eval suite](#the-eval-suite)
- [Agentic workloads in depth](#agentic-workloads-in-depth)
- [The request path and the control loop](#the-request-path-and-the-control-loop)
- [Receipts and briefs](#receipts-and-briefs)
- [Resume](#resume)
- [One artifact, three machines](#one-artifact-three-machines)
- [Architecture](#architecture)
- [Verification in depth](#verification-in-depth)

---

## The gap it fills

Every layer of the inference stack has a good incumbent. The gap is the seam
between them: nobody proves an open model is good enough for *your* traffic and
then moves you across with a rollback button.

<img src="assets/landscape-2026.svg" alt="Coverage matrix from the 31 Oct 2026 scan: five adjacent products and onpar across capture, session replay, statistical verdict, hardware sizing, native serving config and a gated cutover. Two of the five cover one stage each, three cover none." width="100%">

The sources are in the [landscape](10-landscape.md).

Two questions stop a migration. **Will it run on our hardware?** Between "the
weights are on Hugging Face" and "it is serving" sits KV-cache arithmetic that
goes wrong four ways, seven engines with incompatible flag dialects, and
precision that means something different on MLX than on vLLM. vLLM does not
quantise when it loads, so the published 16 bits are what you pay for
([ADR-0031](adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md)). **Is it good enough for our
traffic?** The model that tops a leaderboard may fail your extraction schema,
and the one ranked fortieth may be perfect at your four tasks.

Why the hardware question is a memory question, not a compute one:

<img src="assets/edu-silicon.svg" alt="An H100 die with 132 SM squares, one lit, fed by a memory bus carrying all 32.8 GB of weights for every token; the arithmetic beside it — 65.6 GFLOP per token, 2.00 FLOP per byte read against the 295 the chip needs to break even; and a memory budget showing 18 concurrent sequences fitting in 72.0 GiB with 1.51 GiB spare while a 19th goes 0.49 GiB over and is refused" width="100%">

## Sizing: the four ways it goes wrong

This is the arithmetic `onpar fit` exists to get right. The first three errors
are common in published fit calculators. The fourth arrived with the 2026 model
generations.

<img src="assets/sizing-four-ways.svg" alt="Four ways sizing goes wrong. Mixture-of-experts sizing on active instead of total parameters understates weights ninefold, the direction that says a model fits when it does not. Counting attention heads instead of key-value heads overstates the cache fourfold. The grouped-query formula on a multi-head latent attention model overstates it sixty-fourfold. Charging every layer of a hybrid attention model for the whole context overstates it almost fourfold." width="100%">

- **MoE** sizes on *total* parameters. Kimi K3 activates 50B of 2.8T per
  token, so people assume it needs 50B resident. All 2.8T must be. Sparsity
  cuts compute, not memory. This is the dangerous direction: it says a model
  fits when it does not.
- **GQA** uses `kv_heads`, not attention heads. Getting it wrong is up to an
  8x overestimate. The model fits and the naive tool says it does not.
- **MLA** (DeepSeek family) stores one compressed latent, not per-head K/V.
  The GQA formula overestimates KV by ~64x. Any catalogue entry with
  `kv_scheme: mla` must set `kv_lora_rank`, and a test enforces it.
- **Hybrid attention** (Qwen3.5 and later, Gemma 4, gpt-oss) keeps a cache
  that grows with context in only some layers. Qwen3.5 has full attention in
  1 layer of 4; Gemma 4 31B in 10 of 60, with a 1024-token window in the
  rest. Charging every layer for the whole context overestimates KV by 4x and
  more. The catalogue reads the layout from the config's `layer_types`
  ([ADR-0025](adr/0025-kv-grows-only-in-full-attention-layers.md)).

`onpar fit --explain <model-id>` prints the derivation for any row. Hardware
constants such as bandwidth efficiency and overhead fraction are calibration
knobs, not truths. Throughput is a roofline estimate, not measured.

## Learn, and ask in English

```bash
onpar learn                 # list the five tracks
onpar learn basics          # 7 lessons: weights, KV, bandwidth, quantisation, MoE, Wilson
onpar learn basics 3        # one lesson by number
onpar learn intermediate    # 8 lessons: GQA, MLA, concurrency, prefix caching, speculative decoding
onpar learn hardware        # 7 lessons: memory, bandwidth, box sizes, TPU, q4 vs q8, CPU-only
onpar learn serving         # 7 lessons: engines, the planner's pick, settings and forks, native config
onpar learn hosting         # 7 lessons: rented, box, Kubernetes, cost range, gateway, redaction, cutover
```

Every figure comes from the same solver that powers `onpar fit`. A lesson on
a 128 GB Mac and one on a 24 GB GPU show different arithmetic and reach
different conclusions. The curriculum has no fixed values.

Run `onpar` with no arguments. It names the machine, asks what you want to build, and four
agents plan it. Nothing starts or downloads until you choose it. In a script or a CI step it
never prompts: it prints the machine and the next commands, and exits 0.

<img src="assets/conversation.svg" alt="A replay of a recorded onpar session. It names the computer, asks what you want to build, and the answer is a chat assistant. The Profiler, Scout, Tuner and Critic each report one line, the Critic says the result is not proven, and it asks what to do next." width="100%">

The lines come from [a recorded session](guide/_runs/start-interactive.txt).

## The planner's forks

A stack tuned for throughput and one tuned for tail latency are configured in
opposite directions on almost every knob. Both are "running vLLM". The planner
sets thirteen knobs and attaches the sentence that produced each one.

<img src="assets/autotune.svg" alt="The thirteen knobs the planner sets per engine, with the three forks: prefix sharing picks the engine, concurrency decides speculative decoding, latency budget decides chunked prefill." width="100%">

1. **Prefix sharing picks the engine.** When many requests share a long
   prefix, SGLang's RadixAttention reuses that prefix's KV across requests.
   Above a measured prefix share of 0.55 the planner prefers it. Below that,
   vLLM's PagedAttention is the better-supported default.
2. **Concurrency decides speculative decoding.** Drafting bets that spare
   compute exists. At high batch there is none, and the verify step competes
   with real tokens. The planner turns it off above 16 concurrent sequences.
3. **The latency budget decides scheduling.** Chunked prefill splits a long
   prompt so it cannot monopolise a step. It costs a little throughput and
   protects time-to-first-token. Batch work wants the opposite.

If the roofline says a requirement is unreachable on the hardware, the plan
says so in its warnings instead of shipping flags that look authoritative.

## The eval suite

Evals decide whether you move at all, so they are built to disappoint you
honestly.

- **Your traffic, not a benchmark.** Eval items are distilled from captured
  requests and clustered into task shapes. A model that is excellent at one
  task and useless at another is never averaged into "fine".
- **Confidence intervals, never bare scores.** Wilson intervals throughout.
  A task is proven only when its whole interval clears the bar, so a small
  sample cannot promote itself by getting lucky. At a perfect score you need
  35 flawless items to clear 90%, however clean 12 looks.
- **`?` beats a fabricated number.** Too little evidence prints `?`.
- **The judge is disclosed and measured.** Position bias (swap the answers,
  see if the verdict follows the slot), length bias (did the longer answer win
  more often than a coin flip, over enough decisions to say), and calibration
  against the deterministic graders are computed from the run itself. The
  human-agreement rate comes from `onpar label`, a blind A/B over the exact
  comparisons the judge saw, rather than a typed-in flag.
- **Failures are cached as failures.** An item that failed is an item to
  retry, never a cached success.
- **A judge alone never promotes.** Nothing authorises a cutover except shadow
  mode against live traffic.

## Agentic workloads in depth

An agent loop sends one request per step, each a strict extension of the
last, most of them tool calls. onpar replays each captured step with
everything the incumbent saw (system prompt, prior turns, tool results, tool
schemas, output format) and grades the one move the candidate makes. That is
teacher-forced per-step evaluation, and the only honest replay for a tool that
does not run your tools ([ADR-0020](adr/0020-agentic-evals-replay-the-step-not-the-prompt.md)).

<img src="assets/agentic-replay.svg" alt="Agentic evals: the step is the unit. A captured step replayed teacher-forced, and a whole session replayed from the recording, stopping at the first call the recording cannot answer." width="100%">

- **Decision agreement is chance-corrected.** Cohen's κ over the per-step
  action (a tool, or `respond`), because raw agreement flatters a workload
  where one action dominates. Writing prose where the incumbent refunded and
  refunding where the incumbent asked a question are counted apart.
- **Arguments are validated against the schema the request offered.** Wrong
  type, missing required field, value outside the enum, an undeclared key,
  arguments that are not JSON, a tool never offered. All deterministic, all
  before any judge is consulted.
- **Sessions are recovered structurally.** `onpar distill` links steps whose
  messages are prefixes of one another, reports how agentic the corpus is, and
  measures the share of prompt tokens that were a re-sent prefix. That number
  goes straight to the planner (`onpar build --prefix-sharing 0.49`), so prefix
  caching is sized from your traffic, not a guess.
- **The serving config knows the model calls tools.** With the wrong parser an
  engine returns the tool call as plain text, and the suite flags it as
  `tool-leak`. `onpar build --tool-calling` emits the parser the model family
  needs, every flag cited to current docs. A family it cannot cite is reported
  as unsupported rather than guessed.
- **Traces you already have.** `onpar distill --import traces.jsonl` reads a
  Langfuse generations export, plain OpenAI request/response pairs, or
  Anthropic-shaped records. It redacts on the way in with the compiled
  extension and refuses without it unless you pass `--unredacted`. Kitaru's
  export format could not be verified, so it is not claimed.
- **Whole sessions, replayed from the recording.** `onpar prove
  --replay-sessions` keeps the candidate's own turns and answers its tool calls
  with the results the incumbent received. The moment it calls something the
  recording cannot answer, the session stops. A miss is a stop, never a live
  tool call.
- **What it does not do:** execute your tools. A candidate that reaches the
  same outcome by a different route reads as diverged, and the report says so
  rather than claiming "task success".

## The request path and the control loop

<img src="assets/e2e.svg" alt="Who answers at each stage: the paid model in shadow, then the open model for 5, 25, 50 and 100 percent. A person approves each step up. The gateway goes back to shadow by itself on errors or latency, not on a drop in quality." width="100%">

The gateway is in the request path only while a migration is in flight
([ADR-0015](adr/0015-in-the-path-only-while-migrating.md)). It returns traffic to
the incumbent by itself when the candidate fails or slows badly
([ADR-0030](adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md)).
Redaction runs
inside the write path, so no code path appends a record that skipped it, and a
redaction failure drops the capture. Export is an explicit command, never a
background sync.

## Receipts and briefs

A receipt goes stale on its own terms. `onpar guard` voids it when the model
fingerprint changes behind its name, or when traffic drifts into shapes that
were never scored. `onpar brief` renders it for someone deciding:

<img src="assets/brief-anatomy.svg" alt="The five blocks of a migration briefing, in the order they are read: what must stay on the incumbent model, what is not proven either way, what is safe to move, what it saves, and the receipt's own JSON so the page need not be trusted. The order is the argument — a document built to persuade would put the good news first." width="100%">

The order is the argument. A document built to persuade would put the good
news first.

<img src="assets/money-range.svg" alt="Money: the same migration costed at 4,000, 400 and 40 captured requests. The $2,847 and $317 rates never change, but the dollar range widens as the sample shrinks." width="100%">

## Resume

A killed run should not be bought twice.

<img src="assets/resume-ledger.svg" alt="Three bars comparing a killed collection run. The first run reaches 380 of 400 replies before being killed. Without --resume, a second run buys all 400 again. With --resume, it buys only the missing 20. A failure is never cached, because an item that failed is an item to retry." width="100%">

`--resume` re-buys only what is missing. A failure is never cached.

## One artifact, three machines

`onpar box` solves each machine class when it builds the box. Solving again on
a machine that differs is a rule in the Rust core that no command calls yet, so
today that is a step you run.

<img src="assets/in-a-box.svg" alt="One box for Qwen3 30B-A3B with a folder per kind of machine: AMD MI300X gets vLLM at 16 bits, Apple M4 Max gets MLX at 8 bits, and NVIDIA H100 80 GB is left out because the model does not fit" width="100%">

Full acceptance criteria and risk gates are in the
[implementation plan](80-implementation-plan.md).

## Architecture

**Rust** for the datapath: no GC pauses against a p95 budget, and explicit
accounting for GB-scale fleet memory. The budget is 15 ms added p95 (NFR-1).
The measured figure is +0.07 ms with capture on, and the test that measures it
also proves it detects 25 ms of injected delay, because a latency check that
passes by measuring nothing is the most comfortable green there is. **Python**
for the control plane, where the ML ecosystem lives. Reasoning and rejected
alternatives are in [ADR-0007](adr/0007-tech-stack.md). The full split is in
[30 — Architecture](30-architecture.md).

## Verification in depth

```bash
cargo test --all && cargo clippy --all-targets -- -D warnings
uv run --with pytest --with pyyaml --python 3.13 pytest -q
```

- **Skips are explained, not hidden.** Some Python tests skip on a bare
  machine. Some need the compiled extension (`maturin develop` in `onpar-py/`
  turns them on). Two ask vLLM and SGLang for their own flags, which needs
  those engines installed; CI runs those inside the engines' published images.
  The rest are the mutation harness reporting that a module declares no
  numeric constant to perturb.
- **Every `demo()` is run by a separate test.** The harness used to skip when
  a demo failed, which is how two of them sat broken behind a green tick.
- **The Rust core cannot panic on a sizing bug.** `unwrap`, `expect`, `panic!`
  and slice-indexing are denied at the lint level. Sizing arithmetic saturates,
  so an overflowed requirement reads as "too big" and refuses rather than
  wrapping to a small number and appearing to fit.
- **Gateway tests run over real TCP against a real upstream.** A test that
  calls the handler directly passes even when the response is buffered.
- **Published numbers are pinned.** The fit transcript, throughput figures,
  test counts, engine count and the saving example in the README are each
  recomputed by a test, so a page and the code cannot drift apart in silence.
