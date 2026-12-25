# How do you embed onpar in your own platform?

You run a multi-tenant product and want onpar behind it. You call its HTTP API,
run it as a subprocess, or speak MCP to it over stdio. onpar brings the sizing,
the plan and the proof. Your platform brings the users and signs them in.

## Call the crew over HTTP

`onpar api` starts crew runs and streams their events. It needs a token file and
has no open mode. Make a token for each tenant.

```bash
onpar api token --tenant acme --role operator --name ci-bot
```

It prints the token once, and an entry that holds only the token's SHA-256
digest. Paste the entry into a JSON list, make the file private, and serve.

```bash
chmod 600 tokens.json
onpar api --tokens tokens.json
```

The server binds `127.0.0.1:7272` and speaks plain HTTP. `--host` binds another
address and prints a warning: terminate TLS in front of it. Behind a proxy, name
the `Host` it forwards with `--allow-host`.

| Request | What it returns | Role |
|---|---|---|
| `POST /v1/runs` with `{"goal": "..."}` | 202, the run's id and status | `operator` |
| `GET /v1/runs` | The tenant's newest 100 runs, and whether there are more | either |
| `GET /v1/runs/{id}` | The run, its events and its status | either |
| `GET /v1/runs/{id}/events` | The events as Server-Sent Events | either |
| `GET /v1/fit?context=32k&concurrency=4` | What runs on the server's machine | either |
| `GET /v1/models` | The catalogue | either |
| `GET /v1/where?model=<model-id>` | Which hardware would run a model | either |
| `GET /healthz` | `{"ok": true}` | no token |

These exchanges are from one server on an M4 Max with 96 GB usable, on
23 Dec 2026. The token is replaced and the response headers are left out.

```bash
curl -H "Authorization: Bearer <token>" -d '{"goal": "chat for my team"}' http://127.0.0.1:7272/v1/runs
```

```text
{"id": "20261223-232148-36c4ee", "status": "running"}
```

Follow the run. The stream replays from the first event and closes when the run
ends. The `id:` line is the event's `seq`. Send the last one you saw as
`Last-Event-ID` and the stream resumes after it. This is the first of 19:

```text
id: 0
data: {"kind": "", "name": "chat for my team", "role": "conductor", "run": "20261223-232148-36c4ee", "schema": "onpar.crew/v1", "seq": 0, "source": "", "type": "goal", "value": null, "why": ""}
```

A client that already has the last event gets a 204, which tells an
`EventSource` to stop reconnecting. `GET /v1/runs` lists the run afterwards:

```text
{"runs": [{"id": "20261223-232148-36c4ee", "goal": "chat for my team", "verdict": "READY TO SERVE, NOT TO CUT OVER", "started": "2026-12-24T04:21:48+00:00", "status": "finished"}], "truncated": false}
```

`status` is `running`, `finished` or `incomplete`. An incomplete run ended with
no verdict, because it failed or the server stopped.

Every error has one shape. Read `code`, not `message`.

```text
{"error": {"code": "unauthorized", "message": "a valid bearer token is required"}}
{"error": {"code": "run_not_found", "message": "no such run"}}
```

| Status | What it means |
|---|---|
| 400 | The body or a parameter is wrong. `goal` is the only field a body may have |
| 401, 403 | No valid token, or a role that may not do this |
| 404 | No such route, run or model. Another tenant's run gets this too |
| 405, 408, 411, 413 | Wrong method, too slow, no `Content-Length`, or over 64 KiB |
| 421 | The `Host` header names some other server |
| 429, 503 | Two runs are in flight for the tenant, eight overall, or 128 connections. Wait for `Retry-After` |
| 500 | The server failed, or could not write its audit log. Its stderr says where |

Each tenant's state lives in its own directory under `--root`, which defaults to
`ONPAR_HOME/api`. The token decides the tenant. Nothing in a request can.

### Read the audit log

`audit.jsonl` in the root gets a line for every authenticated request. Failed
authentications get at most five lines a second; a `dropped` field on a line
says how many were left out before it.

```text
{"ts": "2026-12-24T04:21:48.947509+00:00", "name": "ci-bot", "tenant": "acme", "role": "operator", "method": "POST", "path": "/v1/runs", "status": 202, "run": "20261223-232148-36c4ee", "remote": "127.0.0.1"}
{"ts": "2026-12-24T04:21:51.146607+00:00", "name": null, "tenant": null, "role": null, "method": "GET", "path": "/v1/runs", "status": 401, "run": null, "remote": "127.0.0.1"}
```

It never holds a goal, a query string or a token. It does record the path, so do
not put a secret there. The log is not signed and not tamper-evident: whoever can
write the file can change it. The goals themselves are in each run's own log.

### Sign people in on your side

onpar has no SSO. Your platform, or an identity-aware proxy, authenticates the
person and decides what they may do. It then calls onpar with that tenant's
service token. onpar trusts no identity header, so do not send one and expect it
to count. Record the person in your own log, because onpar's names the token.

To revoke a token, remove its entry and restart the server.

## Give each tenant its own `ONPAR_HOME`

onpar keeps its per-run state under `ONPAR_HOME`. Unset or empty, it falls back
to `~/.onpar`, which every tenant would then share. Always set it.

| File under `ONPAR_HOME` | What it holds | Written by |
|---|---|---|
| `crew/<run-id>/events.jsonl` | One crew run, one event per line | `onpar crew` |
| `api/<tenant>/`, `api/audit.jsonl` | Each API tenant's runs, and the API's audit log | `onpar api` |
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

These are three of the 19 lines from a run on an M4 Max with 96 GB usable, on
23 Dec 2026:

```text
{"kind": "", "name": "chat for my team", "role": "conductor", "run": "20261223-232148-36c4ee", "schema": "onpar.crew/v1", "seq": 0, "source": "", "type": "goal", "value": null, "why": ""}
{"kind": "assumed", "name": "concurrency", "role": "profiler", "run": "20261223-232148-36c4ee", "schema": "onpar.crew/v1", "seq": 3, "source": "intent.read", "type": "fact", "value": 4, "why": "not stated in the goal; say it to change the sizing"}
{"kind": "estimate", "name": "decode tok/s", "role": "scout", "run": "20261223-232148-36c4ee", "schema": "onpar.crew/v1", "seq": 8, "source": "sdk.fit", "type": "fact", "value": 49.28056438292579, "why": "memory-bandwidth roofline, not measured"}
```

Every line carries all of these fields.

| Field | Meaning |
|---|---|
| `schema` | `onpar.crew/v1`. A new field is compatible. A renamed or removed field is not |
| `run` | The run's id, which is also its directory name under `crew/`. Logs from before this field replay without it |
| `seq` | Position in the run, from 0 |
| `role` | `profiler`, `scout`, `tuner`, `critic`, or `narrator` when a brain is set |
| `type` | `goal` (always the first line; `name` is the goal), `fact`, `note`, `block` or `verdict` |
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
- **A stream with no `verdict` line is incomplete**: the process died. A run
  that reaches its 80-step ceiling ends with a `STOPPED` verdict and exits 1.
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
| 1 | `BLOCKED`, or stopped at the step ceiling | Show the reason. Retry only if something changed |
| 2 | The invocation was wrong: an unknown flag, no goal, or `--brain-endpoint` without `--brain-model` | Fix your caller. Do not retry |

The same split holds across verbs. A model that does not fit exits 1, and so
does an unknown model id. CLI errors are plain text on stderr, also under
`--json`. The HTTP API answers errors in JSON.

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

The server speaks MCP over stdio, as newline-delimited JSON-RPC 2.0. It answers
the 2026-07-28 revision, where each request names its version, and the four
before it, which open with `initialize`. It has no HTTP transport.

It serves nineteen tools that read or plan. None writes a file or moves traffic,
and each carries the MCP read-only hint. `--allow-local-actions` adds two that
start and stop a model on this machine: leave it off for tenants. The
[MCP tools reference](../reference/40-mcp-tools.md) lists every input.

`onpar_distill` returns redacted prompts into the agent's context. If that
agent's model is hosted, those prompts leave your machine.

`onpar_crew` returns the four agents' plan. It never asks a model for wording: for
that, call the CLI with `--brain`.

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
- **No user accounts and no SSO.** The API knows service tokens with two roles.
  Authenticate people and map them to tenants in your platform. Do not expose
  `onpar ui`: its one token per launch is for the person at that machine.

## Limits today

None of these is built.

- No TLS and no SSO in the API. Put both in front of it.
- No way to cancel an API run, and no deletion of old ones. Remove a run's
  directory yourself.
- No brain over the API. A caller that could name a URL could make the server
  call it.
- No rate limit beyond the caps above.
- No token reload. A change to the file needs a restart.
- No signature on the audit log. A crew run started from the CLI has no audit
  line at all.
- No continuing an interrupted crew run. Its log replays, and the work does not
  resume.
- No hardware override for `onpar crew` or the API's runs.
- No JSON form for CLI errors.
- No MCP over HTTP, and no `ping` method.

Next: [what an agent may call](10-mcp.md).
