# How do you embed onpar in your own platform?

You run a multi-tenant product and want onpar behind it. You call it as a
subprocess, or you speak MCP to it over stdio. onpar brings the sizing, the plan
and the proof. Your platform brings users, tenancy and authentication.

## Give each tenant its own `ONPAR_HOME`

onpar keeps its per-run state under `ONPAR_HOME`. Unset or empty, it falls back
to `~/.onpar`, which every tenant would then share. Always set it.

| File under `ONPAR_HOME` | What it holds | Written by |
|---|---|---|
| `crew/<run-id>/events.jsonl` | One crew run, one event per line | `onpar crew` |
| `crew/memory.json` | Throughput measurements, keyed to the exact stack | `onpar measure` with `--engine` and `--model` |
| `captures.log` | Redacted, encrypted traffic | `onpar observe` |
| `capture.key` | The key that reads `captures.log` | `onpar observe` |
| `captures.admin-token` | The gateway's control token, unless `ONPAR_ADMIN_TOKEN` is set | the gateway |
| `cache.json` | The weight cache budget | `onpar cache --budget` |
| `migration.json` | Migration state | `onpar migrate` |

The key sits beside the log it opens. Anyone who can read the directory can read
the captures.

Some state lives elsewhere. Set these per tenant too when tenants must not share
it.

| What | Where it goes | How you move it |
|---|---|---|
| Eval sets and receipts | The paths you name. `distill` defaults to `./evalset.json` | Set the working directory |
| What an MCP agent may read as eval sets and receipts | The server's working directory | `ONPAR_EVAL_ROOT` |
| Resolved weight repos | `~/.local/state/onpar/weights.json` | `XDG_STATE_HOME` |
| Added and discovered models | `~/.config/onpar/` | `XDG_CONFIG_HOME`, `ONPAR_CATALOG` |
| Model weights | The Hugging Face cache | `HF_HOME` or `HF_HUB_CACHE` |

`ONPAR_HOME` separates state. It is not an access control. A CLI path flag such
as `--capture` can name any file the process can read. Run tenants under
separate OS users or containers when they must not reach each other.

Each `onpar observe` also needs its own `--port`. The default is 8787.

## Stream a goal through the crew

`onpar crew` takes a goal in a sentence. With `--json` it prints one event per
line as the run proceeds.

```bash
ONPAR_HOME=/srv/tenants/acme onpar crew --json chat for my team
```

These are four of the 18 lines from a run on an M4 Max with 96 GB, on
23 Dec 2026:

```text
{"kind": "computed", "name": "use case", "role": "profiler", "schema": "onpar.crew/v1", "seq": 0, "source": "crew.words", "type": "fact", "value": "chat", "why": "from \"chat\""}
{"kind": "assumed", "name": "concurrency", "role": "profiler", "schema": "onpar.crew/v1", "seq": 2, "source": "intent.read", "type": "fact", "value": 4, "why": "not stated in the goal; say it to change the sizing"}
{"kind": "estimate", "name": "decode tok/s", "role": "scout", "schema": "onpar.crew/v1", "seq": 7, "source": "sdk.fit", "type": "fact", "value": 60.28314795860504, "why": "memory-bandwidth roofline, not measured"}
{"kind": "", "name": "READY TO SERVE, NOT TO CUT OVER", "role": "critic", "schema": "onpar.crew/v1", "seq": 17, "source": "", "type": "verdict", "value": ["onpar run qwen3-30b-a3b --context 32768 --concurrency 4   # serve it", "onpar measure   # turn the estimate into a measurement", "onpar observe --upstream <your API>   # record real traffic, redacted", "onpar distill && onpar prove   # the proof, with intervals"], "why": "Sized and configured. UNPROVEN: nothing here says this model is on par with the one you pay for. Only a receipt from `onpar prove` on your own traffic does. Assumed, not stated: concurrency, context."}
```

Every line carries all of these fields.

| Field | Meaning |
|---|---|
| `schema` | `onpar.crew/v1`. A new field is compatible. A renamed or removed field is not |
| `seq` | Position in the run, from 0 |
| `role` | `profiler`, `scout`, `tuner`, `critic`, or `narrator` when a brain is set |
| `type` | `fact`, `note`, `block` or `verdict` |
| `name` | What the line is about. On a verdict, the verdict itself |
| `value` | A string, number, boolean, list or `null` |
| `kind` | On a fact: `computed`, `estimate`, `measured` or `assumed`. Otherwise empty |
| `source` | On a fact: the tool that produced it. Otherwise empty |
| `why` | The reason, or empty |

Five rules for the code that reads this stream:

- **Show `kind` beside every value.** An `estimate` is not a measurement. An
  `assumed` value is a default that nobody stated.
- **Read the verdict by `type`, not by position.** A brain's summary arrives
  after it.
- **A stream with no `verdict` line is incomplete.** A run that reaches its
  80-step ceiling ends this way and exits 1.
- **Never execute the verdict's `value`.** It lists commands for a person to run.
- **Do not build an engine command from `settings`.** They are the raw plan.
  `onpar run` checks them against the sizing and resolves the weights.

The crew plans for the machine it runs on. It has no flag for other hardware.
Call it where the model will be served, or use `onpar where <model-id> --json`.

By default the crew calls no model and sends nothing. `--brain-endpoint` with
`--brain-model` names an OpenAI-compatible server. onpar may send it the goal to
classify, and the run's facts to summarise. `ONPAR_BRAIN_API_KEY` holds its key.
The summary is a `note` named `summary`. Label it as model-written.

## Read the exit code

| Code | For `crew` | What your platform does |
|---|---|---|
| 0 | The verdict starts with `READY`. Nothing is proven yet | Show the plan |
| 1 | `BLOCKED`, stopped at the step ceiling, or a runtime error such as an empty goal | Show the reason. Retry only if something changed |
| 2 | The invocation was wrong: an unknown flag, no goal, or `--brain-endpoint` without `--brain-model` | Fix your caller. Do not retry |

The same split holds across verbs. A model that does not fit exits 1, and so
does an unknown model id. Errors are plain text on stderr, also under `--json`.

## Ask other verbs for JSON

| Command | What it answers |
|---|---|
| `onpar fit --json` | What runs on this machine |
| `onpar where <model-id> --json` | Which hardware would run a model |
| `onpar models --json` | The catalogue |
| `onpar advise --json` | What a reviewer would raise about a deployment |
| `onpar measure --endpoint <url> --json` | Decode throughput of a running endpoint |

Other verbs take `--json` too. `onpar <verb> --help` says so.

## Or speak MCP over stdio

```bash
ONPAR_HOME=/srv/tenants/acme ONPAR_EVAL_ROOT=/srv/tenants/acme/evals onpar-mcp
```

Run one server process per tenant, because both roots come from its environment.

The server implements protocol version `2025-06-18` over stdio, as
newline-delimited JSON-RPC 2.0. It answers with that version whatever the client
asks for. It has no HTTP transport.

It serves eleven tools: `onpar_advise`, `onpar_build`, `onpar_catalog`,
`onpar_distill`, `onpar_explain`, `onpar_fit`, `onpar_guard`, `onpar_learn`,
`onpar_prove`, `onpar_receipt` and `onpar_where`. None writes a file or moves
traffic. The tool list carries no MCP read-only annotations, so tell your client
yourself. The [MCP tools reference](../reference/40-mcp-tools.md) lists every
input.

`onpar_distill` returns redacted prompts into the agent's context. If that
agent's model is hosted, those prompts leave your machine.

The crew is not an MCP tool. Call the CLI for it.

## From Python, import the SDK

`onpar.sdk` has six functions.

| Function | Returns |
|---|---|
| `fit(context="32k", concurrency=1, hw=None)` | A `FitReport` with `feasible`, `rejected` and `to_dict()` |
| `explain(model_id, context="32k", concurrency=1, hw=None)` | The arithmetic, as text |
| `models(license_filter="all")` | The catalogue. `"permissive"` filters it |
| `prove(items, shares=..., issued=...)` | A `SuiteResult`: the verdict and receipt |
| `detect_hardware()` | This machine's profile |
| `parse_size(value)` | `"32k"` as `32768` |

For the crew, call `onpar.crew.conduct(goal, home=tenant_dir)`. It takes the
state root as an argument, so one process can serve several tenants.

## What should you not expect?

- **No inference engine.** `onpar run` starts someone else's, such as vLLM or
  llama.cpp.
- **No traffic moved on an agent's say-so.** No crew or MCP tool advances a
  cutover. Only shadow evidence authorizes one, and a person presses the button.
- **Nothing sent by default.** onpar has no telemetry. Some commands reach the
  network because that is their job: `observe` forwards to your provider, and
  `run` and `catalog update` query huggingface.co.
- **No authentication, SSO or RBAC.** Authenticate users and map them to tenants
  in your platform. Do not expose `onpar ui`, which has no login.

## Limits today

None of these is built.

- No job API. A run is a process you start, watch and kill.
- No event stream over HTTP. The stream is stdout.
- No run id in the events. It is only the directory name under `crew/`.
- No resume or replay of a crew run from its log. The log does not record the
  goal.
- No hardware override for `onpar crew`.
- No JSON form for errors.
- No MCP over HTTP, and no `ping` method.
- No audit log. A crew log names no user and is not signed.

Next: [what an agent may call](10-mcp.md).
