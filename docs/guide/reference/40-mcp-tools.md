# MCP tools

<!-- Made by tools/agent_docs.py from the code. Edit that, not this. -->

Every tool `onpar-mcp` serves, with its inputs. What they are for, and the wall
around them, is on [for agents](../agents/10-mcp.md). Inputs are optional unless
marked required. Every tool also declares the shape of its result, which a client
reads from `tools/list`.

20 tools read or plan. 2 more change this machine, and a client sees
those only when the server was started with `--allow-local-actions`
([ADR-0034](../../adr/0034-an-agent-may-start-a-local-model-if-the-operator-says-so.md)).

## onpar_fit

**What runs on this machine.** Which open models can run on this machine, at a given context length and concurrency. Throughput figures are memory-bandwidth roofline ESTIMATES, not measurements — say so when reporting them.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `context` | string | `32k` | Context length, e.g. '8k', '32k', '128000'. |
| `concurrency` | integer, at least 1 | `1` | Simultaneous requests to plan for. |

## onpar_explain

**Why a model fits or not.** The full arithmetic behind one model's fit verdict: weights, KV cache, overhead, and the throughput roofline. Use this whenever a user asks why a model does or does not fit.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `model_id` | string, required |  | Catalogue model id. |
| `context` | string | `32k` | Context length, such as `8k`, `32k` or `128000`. |
| `concurrency` | integer, at least 1 | `1` | Requests at once. |

## onpar_build

**Plan a deployment by conversation.** The whole flow in one multi-turn call: read what the user is building, size their hardware, choose a model, configure the engine, critique the plan, and hand back a command plus a proof plan. Pass 'state' back from the previous response to continue the conversation. If 'question' is non-null it is the ONE thing that would change the answer — ask the user that and call again. There is always a usable 'answer', so never make the user answer a question before showing them something. Report 'assuming' alongside it: those are defaults, not findings. Produces a command; runs nothing.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `description` | string |  | Plain language, e.g. 'coding assistant for 20 engineers'. |
| `machine` | string |  | Hardware profile id; omit to detect the local machine. |
| `state` | object |  | The 'state' object from the previous call. |
| `concurrency` | integer, at least 1 |  | Requests at once. |
| `context` | integer |  | Context length, such as `8k`, `32k` or `128000`. |
| `ttft_ms` | integer |  | Time-to-first-token budget, in milliseconds. |
| `itl_ms` | integer |  | Budget for the gap between tokens, in milliseconds. |
| `workload` | `interactive` or `realtime` or `batch` |  | The kind of work. |
| `prefix_sharing` | number, 0 to 1 |  | Fraction of prompt tokens shared across requests. |

## onpar_advise

**What to change in a deployment.** What a careful reviewer would raise about a deployment unprompted: the knob nobody set, the headroom nobody spent, the budget nobody stated. Pass 'observed' with real telemetry to also get drift — where production diverged from what the plan assumed. Every item carries the observation that triggered it; report that, not just the action. Proposals only: nothing here is applied.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `context` | string | `32k` | e.g. '8k', '32k'. |
| `concurrency` | integer, at least 1 | `1` | Requests at once. |
| `workload` | `interactive` or `realtime` or `batch` | `interactive` | The kind of work. |
| `ttft_ms` | integer |  | Time-to-first-token budget. |
| `itl_ms` | integer |  | Inter-token latency budget. |
| `prefix_sharing` | number, 0 to 1 | `0.0` | Fraction of prompt tokens shared across requests. |
| `structured_output` | boolean | `False` | Whether requests carry `response_format`. |
| `observed` | object |  | Measured reality: concurrency, prefix_sharing, ttft_ms, itl_ms, peak_context, kv_utilisation. Any subset. |

## onpar_distill

**Captured traffic to eval set.** Turn captured traffic into an eval set, so the result can be proven against. The step between `onpar observe` and `onpar_prove`. Local compute over already-redacted data; moves no traffic. Paths are confined to the capture root (ONPAR_HOME, ADR-0014).

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `captures` | string |  | capture log path, inside the capture root; defaults to the standard one |
| `min_per_cluster` | integer, at least 1 | `3` | smallest task shape worth scoring separately |

## onpar_prove

**Prove a model on an eval set.** Run the eval suite over an eval set and return the equivalence verdict, the traffic split it supports, and a reproducible receipt. Report the regret clusters and the confidence intervals, never the point estimate alone. If 'traffic_weighted' is false the clusters were weighted equally and the verdict is weaker than a traffic-weighted one. This returns a proposal only — moving production traffic is a human decision.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `eval_set` | string, required |  | Path to an eval-set JSON file. |
| `candidate` | string | `candidate` | Open model under test. |
| `incumbent` | string | `incumbent` | Model being replaced. |
| `issued` | string |  | ISO date for the receipt. |
| `bar` | number | `0.9` | Equivalence bar. A cluster moves only when its whole confidence interval clears this. Strictly between 0 and 1: a bar of 0 admits every candidate and a bar of 1 admits none. |

## onpar_where

**Which hardware runs a model.** The inverse of fit: which hardware would run this model, at what quantisation, and roughly how fast. Answers about machines the caller does not have — ask this when onpar_fit found nothing local. Throughput figures are roofline arithmetic, not measured, and the reply says so.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `model` | string, required |  | catalogue model id |
| `context` | string | `32k` | e.g. 32k, 128000 |
| `concurrency` | integer, at least 1 | `1` | Requests at once. |

## onpar_receipt

**Read or compare receipts.** Read a migration receipt: what is proven above the bar, what must stay on the incumbent, and what is not proven either way. Refuses a receipt whose fields contradict its own counts. Paths are confined to the eval root (ADR-0014).

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `path` | string, required |  | receipt JSON, inside the eval root |
| `against` | string |  | A second receipt. Adds whether both carry the same evidence, which is how a rerun is checked. |

## onpar_guard

**Does a receipt still hold.** Does a receipt still hold? Separates three things: the model changed behind its name (proof void), traffic moved (eval set is stale), or something new was released (proof still true). Only the first two mean you no longer know whether production is adequate.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `path` | string, required |  | receipt JSON, inside the eval root |
| `today` | string |  | ISO date to evaluate against |
| `available` | array |  | candidate models that exist now |

## onpar_catalog

**Model catalogue.** The model catalogue: parameters, MoE split, context, and licence. 'license_clean_commercial' false means the licence carries caps or restrictions that need reading before production use.

Reads only. Stays on this machine.

It takes no inputs.

## onpar_learn

**Lessons on running models.** LLM inference curriculum grounded in this machine's numbers. Returns lesson text, figures, questions and derived answers. Every figure comes from onpar's own code (solver, planner, engine adapters, host survey, cutover gate) for the hardware here, or for a named hardware profile where a lesson compares machines. Read-only; nothing is configured or started.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `track` | `basics` or `intermediate` or `hardware` or `serving` or `hosting` or empty |  | Track to return. Omit (or '') for all lessons. 'basics' for anyone; 'intermediate' for engineers; 'hardware' for choosing a machine; 'serving' for choosing an engine and its settings; 'hosting' for deciding where it runs and how traffic cuts over. |
| `lesson` | integer, at least 1 |  | 1-indexed lesson number within the track. |
| `model` | string |  | catalogue model id to use as the example; defaults to the largest that fits this machine at 32k/1. |

## onpar_next

**Start here: the next step.** START HERE for someone new to onpar. Looks at this machine and returns the one next step towards a working, measured local model and a proof plan: what to tell the person, what to ask them, and the next tool with its arguments. Do that, then call this again. It starts, downloads and contacts nothing itself.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `goal` | string |  | What the person wants to build, in their words. Empty the first time. |
| `model` | string |  | Catalogue id, if the person chose another model. Empty: the planned one. |
| `endpoint` | string |  | Where a model the person started answers, e.g. http://127.0.0.1:8000/v1. |
| `provider` | string |  | Who they pay now, by id from onpar_providers. 'none' if nobody. |
| `provider_model` | string |  | The model they pay for. |
| `mtok_in` | number | `0.0` | Million input tokens a month. |
| `mtok_out` | number |  | Million output tokens a month. |
| `path` | string |  | Folder of the app to scan, inside the eval root. |
| `start` | boolean | `True` | False to go on without starting a model. |

## onpar_crew

**Plan with four agents.** Four rule-based planners (profiler, scout, tuner, critic) on one goal in plain words. Returns every fact with its source, what was assumed, what was refused and a verdict. No model is called, nothing is contacted and nothing is saved.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `goal` | string, required |  | What the person wants to build. |

## onpar_guide

**Guided start.** The guided start, for someone new to local models. Without a goal: this machine in a sentence and the jobs to choose from. With one: each planner's finding in plain words and the recommended next step. Contacts nothing.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `goal` | string |  | Empty for the opening screen. |

## onpar_weights

**Is a model here, and how big.** Whether a model's files are already on this disk. With ask_hub true it asks huggingface.co which repo it is and how big the download would be, sending only the model's repo name. Downloads nothing.

Reads only. May contact huggingface.co.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `model` | string, required |  | Catalogue id, from onpar_catalog. |
| `quant` | string |  | Precision, e.g. 'q4'. Empty: onpar chooses. |
| `context` | string | `32k` | Context length, e.g. '32k'. |
| `concurrency` | integer, at least 1 | `4` | Requests at once. |
| `engine` | string |  | e.g. 'mlx', 'vllm'. Empty: onpar chooses. |
| `ask_hub` | boolean | `False` | Contact huggingface.co for the download size. |

## onpar_local_status

**What is running and on disk.** The model engine this server started, if any: state, download progress, last log lines. Also every catalogue model with a complete copy on this disk.

Reads only. Stays on this machine.

It takes no inputs.

## onpar_measure

**Time a local model.** Time real replies from a model already running on this machine, and refuse to report a figure when the machine was too busy for it to mean anything. Loopback addresses only. Takes seconds to minutes and keeps the engine busy meanwhile.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `endpoint` | string |  | e.g. http://127.0.0.1:8080/v1. Empty: the engine this server started. |
| `model` | string |  | The name the engine serves. |
| `samples` | integer, 2 to 20 | `5` | Replies to time. |

## onpar_cost

**Provider against machine, a month.** A month at the provider the person pays now beside the same month on a rented or owned machine. The provider's price carries its source and the date it was checked; an unconfirmed one gives a null month, which means unknown, not free. Machine figures are estimates.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `model` | string, required |  | Catalogue id, from onpar_catalog. |
| `provider` | string, required |  | Id from onpar_providers. |
| `provider_model` | string, required |  | The model they pay for, by the provider's id. |
| `mtok_in` | number | `0.0` | Million input tokens a month. |
| `mtok_out` | number, required |  | Million output tokens a month. |
| `context` | string | `32k` | Context length, e.g. '32k'. |
| `concurrency` | integer, at least 1 | `4` | Requests at once. |
| `paid` | number |  | What this machine cost, in USD. |
| `months` | number | `36` | Months it will be kept. |
| `watts` | number | `0` | Its power while busy. |
| `kwh` | number | `0` | USD for a kWh. |

## onpar_providers

**Providers and prices.** Every model provider onpar can use as the baseline to beat: what works, which environment variable holds its key, and each price with its source and date. Reads a table. No provider is called and no key is looked up.

Reads only. Stays on this machine.

It takes no inputs.

## onpar_scan

**Find closed-model calls.** Find where a codebase calls a closed model: file, line, provider and client library, and what each library needs changed to use a local endpoint. Never returns a line of code and does not open files that usually hold secrets. Confined to the directory the operator set with ONPAR_EVAL_ROOT.

Reads only. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `path` | string | `.` | Folder or file, inside the root. |

## Only with --allow-local-actions

### onpar_start_model

**Start a model here.** CHANGES THIS MACHINE. Starts a model engine here, and first downloads the weights from huggingface.co when they are not on disk: often 5 to 100 GB of traffic and disk, and most of the memory while it runs. Get the exact size from onpar_weights with ask_hub true, show it to the person, and call this only after they agree, with confirm set to that tool's confirm text. One model at a time. Costs no money beyond the download. Listens on 127.0.0.1 only.

Changes this machine. May contact huggingface.co.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `model` | string, required |  | Catalogue id, from onpar_catalog. |
| `confirm` | string, required |  | The exact confirm text from onpar_weights: model, precision and download size. |
| `quant` | string |  | Precision, e.g. 'q4'. Empty: onpar chooses. |
| `context` | string | `32k` | Context length, e.g. '32k'. |
| `concurrency` | integer, at least 1 | `4` | Requests at once. |
| `engine` | string |  | e.g. 'mlx', 'vllm'. Empty: onpar chooses. |

### onpar_stop_model

**Stop the model started here.** CHANGES THIS MACHINE. Stops the engine this server started. A reply in progress is lost; downloaded weights stay. It cannot stop anything else.

Changes this machine. Stays on this machine.

| Input | Type | Default | Meaning |
|---|---|---|---|
| `model` | string, required |  | Catalogue id, from onpar_catalog. |
| `handle` | string, required |  | From onpar_start_model. |

Next: [the provider matrix](50-providers.md), every model API onpar can use as
the baseline.
