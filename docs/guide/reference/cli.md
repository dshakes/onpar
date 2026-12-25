# CLI reference

Generated from the parser by `tools/cli_reference.py`; `onpar --help` is the
authority and a test fails when this page lags it. Verbs are in the order the
loop runs. Exit codes: `0` done; `1` the call was well-formed and either the world
did not cooperate (retry or report) or the answer is no (a model that does not fit, a
receipt that no longer holds); `2` the invocation itself was wrong (fix it).

## Start here

### `onpar start`

say what you want to build; the same as a bare `onpar`

| flag | what it does |
|---|---|
| `--plain` | everyday words, no flags or jargon (the default) |
| `--technical` | show the arithmetic and the exact commands |
| `--json` | this machine and what to run next, as one JSON object; asks nothing |

### `onpar doctor`

what is installed, what each stage needs, what to run next

| flag | what it does |
|---|---|
| `--json` | machine-readable |

### `onpar learn`

LLM inference curriculum grounded in this machine's numbers

| flag | what it does |
|---|---|
| `TRACK` | track to walk (basics, intermediate, hardware, serving, hosting) |
| `LESSON` | lesson number (1-indexed); walks the whole track if omitted |
| `--model MODEL` | catalogue model id to use as the example |
| `--no-quiz` | show answers without prompting |
| `--json` | machine-readable output |

### `onpar crew`

state a goal; agents size, configure and check it (moves no traffic)

| flag | what it does |
|---|---|
| `GOAL` | what you are building, in your own words |
| `--json` | one event per line as the run proceeds |
| `--brain-endpoint BRAIN_ENDPOINT` | an OpenAI-compatible base URL for a model that may classify the goal and write the summary; without it nothing leaves this machine |
| `--brain-model BRAIN_MODEL` | the model name at that endpoint |

### `onpar version`

print the installed version

| flag | what it does |
|---|---|
| `--json` | machine-readable |

### `onpar upgrade`

how to upgrade this install

## Observe

### `onpar observe`

record real traffic through a capture gateway

| flag | what it does |
|---|---|
| `--upstream UPSTREAM` | the provider you use today |
| `--port PORT` | local port to listen on; point your base_url here |
| `--candidate CANDIDATE` | a second backend to shadow against |
| `--capture CAPTURE` | where the log goes (default: ~/.onpar/captures.log) |
| `--no-capture` | proxy only; write nothing to disk |

## Distill

### `onpar distill`

turn a capture log into an eval set

| flag | what it does |
|---|---|
| `--name-endpoint NAME_ENDPOINT` | OpenAI-compatible endpoint used to give clusters readable names (e.g. 'Refund requests' instead of 'free text · <=1k context'). Opt-in per run: naming is the only step that sends captured prompts anywhere, so it never happens without this flag. |
| `--name-model NAME_MODEL` | model id for --name-endpoint |
| `--name-provider NAME` | ask a named provider for those names: one of the names in `onpar providers`. Its key is read from the environment or the keychain. --name-endpoint then overrides the provider's address |
| `--capture CAPTURE` | the log to read (default: ~/.onpar/captures.log) |
| `--key KEY` | the capture key (default: ~/.onpar/capture.key) |
| `--import FILE` | trace export to import as capture rows (repeatable; JSONL or JSON). Formats: request and reply pairs from any provider in `onpar providers` ({"request":{...},"response":{...}}), OpenAI and Anthropic batch files, Bedrock invocation logs, and exports from OpenTelemetry, LangSmith, Langfuse, Helicone and LiteLLM. May be combined with --capture. Text is redacted before storage (requires onpar-core; see --unredacted). |
| `--unredacted` | skip redaction of imported traces. The eval set will contain unredacted text and must not leave this machine. |
| `--out OUT` | where to write the eval set |
| `--budget BUDGET` | total eval items to sample |
| `--min-per-cluster MIN_PER_CLUSTER` | fewest items any cluster gets |
| `--json` | machine-readable output |

## Fit and plan

### `onpar fit`

what runs on this machine

| flag | what it does |
|---|---|
| `--context CONTEXT` | context length, e.g. 8k, 32k, 128000 |
| `--concurrency CONCURRENCY` | simultaneous requests |
| `--explain MODEL_ID` | show the arithmetic for one model |
| `--json` | machine-readable output |
| `--quiet` | hide the NOT FEASIBLE section |

### `onpar where`

which hardware can run a given model

| flag | what it does |
|---|---|
| `MODEL` | catalogue model id, e.g. glm-5.2 |
| `--context CONTEXT` | context length, e.g. 8k, 32k |
| `--concurrency CONCURRENCY` | simultaneous requests |
| `--json` | machine-readable output |
| `--quiet` | hide the WILL NOT RUN section |

### `onpar models`

list the catalog

| flag | what it does |
|---|---|
| `--json` | machine-readable |

### `onpar advise`

what to change, and where production diverged

| flag | what it does |
|---|---|
| `--model MODEL` | catalogue id being served; adds advice about its memory |
| `--quant QUANT` | with --model: the precision it is served at |
| `--engine ENGINE` | the engine serving it (default: the one the planner would pick) |
| `--context CONTEXT` | planned context length, e.g. 32k |
| `--concurrency CONCURRENCY` | planned requests in flight |
| `--workload WORKLOAD` | what the latency budget is for |
| `--ttft-ms TTFT_MS` | time-to-first-token budget, in ms |
| `--itl-ms ITL_MS` | inter-token latency budget, in ms |
| `--prefix-sharing PREFIX_SHARING` | share of prompt tokens that repeat a prefix, 0 to 1, as planned |
| `--structured-output` | the plan under review serves requests that carry response_format |
| `--tool-calling` | the plan under review serves requests that offer tools |
| `--use-case USE_CASE` | what the traffic is for; fills unstated requirements and lists the techniques that apply, each with the evidence behind it |
| `--seen-concurrency SEEN_CONCURRENCY` | peak concurrency production showed |
| `--seen-prefix-sharing SEEN_PREFIX_SHARING` | prefix sharing production showed, 0 to 1 |
| `--seen-ttft-ms SEEN_TTFT_MS` | time to first token production showed, in ms |
| `--seen-peak-context SEEN_PEAK_CONTEXT` | longest context production showed, e.g. 48k |
| `--seen-kv-utilisation SEEN_KV_UTILISATION` | peak KV cache fill production showed, 0 to 1; above 0.9 is flagged |
| `--json` | machine-readable output |

### `onpar build`

say what you're building; get a deployment and a proof plan

| flag | what it does |
|---|---|
| `DESCRIPTION` | e.g. "coding assistant for 20 engineers" |
| `--on ON` | hardware profile id; omit to detect this machine |
| `--concurrency CONCURRENCY` | requests in flight at once; overrides the description |
| `--context CONTEXT` | context length to size for, e.g. 32k; overrides the description |
| `--ttft-ms TTFT_MS` | time-to-first-token budget, in ms |
| `--itl-ms ITL_MS` | inter-token latency budget, in ms; a plan that cannot meet it refuses |
| `--prefix-sharing PREFIX_SHARING` | share of prompt tokens that repeat a prefix, 0 to 1 (`onpar distill` measures it) |
| `--tool-calling` | the workload calls tools; emit the engine's tool-call parser for this model family |
| `--thinking` | keep a reasoning model's thinking phase on (default: off for models whose chat template thinks first, e.g. Qwen3) |
| `--structured-output` | requests carry response_format; the server must enforce it (constrained decoding) |
| `--save SAVE` | write the session state here |
| `--resume RESUME` | continue a saved session |
| `--json` | machine-readable output |

### `onpar catalog`

look up one entry, or verify entries against published configs

| flag | what it does |
|---|---|
| `MODEL_ID` | show this catalogue entry (the README trains you to expect this; it used to be a usage error) |
| `--json` | machine-readable output |
| `--model MODEL` | check one entry instead of all |
| `--network` | allow network access (required) |
| `--apply` | write the proposed changes |

### `onpar catalog-add`

add a model from its published config, no reinstall

| flag | what it does |
|---|---|
| `REPO` | Hugging Face repo, e.g. meta-llama/Llama-3.1-8B |
| `--params-b PARAMS_B` | total parameters in billions — not in config.json, so you supply it |
| `--active-b ACTIVE_B` | active parameters for MoE; defaults to total (dense) |
| `--id ID` | catalogue id; defaults to the repo name, lowercased |
| `--name NAME` | display name; defaults to the repo name |
| `--license LICENSE` | licence name to record, e.g. Apache-2.0 |
| `--license-ok` | mark the licence as cleanly commercial (read it first) |
| `--quants QUANTS` | comma-separated, default q4,q8 |
| `--out OUT` | write here instead of the drop-in directory |
| `--network` | allow network access (required) |

### `onpar catalog-sources`

where the catalogue's models come from

| flag | what it does |
|---|---|
| `--json` | machine-readable |

### `onpar discover`

trending models not yet in the catalogue

| flag | what it does |
|---|---|
| `--network` | allow network access (required) |
| `--limit LIMIT` | how many index entries to consider |
| `--json` | machine-readable |

### `onpar watch`

discover new models on a schedule; stages, never publishes

| flag | what it does |
|---|---|
| `--list` | show what is staged and waiting |
| `--install` | print the scheduler fragment |
| `--every-hours EVERY_HOURS` | interval for --install (default 24) |
| `--limit LIMIT` | how many index entries to consider |
| `--max-add MAX_ADD` | cap per run |
| `--network` | allow network access (required) |
| `--json` | machine-readable output |

## Serve

### `onpar run`

serve a model here: resolve weights, launch, wait for healthy

| flag | what it does |
|---|---|
| `MODEL` | catalogue model id, e.g. qwen3-30b-a3b |
| `--quant QUANT` | force a quantisation; default is the best that fits |
| `--context CONTEXT` | context length, e.g. 8k, 32k |
| `--concurrency CONCURRENCY` | simultaneous requests to tune for (a server is not a single-stream benchmark) |
| `--host HOST` | bind address (loopback by default) |
| `--port PORT` | port the engine listens on (default 8000) |
| `--engine ENGINE` | force this engine rather than letting the planner pick one (e.g. ollama, which has no hardware signature to be auto-selected by) |
| `--tag TAG` | the Ollama tag to pull, e.g. llama3.1:8b-instruct-q8_0 — required with --engine ollama, since its registry names are not the catalogue's ids |
| `--thinking` | keep a reasoning model's thinking phase on (default: off for models whose chat template thinks first, e.g. Qwen3) |
| `--use-case USE_CASE` | what the traffic is; tunes the server for it (default: interactive chat) |
| `--structured-output` | requests carry response_format; the server must enforce it (constrained decoding) |
| `--dry-run` | print the plan and the exact command; start nothing |

### `onpar host`

where to run a model this machine cannot; free tiers first

| flag | what it does |
|---|---|
| `MODEL` | catalogue model id, e.g. deepseek-v3 |
| `--context CONTEXT` | context length, e.g. 8k, 32k |
| `--concurrency CONCURRENCY` | simultaneous requests |
| `--quant QUANT` | force a quantisation; default is the best that fits each shape |
| `--free-only` | only shapes that cost nothing |
| `--provider PROVIDER` | pick this provider instead of the cheapest that fits |
| `--write DIR` | emit the deploy artifact here |
| `--json` | machine-readable output |

### `onpar box`

build the OCI box: one artifact, every platform

| flag | what it does |
|---|---|
| `MODEL` | catalogue model id, e.g. qwen3-30b-a3b |
| `--write DIR` | emit the box here |
| `--context CONTEXT` | context length to tune for, e.g. 8k, 32k |
| `--concurrency CONCURRENCY` | simultaneous requests to tune for (a box is published for a fleet) |
| `--quant QUANT` | force a quantisation; default is the best that fits each host |
| `--receipt RECEIPT` | attach this proof; without it the box claims nothing |
| `--ref REF` | registry reference the printed push commands use |
| `--json` | the plan as JSON; nothing is written |

### `onpar cache`

what the engines downloaded, and what to evict

| flag | what it does |
|---|---|
| `ACTION` | omit to report; evict needs --yes before anything is deleted |
| `REPO` | repo to pin or unpin, e.g. org/Model-4bit |
| `--budget BUDGET` | cache budget, e.g. 200G; remembered once set |
| `--yes` | actually delete (evict prints otherwise) |
| `--json` | machine-readable |

### `onpar kernel`

scaffold a vLLM plugin and its proof plan

| flag | what it does |
|---|---|
| `NAME` | plugin name, e.g. fused-rmsnorm |
| `--kind KIND` | vLLM entry-point group |
| `--speedup SPEEDUP` | the speedup you claim |
| `--bit-identical` | claims byte-for-byte output |
| `--drift DRIFT` | what you expect to change, if not bit-identical |
| `--out OUT` | output directory (default: the plugin name) |

### `onpar measure`

measure decode throughput or behaviour under load, or refuse to

| flag | what it does |
|---|---|
| `--endpoint ENDPOINT` | an OpenAI-compatible base URL |
| `--model MODEL` | catalogue id, for the roofline comparison |
| `--engine ENGINE` | the engine behind the endpoint; with --model, a usable measurement is then remembered for `onpar crew` (it expires after 30 days) |
| `--served-model SERVED_MODEL` | the name the endpoint knows it by, when it differs from the catalogue id |
| `--samples SAMPLES` | timed requests; the median is reported |
| `--max-tokens MAX_TOKENS` | tokens to generate per request |
| `--context CONTEXT` | compare against the roofline at this context (e.g. 32k) instead of the context the samples actually ran at |
| `--warmup N` | decodes to run and discard before sampling, to reach thermal equilibrium. On hardware that throttles the first samples are the fastest, so a cold run measures the burst rate rather than what the machine sustains |
| `--quant QUANT` | quantisation the endpoint actually serves (q4, q8, ...); without it the roofline assumes the best fit, which may be a different model |
| `--concurrency CONCURRENCY` | concurrency for the roofline estimate; requests are still sent one at a time |
| `--load LEVELS` | load test instead: comma-separated concurrent streams per level (e.g. 1,4,16); reports TTFT and inter-token latency percentiles and goodput |
| `--requests REQUESTS` | with --load: requests per level (default 100; a p95 needs 100, a p99 500) |
| `--slo-ttft-ms SLO_TTFT_MS` | with --load: time to first token a request must meet to count (default 500) |
| `--slo-itl-ms SLO_ITL_MS` | with --load: mean time per token a request must meet to count (default 50) |
| `--out OUT` | write the measurement as JSON |
| `--json` | machine-readable output |

## Prove

### `onpar prove`

run the eval suite and print the verdict

| flag | what it does |
|---|---|
| `EVALSET` | path to an eval-set JSON file |
| `--candidate CANDIDATE` | the open model under test |
| `--incumbent INCUMBENT` | the model being replaced |
| `--issued ISSUED` | ISO date stamped on the receipt |
| `--bar BAR` | equivalence bar; a cluster moves only when the whole interval clears it |
| `--margin MARGIN` | with --incumbent-endpoint: how far below the incumbent's own repeatability the candidate may fall and still read as non-inferior, as a fraction (default 0.05, five points). Printed beside the bar; it changes no verdict unless --require-non-inferior is given |
| `--require-non-inferior` | with --incumbent-endpoint: a shape that clears the bar must also read non-inferior to the incumbent's own re-run at --margin. It can only hold traffic back, never move more; it changes the exit code, not the receipt |
| `--stop-early` | with --candidate-endpoint: stop asking about a shape once it is shown to be off par, at a 5%% chance of a false stop over the whole run. Saves requests on a failing candidate; never used to call a shape on par. Not available with a judge |
| `--out OUT` | write the receipt to this path |
| `--versus PREFIX` | a second build's recorded replies (PREFIX.candidate.jsonl from --resume); adds a paired report of the items the two builds disagree on. Reads the ledger only and never changes the verdict or the receipt |
| `--versus-name VERSUS_NAME` | label for the --versus build (default: the prefix's file name) |
| `--json` | print the receipt as JSON |
| `--candidate-endpoint CANDIDATE_ENDPOINT` | OpenAI-compatible base URL to collect the candidate's replies from, e.g. http://127.0.0.1:8000/v1 (from `onpar run`) |
| `--candidate-model CANDIDATE_MODEL` | model id to ask that endpoint for; defaults to --candidate |
| `--incumbent-endpoint INCUMBENT_ENDPOINT` | same, for the model being replaced |
| `--incumbent-model INCUMBENT_MODEL` | model id to ask that endpoint for; defaults to --incumbent |
| `--judge-endpoint JUDGE_ENDPOINT` | OpenAI-compatible base URL for the tier-3 judge. Only consulted where the deterministic graders could not decide, and never enough on its own to move traffic |
| `--judge-provider NAME` | ask a named provider for the tier-3 judgement: one of the names in `onpar providers`. Its key is read from the environment or the keychain. --judge-endpoint then overrides the provider's address |
| `--judge-model JUDGE_MODEL` | the judge's id. Required with --judge-endpoint and stamped on the receipt — an undisclosed judge makes every score it touched unauditable |
| `--judge-agreed JUDGE_AGREED` | how many of the sampled comparisons a human agreed with |
| `--judge-samples JUDGE_SAMPLES` | how many comparisons a human checked. Zero means the judge is UNMEASURED, which the report says out loud and the gate refuses to advance on |
| `--judge-sample LEDGER` | append every comparison the judge is shown, and its answer, to this JSONL ledger — then `onpar label LEDGER` to grade them blind |
| `--judge-labels LEDGER` | a ledger `onpar label` has worked through; the human-agreement rate is measured from it instead of typed with --judge-agreed/--judge-samples |
| `--replay-sessions` | also replay each multi-step agent session end to end against --candidate-endpoint, answering tool calls from the recording; a miss stops the session (never a live tool call) |
| `--candidate-provider NAME` | ask a named provider for the candidate's replies: one of the names in `onpar providers`. Its key is read from the environment or the keychain. --candidate-endpoint then overrides the provider's address |
| `--incumbent-provider NAME` | ask a named provider for the replies of the model being replaced: one of the names in `onpar providers`. Its key is read from the environment or the keychain. --incumbent-endpoint then overrides the provider's address |
| `--collect-workers COLLECT_WORKERS` | parallel requests while collecting |
| `--collect-timeout COLLECT_TIMEOUT` | seconds to wait for one reply |
| `--resume PREFIX` | record each reply to PREFIX.<side>.jsonl as it lands, and reuse what is already there. Collection is the only thing here that spends real money, and a run killed at 380 of 400 otherwise re-buys all 380. Nothing is written without this flag. |
| `--incumbent-cost INCUMBENT_COST` | what you spend on the incumbent per month, in dollars. Without it the report says the saving is unknown rather than guessing one — a fabricated saving is the single most damaging number here. |
| `--candidate-cost CANDIDATE_COST` | what the candidate would cost per month. `onpar fit` and `onpar host` both estimate this for self-hosting; pass the figure you believe. |
| `--traffic-window PERIOD` | how long the traffic was captured over, e.g. '14 days'. Captures carry no timestamps, so this is not derivable — and without it a monthly saving would be an extrapolation from an unknown period, which the receipt refuses to make. |
| `--fingerprints PROVE_FINGERPRINTS` | JSON file mapping model name to whatever identifies the weights you served — a digest, a revision, a build id. Recorded in the receipt so `onpar guard` can later detect a silent provider-side swap. Without it that check has nothing to compare against and cannot run. |

### `onpar label`

grade judged comparisons blind, to measure the judge

| flag | what it does |
|---|---|
| `LEDGER` | the JSONL written by `onpar prove --judge-sample` |
| `--limit LIMIT` | stop after this many labels |

### `onpar receipt`

render or verify a migration receipt

| flag | what it does |
|---|---|
| `--json` | machine-readable |
| `RECEIPT` | path to a receipt JSON file |
| `--against AGAINST` | a second receipt to verify this one against |

### `onpar brief`

render a receipt as a page you can send to someone who did not run it

| flag | what it does |
|---|---|
| `RECEIPT` | path to a receipt JSON file |
| `--out OUT` | write to this file instead of stdout |
| `--title TITLE` | heading for the page |

## Migrate and guard

### `onpar migrate`

walk the loop: distill, prove, and what the gate permits

| flag | what it does |
|---|---|
| `--candidate CANDIDATE` | the model being evaluated |
| `--incumbent INCUMBENT` | name of the model being replaced |
| `--candidate-endpoint CANDIDATE_ENDPOINT` | OpenAI-compatible base URL to collect the candidate's replies from |
| `--candidate-model CANDIDATE_MODEL` | model id to ask that endpoint for; defaults to --candidate |
| `--incumbent-endpoint INCUMBENT_ENDPOINT` | same, for the model being replaced |
| `--incumbent-model INCUMBENT_MODEL` | model id to ask that endpoint for; defaults to --incumbent |
| `--capture CAPTURE` | capture log (default: ~/.onpar/captures.log) |
| `--key KEY` | capture key (default: ~/.onpar/capture.key) |
| `--state STATE` | migration state file (default: ~/.onpar/migration.json) |
| `--gateway GATEWAY` | gateway base URL; take the stage and health from it instead of the state file |
| `--budget BUDGET` | total eval items to sample per pass |
| `--min-per-cluster MIN_PER_CLUSTER` | fewest items any cluster gets |
| `--bar BAR` | equivalence bar; a cluster moves only when the whole interval clears it |
| `--margin MARGIN` | with --incumbent-endpoint: how far below the incumbent's own repeatability the candidate may fall and still read as non-inferior, as a fraction (default 0.05, five points). Printed beside the bar; it changes no verdict unless --require-non-inferior is given |
| `--require-non-inferior` | with --incumbent-endpoint: a shape that clears the bar must also read non-inferior to the incumbent's own re-run at --margin. It can only hold traffic back, never move more; it changes an ADVANCE into a HOLD |
| `--candidate-provider NAME` | ask a named provider for the candidate's replies: one of the names in `onpar providers`. Its key is read from the environment or the keychain. --candidate-endpoint then overrides the provider's address |
| `--incumbent-provider NAME` | ask a named provider for the replies of the model being replaced: one of the names in `onpar providers`. Its key is read from the environment or the keychain. --incumbent-endpoint then overrides the provider's address |
| `--collect-workers COLLECT_WORKERS` | parallel requests while collecting |
| `--collect-timeout COLLECT_TIMEOUT` | seconds to wait for one reply |
| `--resume PREFIX` | record each reply to PREFIX.<side>.jsonl as it lands, and reuse what is already there. Collection is the only thing here that spends real money, and a run killed at 380 of 400 otherwise re-buys all 380. Nothing is written without this flag. |
| `--status` | where the migration is; runs nothing |
| `--step` | run one pass (the default) |
| `--install` | print a crontab fragment |
| `--every-hours EVERY_HOURS` | interval for --install (default 24) |
| `--json` | machine-readable |

### `onpar guard`

check whether a receipt still holds

| flag | what it does |
|---|---|
| `RECEIPT` | path to a receipt JSON file |
| `--traffic TRAFFIC` | JSON file of current cluster shares |
| `--fingerprints FINGERPRINTS` | JSON file of current model fingerprints |
| `--available AVAILABLE` | a candidate model that exists now (repeatable) |
| `--today TODAY` | ISO date to evaluate against (default: today) |
| `--fail-on FAIL_ON` | which findings exit nonzero. 'invalidating' (default): only what voids the proof — the model changed, or traffic moved outside the eval set. 'any': also age and new releases, for a release gate that should not deploy on an unreviewed proof. |
| `--json` | machine-readable output |

## Interfaces

### `onpar ui`

open the local app: explore, deploy, optimize, use, prove

| flag | what it does |
|---|---|
| `--host HOST` | loopback only; anything else is refused |
| `--port PORT` | local port for the page (default 7171, or a free one with --app) |
| `--no-open` | don't open a browser |
| `--app` | for a native window: print the address as one JSON line, stop when stdin closes |

### `onpar api`

serve crew runs over HTTP to a host platform; tokens required, moves no traffic

| flag | what it does |
|---|---|
| `ACTION` | omit to serve; token prints a new credential |
| `--tokens FILE` | JSON token file, mode 0600 (required) |
| `--root DIR` | state root, one directory per tenant (default ONPAR_HOME/api) |
| `--host HOST` | bind address; plain HTTP, so keep it on loopback |
| `--port PORT` | port to listen on (default 7272) |
| `--allow-host NAME` | also accept this exact Host header, e.g. the name a proxy forwards; repeatable |
| `--tenant TENANT` | with token: the tenant it belongs to |
| `--role ROLE` | with token: viewer (read) or operator (read and start runs) |
| `--name NAME` | with token: the caller's name in the audit log |

### `onpar desktop`

install the app (a native window on macOS, a launcher elsewhere)

| flag | what it does |
|---|---|
| `--port PORT` | port the launcher opens `onpar ui` on (default 7171) |

## Everything else

### `onpar cost`

a month at your provider beside a month on a machine

| flag | what it does |
|---|---|
| `MODEL` | the open model you would run |
| `--provider PROVIDER` | who you pay now, from `onpar providers` |
| `--provider-model PROVIDER_MODEL` | the model you pay for, by the provider's own id |
| `--mtok-in MTOK_IN` | million input tokens a month |
| `--mtok-out MTOK_OUT` | million output tokens a month |
| `--context CONTEXT` | context per request |
| `--concurrency CONCURRENCY` | requests at once |
| `--quant QUANT` | precision to size at (q4, q8, ...) |
| `--paid PAID` | what this machine cost, in dollars |
| `--months MONTHS` | months you will keep it |
| `--watts WATTS` | its power while busy |
| `--kwh KWH` | what a kWh costs you, in dollars |
| `--prices FILE` | your own price rows, used before onpar's |
| `--json` | machine-readable |

### `onpar mcp`

add onpar to your coding agent, or take it out

| flag | what it does |
|---|---|
| `ACTION` | list the agents onpar knows; add its MCP server to one, or remove it |
| `--client NAME` | the agent; without it nothing is written |
| `--print` | show the change, write nothing |
| `--allow-local-actions` | let the agent start and stop a model here, each time naming model and size |
| `--json` | with list: machine-readable |

### `onpar providers`

the model providers onpar can call, and their prices

| flag | what it does |
|---|---|
| `ACTION` | check sends one short prompt to one provider; list contacts nobody |
| `PROVIDER` | with check: which one |
| `--model MODEL` | with check: the model to ask |
| `--endpoint ENDPOINT` | with check: another address for it |
| `--stream` | with check: read the answer as a stream |
| `--timeout TIMEOUT` | with check: seconds to wait |
| `--prices FILE` | your own price rows, used before onpar's |
| `--json` | machine-readable |

### `onpar scan`

find where a codebase calls a closed model

| flag | what it does |
|---|---|
| `PATH` | a folder or a file (default: here) |
| `--all` | list every finding, not the first eight |
| `--json` | machine-readable |

