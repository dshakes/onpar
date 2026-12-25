# Competitive landscape

**Dated 23 Dec 2026.** The 23 Dec pass added rightmodeler, llmfit, the agentic operators in section 6 and LM Studio's current feature list, from the linked pages. It did not re-check anything else. In the rest of the page, stars, release tags and release dates come from the GitHub API on that day, and ownership changes were checked at the acquirer's or the project's own page. Pricing, feature notes, the coverage matrix and the agentic-era section are from the 31 Oct 2026 scan and were not re-checked. Pricing is from the vendor page where one exists, otherwise a third-party tracker (marked 3P). onpar itself: v1.7.0; 1 star on 25 Dec.

**The finding:** none of the five products in the matrix covers more than one of its six capabilities, and three cover none. The nearest on proof, [rightmodeler](https://github.com/rightmodeler/rightmodeler), is newer than the matrix. It replays recorded steps and can abstain, but it sizes no hardware and moves no traffic. No product on this page ships the whole path from your traffic to a statistical verdict to a rollback.

<img src="assets/landscape-2026.svg" alt="Coverage matrix for the five closest products and onpar across six capabilities: capture proxy, session replay with recorded tool results, statistical verdict, hardware sizing, native serving config, and a cutover gate with rollback. Coverage from the 31 Oct 2026 scan, stars from 16 Dec 2026." width="100%">

---

## Ranked: closest to onpar's thesis

| # | Product | Overlap | What it lacks |
|---|---|---|---|
| 1 | [rightmodeler](https://github.com/rightmodeler/rightmodeler) | Step replay, model swap, judge, abstention, draft PR | Hardware sizing, serving config, shadow, canary, rollback |
| 2 | [Kitaru](https://github.com/zenml-io/kitaru) (ZenML) | Replay, model swap, regression cohorts | Sizing, self-host serving config, Wilson intervals, receipt, redaction proxy. Needs an SDK wrap or a trace platform |
| 3 | [Langfuse](https://github.com/langfuse/langfuse) (ClickHouse) | Experiments on production traces, CI gate, OSS | Capture proxy, statistics, hardware, cutover |
| 4 | Braintrust | Trace to eval to playground swap | Closed, hosted, per-score billing |
| 5 | [promptfoo](https://github.com/promptfoo/promptfoo) | CLI, local providers, OSS | Output-level only, no capture, OpenAI-owned |
| 6 | [LiteLLM](https://github.com/BerriAI/litellm) | The proxy already in place. Could add shadow | Zero quality judgement |

[rightmodeler](https://github.com/rightmodeler/rightmodeler) (MIT, last push 14 Dec) is the closest to `onpar prove`. It replays each recorded step on cheaper catalogue models and runs no tools. It can answer abstain or inconclusive. It opens a draft PR that changes only model identifiers, and it cannot merge. It has local stages that need no key, a cost cap (`--max-cost-usd`), checkpoint resume, a daily drift check and no telemetry. It is ahead of onpar in two places: it requires the judge to come from a different vendor than the models it grades, and the change arrives as a PR in your repo. It does not size hardware, emit serving config, shadow, canary or roll back. onpar does those, and its receipt is content-addressed.

Kitaru (337 stars, Apache-2.0, Python v0.31.0 and TypeScript v0.11.0 on 15 Dec) is the one to watch. It replays recorded sessions with tool results answered from the recording, swaps the model, and treats cohorts as regression gates. It can fail on a miss with `on_miss="fail"`. It [imports Langfuse, LangSmith, Braintrust, Logfire, Phoenix and MLflow traces](https://docs.zenml.io/kitaru). Cloud starts at [$39/mo (3P)](https://www.zenml.io/blog/opik-vs-langfuse). We could not verify Kitaru's hosted pricing page.

---

## 1. Gateways

| Product | Stars | Latest release | Pricing | Has, onpar lacks | Explicitly not |
|---|---|---|---|---|---|
| [LiteLLM](https://github.com/BerriAI/litellm) | 65.1k | v1.113.5, 15 Dec | MIT + annual Enterprise licence; 3P [$250/mo to $30k/yr](https://www.truefoundry.com/blog/litellm-pricing-guide) | 140+ providers, budgets, SSO/SCIM, [Lens agent tracing (Oct 2026)](https://www.litellm.ai/about) | No quality judgement, no sizing, no cutover gate |
| [Portkey](https://github.com/portkey-ai/gateway) | 13.5k | v1.15.2, 12 Jan (none since) | [Basic enterprise gateway free since 19 Feb 2026](https://atlan.com/know/litellm-vs-portkey-vs-bedrock-gateway/). [Acquired by Palo Alto Networks, completed 29 May 2026](https://www.paloaltonetworks.com/blog/ai-security/securing-and-governing-ai-agents-at-scale-through-a-unified-ai-gateway/) | 50+ guardrails, pricing DB for 2,300 models | Same as LiteLLM. Now a security vendor's product |
| [Helicone](https://github.com/Helicone/helicone) | 6.3k | Aug 2025 (repo pushed 15 Dec) | 3P Free / $79 / $799; [acquired by Mintlify 3 Mar 2026, in maintenance mode](https://www.mintlify.com/blog/mintlify-acquires-helicone) | Observability + gateway | Maintenance only: fixes and new models, by Mintlify's own account |
| [Kong AI Gateway 2.2](https://www.prnewswire.com/news-releases/kong-ai-gateway-expands-with-new-capabilities-bringing-enterprise-governance-to-the-agentic-ai-era-302894215.html) | 44.5k (Kong/kong) | AI Gateway 2.2 GA 30 Sep; Kong 3.9.5, 19 Nov | 3P [~$105/mo/service + $34/M req](https://vantaige.io/ai-tool/kong-ai-gateway) | MCP server bundling, A2A, identity-aware policy | Bills per request, so agent loops burn quota |
| [Bifrost](https://github.com/maximhq/bifrost) | 10.5k | ent-v2.9.1-base, 11 Dec | Apache-2.0 + Enterprise, 14-day trial | Under 100µs overhead, MCP/agent gateway | Same as LiteLLM |

All five assume the model is already chosen. None sizes hardware, emits a statistical verdict, or generates serving config.

## 2. Eval and observability

| Product | Stars | Latest | Pricing | Has, onpar lacks | Not |
|---|---|---|---|---|---|
| [promptfoo](https://github.com/promptfoo/promptfoo) | 28.5k | 0.128.0, 13 Dec | Free OSS; enterprise quote. [Agreed to be acquired by OpenAI, announced 9 Mar 2026](https://www.promptfoo.dev/blog/promptfoo-joining-openai/); the repo README now says it is part of OpenAI and stays MIT. No closing date found | Red-team, 60+ providers, CLI | [Output-level only](https://www.braintrust.dev/articles/braintrust-vs-promptfoo). OpenAI-owned neutrality question |
| Braintrust | closed | n/a | Free / [Pro $249/mo, bills per GB and per score](https://www.voiceflow.com/blog/what-is-braintrust); $80M Series B Feb 2026 | Trace to dataset to experiment, playground model swap | No tool-history replay. Hosted. Self-host is enterprise only |
| [Langfuse](https://github.com/langfuse/langfuse) | 38.7k | v4.99.0, 15 Dec | [Hobby free / Core $29 / Pro $199 / Ent $2,499](https://costbench.com/software/ai-observability/langfuse/). [Acquired by ClickHouse 16 Jan 2026, core stays MIT](https://langfuse.com/handbook/chapters/story) | [Experiments on sampled production traces (Apr 2026), CI action](https://langfuse.com/changelog/2026-04-13-experiments-rebuild) | No capture proxy, no stats verdict, no hardware |
| [Arize Phoenix](https://github.com/Arize-ai/phoenix) | 12.7k | client v3.6.0, 30 Oct (not re-checked; the repo tags each package separately) | ELv2 free; AX Free / $50. [Arize acquired by Dynatrace, completion announced 1 Oct 2026; Phoenix stays open source](https://www.dynatrace.com/news/blog/dynatrace-completes-acquisition-of-arize/) | [ToolSelection, ToolInvocation, ToolResponseHandling evaluators](https://pypi.org/project/arize-phoenix-evals/) | Observability-first |
| [DeepEval](https://github.com/confident-ai/deepeval) | 20.3k | 4.2.4, 22 Sep | Confident AI [Free / $200 / $2,000](https://costbench.com/software/ai-evaluation/deepeval/) | 6 agent metrics incl. tool and argument correctness | Python only, judge-token cost |
| [Inspect AI](https://github.com/UKGovernmentBEIS/inspect_ai) | 3.5k | 0.3.298, 16 Dec | MIT | Sandboxed react agents; [inspect-swe runs claude_code in a sandbox](https://benchmarkingagents.com/inspect-uk-aisi/) | A benchmark harness, not your traffic |
| OpenAI Evals | 19.9k repo, last push Apr 2026 | none | [Hosted evals listed for shutdown on 30 Nov 2026, now under past deprecations. OpenAI points to promptfoo](https://developers.openai.com/api/docs/deprecations). We did not test the endpoint | | Dead |

Ownership moved under most of this table in 2026. Langfuse, Phoenix and promptfoo now belong to a database vendor, an observability vendor and a model vendor. Cisco [completed its acquisition of Galileo on 22 May 2026](https://blogs.cisco.com/news/cisco-announces-the-intent-to-acquire-galileo). Among the gateways, Portkey went to Palo Alto Networks and Helicone to Mintlify. None of the acquirers ships a migration proof.

## 3. Routing

Routers choose per prompt among hosted models. None proves that one open model matches your traffic, and none handles self-hosting. The category is consolidating, not a threat.

- [Not Diamond](https://github.com/Not-Diamond/notdiamond-python): repo archived Dec 2025. [Pivoted to a coding-agent router, waitlist](https://bito.ai/blog/best-ai-model-routers-for-coding-agents-in-2026/).
- Martian: active, [$20 per 5k requests (3P)](https://paritylayer.com/blog/best-llm-routers-2026).
- [RouteLLM](https://github.com/lm-sys/RouteLLM): 5.8k stars, last push Aug 2024.
- [OpenRouter Auto](https://openrouter.ai/openrouter/auto): ranks by community spend over 7 days, no router fee. [5.5% credit fee, not on the Free tier](https://openrouter.ai/pricing).
- Unify: the `unifyai/unify` repo no longer resolves (404 on 16 Dec). [Site is now a continual-learning lab](https://www.clawrouters.com/blog/best-ai-model-router-free-2026).

## 4. Local inference: what 2026 shipped

onpar emits native config for seven engines. Here is where each stands. Versions and stars are from 16 Dec; the feature notes are from the 31 Oct scan.

- [vLLM](https://github.com/vllm-project/vllm/releases/tag/v0.32.0): 98.9k stars, v0.35.0 on 8 Dec. As of v0.32.0: generic `--tool-call-parser hf` reads the checkpoint's response template. NVFP4 KV cache. A `prompt_tokens_cached_by_source` metric. An [Anthropic `/v1/messages` endpoint](https://github.com/vllm-project/vllm/pull/22627). Fast Start weight caching since v0.30. `--tool-strict-level` since 0.31.
- [SGLang](https://github.com/sgl-project/sglang): 39.9k, v1.0.0 on 4 Dec. [Rust prefix-cache core by default, prefill/decode role switch, Decisions API](https://www.sglang.io/). RadixArk startup in Jan 2026.
- [llm-d](https://newsroom.ibm.com/2026-10-20-llm-d-1-0-advances-open,-cost-efficient-ai-inference-for-production-scale): 5.5k, v1.0.0 on 20 Oct, v1.1.0 on 7 Dec. [CNCF Sandbox since 12 Mar 2026](https://www.cncf.io/projects/llm-d/), which is the entry tier. Multi-tenant QoS, session-aware routing, v1 config API. The [Gateway API Inference Extension](https://github.com/kubernetes-sigs/gateway-api-inference-extension) it builds on is GA (v1.6.2, 17 Sep), and its endpoint picker has moved into the llm-d repos.
- [Ollama](https://github.com/ollama/ollama): 190k, v0.40.22 on 5 Dec. Cloud [Pro $20 / Max $100 / Team $500, pay-as-you-go since 26 Oct, peak-hour pricing](https://ollamatps.com/pricing/).
- [llama.cpp](https://github.com/ggml-org/llama.cpp): 139k, v1.2.0 on 16 Dec. [Serves Anthropic `/v1/messages`](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md).
- **Desktop and packaging:** LM Studio has its own entry below, with [`lms`](https://github.com/lmstudio-ai/lms) at 5.5k stars. [Ramalama](https://github.com/containers/ramalama) 3.1k, v0.26.0. [Docker Model Runner](https://github.com/docker/model-runner) 670 stars, v1.2.10. [Lemonade](https://github.com/lemonade-sdk/lemonade) 6.5k, v2026.50.10, OpenAI + Anthropic + Ollama APIs, AMD NPU.

### LM Studio

LM Studio is more than a desktop model browser, as of 23 Dec:

- [llama.cpp on Mac, Windows and Linux, and MLX on Apple silicon](https://lmstudio.ai/docs/app).
- [A headless daemon, parallel requests with continuous batching, a stateful `/v1/chat` and permission keys](https://lmstudio.ai/blog/0.4.0) (0.4.0, Jan 2026).
- [Speculative decoding](https://lmstudio.ai/docs/app/advanced/speculative-decoding) with a draft model, and [multi-GPU allocation controls](https://lmstudio.ai/blog/lmstudio-v0.3.14).
- [Bionic](https://lmstudio.ai/blog/introducing-lm-studio-bionic), an agent for code and documents with sandboxed projects, checkpoints and remote control (Jul 2026).
- [Free, with Bionic+ at $20 and Pro at $100 a month](https://lmstudio.ai/pricing). Its [enterprise page](https://lmstudio.ai/enterprise) lists team organisations, SSO and SOC 2 Type 2, which is the vendor's claim.

It is far better than onpar at chat, model browsing and running a model on a desktop, and onpar does not compete there. Its app starts and measures a model and has a test bench, not a chat ([ADR-0032](adr/0032-the-desktop-app-is-a-control-room-not-a-chat-product.md)). The pages read on 23 Dec show no proof against your incumbent on your own traffic, no statistical gate, no shadow or canary and no fleet sizing. Those are what onpar is for.

## 5. Fit calculators

[canirun.ai](https://www.canirun.ai/), [apxml](https://apxml.com/tools/vram-calculator), [vram.asmirnov](https://vram.asmirnov.xyz/), [HF accelerate estimate-memory](https://github.com/huggingface/accelerate/blob/main/docs/source/usage_guides/model_size_estimator.md), [kvanta](https://github.com/vaclcer/kvanta).

What they get wrong:

- **MoE sized on active params.** [Qwen3-Coder-480B needs about 270 GB at Q4, not 35B worth](https://localaimaster.com/tools/vram-calculator).
- **KV from attention heads, not `kv_heads`.** [4 to 8x over](https://flaviocopes.com/tools/llm-vram/).
- **No MLA.**
- **Pre-quantized MXFP4 gpt-oss.**
- **No runtime overhead.** [accelerate reports 64 GB for Llama-3.1-70B against about 140 GB real](https://github.com/huggingface/accelerate/issues/3379).

None of these calculators picks a runtime or emits config. `onpar fit` already handles MoE totals, GQA `kv_heads` and MLA `kv_lora_rank`. The gap there is distribution, not correctness.

[llmfit](https://github.com/AlexsJones/llmfit) is a different class of tool (MIT, v1.1.27 on 21 Dec, 41,881 stars on 23 Dec). It has a terminal UI, a CLI, a web dashboard and a REST API. It detects NVIDIA, AMD, Intel and Apple hardware, handles MoE and dynamic quantization, plans for hardware you do not have and sizes concurrency and agent turns. It benchmarks locally, shares community results by pull request, and shows each estimate's inputs with a command to check it. It works with Ollama, llama.cpp, MLX, Docker Model Runner and LM Studio. Its Kubernetes and Ray cluster mode is a preview that launches nothing. It does not test your traffic or migrate it.

For "what runs on this box", llmfit is ahead of onpar on interfaces and shared benchmark data. `onpar fit` alone is not a reason to choose onpar. The reason is what follows it: `plan`, `prove` and a gated cutover.

---

## 6. Agentic operators and tuners

These tools choose or tune a serving setup. None of the pages read on 23 Dec shows a comparison of the answers against the model you pay for today.

| Tool | Does | Does not | Where it beats onpar |
|---|---|---|---|
| [dstack presets](https://dstack.ai/blog/presets/) (preview) | Your own `claude` or `codex` CLI [runs tuning trials](https://dstack.ai/docs/concepts/presets/) on your fleet, under limits you set, and may patch the engine | No model-quality gate found in the [source](https://github.com/dstackai/dstack) read on 23 Dec. Throughput figures come from the agent's own report | Measured tuning loop on real GPUs. `onpar crew` sizes and plans, and runs no trials |
| [Modal Auto Endpoints](https://modal.com/blog/introducing-auto-endpoints) | One command creates a hosted endpoint from a recipe, with metrics and visible code | Hosted only. No comparison against your incumbent found. A self-improving loop is described as the goal | A running endpoint with no hardware of your own. onpar hosts no inference |
| [NVIDIA AIConfigurator](https://github.com/ai-dynamo/aiconfigurator) | A deterministic [performance model plus search](https://arxiv.org/abs/2601.06288) over serving configs. No LLM | Predictions, not measurements. The repo is maintenance-only and points to [AISimulate](https://github.com/ai-dynamo/aisimulate) | Searches configurations in a performance model. onpar's throughput figure is a memory-bandwidth roofline |
| [GPUStack](https://github.com/gpustack/gpustack) v2.3.1 | A self-hosted GPU cluster manager whose Auto Tune finds peak or SLO-bound load. An [Assistant](https://github.com/gpustack/gpustack/blob/main/docs/user-guide/assistant.md), documented on `main` and not in a release, diagnoses and proposes deploys behind a confirmation card | No output comparison or traffic proof found | Cluster management, and identity-scoped tool calls in the unreleased Assistant. onpar has two roles on its job API and no user accounts or SSO |

---

## The agentic era

Agent traffic changes what a migration proof must check. Each point maps to something onpar does today.

- **API surface.** [Chat Completions is not deprecated, but the GPT-6 family requires Responses for tool calling. The Assistants API was removed 26 Aug 2026](https://developers.openai.com/api/docs/deprecations). [Codex dropped chat/completions](https://github.com/openai/codex/discussions/7782). [Open models are still trained on the Chat Completions schema](https://docs.nvidia.com/nemo/gym/infrastructure/engineering-notes/responses-api-evolution/), so a Responses-to-Chat translation layer is load-bearing in any migration. The onpar gateway captures OpenAI chat, OpenAI Responses and Anthropic Messages as one record.
- **MCP.** [Donated to the Linux Foundation AAIF in Dec 2025](https://en.wikipedia.org/wiki/Model_Context_Protocol). [286 members in Oct 2026](https://techfastforward.com/articles/mcp-97-million-installs-linux-foundation-agentic-ai-standard-2026). More than 10k public servers is still the latest official figure.
- **Tool calling is a server problem as much as a model problem.** [Kimi K2.6 on vLLM 0.28 gave schema-valid tool calls only 92% of the time, fixed by `--tool-strict-level parameter`](https://dev.to/alanwest/vllm-tool-calling-not-working-1-in-12-calls-fail-by-default-heres-the-fix-hnp). A parser and chat-template mismatch yields `finish_reason=stop` with tool text in content ([Qwen3.5 needs qwen3_xml](https://forums.developer.nvidia.com/t/qwen3-5-tool-calling-finally-fixed-possibly/366451); [Qwen2.5-Coder fails with both parsers](https://github.com/vllm-project/vllm/issues/29192)). [gpt-oss-120b parallel tool calling is broken](https://www.morphllm.com/best-open-source-llm). onpar scores that case as `ToolLeak`, a serving-config fault.
- **Benchmarks.** [tau2-bench v2.0.0, 19 Oct 2026](https://github.com/sierra-research/tau2-bench/releases/tag/v2.0.0): multilingual, voice, intake domain, post-hoc judges. [BFCL v4 Agentic (Jul 2025)](https://gorilla.cs.berkeley.edu/blogs/17_bfcl_v4_prompt_variation.html): 40% weight on agentic, 26 prompt-format variations. [Terminal-Bench 2.0](https://www.morphllm.com/best-open-source-llm): Kimi K2.6 66.7, DeepSeek-V4-Pro 67.9, GPT-5.5 82.7, self-reported, mixed scaffolds. [Artificial Analysis, 30 Apr 2026](https://ecorpit.com/open-model-production-gap-tooling-decision-2026/): best open 54 against GPT-5.5 at 60. The gap is real but task-dependent. That is onpar's thesis.
- **Judging.** [An outcome-only judge catches 45% of silent faults and flags 33% of correct trajectories. A step-rubric judge reaches 77% silent recall at 3x cost](https://arxiv.org/abs/2609.00038). [Counsel: a per-span judge sees only what the agent saw](https://arxiv.org/pdf/2606.21627). [AgentJudgeBench](https://arxiv.org/abs/2608.26623) calibrates judges on tool calls.
- **Prefix caching.** vLLM APC is default in V1 and SGLang Radix is default. [Reported hit rates of 75 to 95% on shared-scaffold agents](https://www.spheron.network/blog/context-engineering-production-ai-agents-kv-cache-long-context/) are vendor numbers. Cost per million tokens for agent loops depends on hit rate, so a cost model without it is wrong.
- **Replay.** [LangSmith offers checkpoint replay via LangGraph](https://www.digitalapplied.com/blog/agent-observability-platforms-langsmith-langfuse-arize-2026). Braintrust, Langfuse and Arize go from trace to dataset to experiment, not tool-history replay. A [Hugging Face post from Sep 2026](https://huggingface.co/blog/TechforHumans/evaluating-llms-under-production-parity) describes reference-response injection on matched steps. Kitaru is covered above.

---

## Where onpar stands

What onpar ships that the products on this page do not, as far as the sources above show:

1. A serve command that carries the tool-calling config (parser, strict level, chat template per family) next to the memory fit. The planner sets it as one of thirteen knobs.
2. A statistical verdict with a confidence interval and a content-addressed, local-only receipt.
3. Teacher-forced step replay and whole-session replay from the recording. A miss stops the run. It never makes a live tool call. rightmodeler also replays steps without running tools. See [ADR-0020](adr/0020-agentic-evals-replay-the-step-not-the-prompt.md).
4. Capture of Responses and Messages traffic, including tool_use and tool_result blocks, in one record.
5. A per-span judge disclosed with a human-agreement rate measured through `onpar label`.
6. A cutover gate that pays for every repeated look, so a nightly check cannot pass by persistence. See [ADR-0021](adr/0021-an-advance-pays-for-every-look.md). A search on 16 Dec found papers and one blog post on sequential statistics for model canaries, and no maintained tool that applies them to a model swap. The search did not cover Eppo, Statsig or Optimizely by name.

Not built yet, and listed in [the roadmap](50-roadmap.md) as candidates:

- Tool-call schema-validity rate as a headline metric beside quality (the 92% problem).
- Prefix-overlap measurement on the captured corpus, turned into a predicted hit rate and cost per million tokens per runtime. Any hit-rate figure would be labelled an estimate.
- A protocol-translation diff that reports fields dropped between Responses or Messages and Chat Completions.
- Format-sensitivity tests on your own traffic, BFCL-style.
- Kitaru and LangSmith trace import. `onpar distill --import` reads a Langfuse generations export or OpenAI-compatible request/response pairs today.
- tau2 and BFCL subsets as an optional sanity check, never the gate.
