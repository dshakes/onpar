# Check it yourself

You should not have to believe any of this. Every claim below says how it was checked, links to the evidence, and names its limit. onpar is a beta. It has no users yet.

## In plain words

> **What it does to your computer.** `pip install onpar` adds one small Python program. It does nothing until you type `onpar`. It does not start with your computer.
>
> **What it downloads.** Planning downloads nothing. If you choose to start a model, the engine downloads that model from huggingface.co. The models that fit a 128 GB Mac are between about 4 GB and 66 GB. The app shows the size before you agree.
>
> **What it costs.** Nothing. onpar is open source under the Apache-2.0 licence. Each model has a licence of its own, shown beside its name. You pay for your own electricity, or for a rented computer if you rent one.
>
> **How to stop it.** Press Ctrl-C in the window where it runs, or press Stop in the app. The model stops with it.
>
> **How to remove it.** `pip uninstall onpar`, then delete the folders listed under [What is kept on your disk](#what-is-kept-on-your-disk).

## Every claim, and how it was checked

<!-- gen:ledger -->
### Measured: 11

It was run on a real computer. The evidence is the recording, unless the limit says otherwise.

| Claim | Evidence | When and where | Limit |
|---|---|---|---|
| 32 requests at once came back at 1,006 tokens a second | [10-load.txt](guide/_runs/aws-l40s-2026-12-25/10-load.txt) | 2026-12-25, NVIDIA L40S on EKS | One model, Qwen3.5 9B on vLLM. One short prompt, answers of at most 128 tokens. Long prompts will be slower. |
| The model took 17.6 GiB and its conversations 5.2 GiB, of 44.4 GiB | [07-vllm-memory.txt](guide/_runs/aws-l40s-2026-12-25/07-vllm-memory.txt) | 2026-12-25, NVIDIA L40S on EKS | One model. This is what vLLM reported, not a reading by onpar. |
| The corrected plan promised 8 requests and vLLM had room for 15.02 | [63-vllm-memory.txt](guide/_runs/aws-second-run-2026-12-25/63-vllm-memory.txt), [07-vllm-memory.txt](guide/_runs/aws-l40s-2026-12-25/07-vllm-memory.txt) | 2026-12-25, NVIDIA L40S on EKS | The first plan promised 8 and had room for 4.92. It was wrong, and that recording is kept. |
| SGLang serves the same model at 1,003.7 tokens a second | [45-load.txt](guide/_runs/aws-l40s-2026-12-25/45-load.txt), [44-sglang-memory.txt](guide/_runs/aws-l40s-2026-12-25/44-sglang-memory.txt) | 2026-12-25, NVIDIA L40S on EKS | Not repeated since the sizing was corrected. |
| Four small GPUs together reached 881 tokens a second | [74-multi-load.txt](guide/_runs/aws-second-run-2026-12-25/74-multi-load.txt), [73-multi-memory.txt](guide/_runs/aws-second-run-2026-12-25/73-multi-memory.txt) | 2026-12-25, 4x NVIDIA L4 on EKS | One model, one machine. Two copies on two machines have not been run. |
| The app starts, times and stops a model on a Mac | [app-2026-12-25.txt](guide/_runs/app-2026-12-25.txt), [app-run-measure.txt](assets/demos/app-run-measure.txt), [measure.txt](guide/_runs/measure.txt) | 2026-12-25, Apple M4 Max, 128 GB | One Mac. No speed timed on it counts yet: onpar marked every one, here and in measure.txt, as not a measurement, because the replies disagreed or the Mac was busy. |
| One of seven tasks passed, so 20% of the requests may move | [prove.txt](guide/_runs/prove.txt), [receipt.txt](guide/_runs/receipt.txt), [figures.json](guide/_runs/figures.json) | 2026-12-25, Apple M4 Max, 128 GB | The requests come from a script, not from customers. The one pass would not survive a correction for testing seven tasks. |
| The gateway adds 0.07 ms at the 95th percentile | [latency.rs](../onpar-gateway/tests/latency.rs), [20-prd.md](20-prd.md) | one computer, over loopback | A lower bound: there was no real network. The figure is written in the requirements page. No saved recording holds it, but the test measures it again. |
| Sizing and planning send nothing out, in the terminal or the app | [demo-egress.txt](guide/_runs/demo-egress.txt), [egress_check.py](../tools/egress_check.py) | 2026-12-25, Apple M4 Max, 128 GB | Eleven commands and the app, on macOS. Starting a model already on disk was checked for MLX, llama.cpp and Ollama, not for vLLM or SGLang. The Linux method has not been run. |
| An agent can start and stop a model here, only if you allow it | [mcp-start.txt](guide/_runs/mcp-start.txt), [test_mcp_protocol.py](../tests/test_mcp_protocol.py) | 2026-12-25, Apple M4 Max, 128 GB | One model already on disk, on MLX, called by a script. The speed it read was refused, because the computer was busy. |
| A coding agent can take a new person to a proof plan | [agent-onboarding.txt](guide/_runs/agent-onboarding.txt), [test_journey.py](../tests/test_journey.py) | 2026-12-25, Apple M4 Max, 128 GB | Three runs: Claude Code twice, Gemini CLI once. One started a model that was already on disk, and its speed was refused because the computer was busy. None proved anything on real requests, and no new user has tried it. |

### Computed estimate: 4

Arithmetic. It has not been checked by running it.

| Claim | Evidence | When and where | Limit |
|---|---|---|---|
| 19 of 28 models fit this Mac, at 32k context and 8 at once | [fit.txt](guide/_runs/fit.txt), [models.json](../src/onpar/models.json) | 2026-12-25, Apple M4 Max, 128 GB | Arithmetic. Most of those models have not been loaded. |
| The ~tok/s figures | [fit-explain.txt](guide/_runs/fit-explain.txt), [fit.py](../src/onpar/fit.py) | 2026-12-25, Apple M4 Max, 128 GB | A ceiling worked out from memory speed. onpar measure gives you the real figure. |
| Will it fit, for 48 machines | [fit-explorer.json](../site/assets/fit-explorer.json), [site_data.py](../tools/site_data.py) | arithmetic only | Three NVIDIA setups and one Mac have been run. The rest are sums. |
| A saving of $2,506 to $2,530 a month | [cost.py](../src/onpar/prove/cost.py), [test_cost.py](../tests/test_cost.py) | arithmetic only | An example with made-up costs. Nobody has saved this. |

### Tested on stubs only: 10

An automated test checks it, against test servers or made-up input.

| Claim | Evidence | When and where | Limit |
|---|---|---|---|
| onpar installs, sizes a model and answers an agent on Linux, macOS and Windows | [smoke.py](../tools/smoke.py), [ci.yml](../.github/workflows/ci.yml) | in the test suite | GitHub-hosted runners with no GPU. No model is started. Windows cannot start one yet, and the compiled capture and proof packages are not built for it. |
| Traffic goes back by itself when the open model fails or slows | [auto_rollback.rs](../onpar-gateway/tests/auto_rollback.rs), [ADR-0030](adr/0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else.md) | in the test suite | Test servers that fail on purpose. A drop in answer quality does not trigger it. |
| Traffic moves in steps, and a person approves each increase | [test_migrate.py](../tests/test_migrate.py), [control.rs](../onpar-gateway/tests/control.rs) | in the test suite | No real service has been moved. |
| Emails, phone and card numbers are struck out before anything is saved | [capture.rs](../onpar-gateway/tests/capture.rs), [redact.rs](../onpar-gateway/src/capture/redact.rs) | in the test suite | Patterns only. Names, postal addresses and free-form secrets can pass. |
| The saved requests are encrypted | [capture.rs](../onpar-gateway/tests/capture.rs), [SECURITY.md](../SECURITY.md) | in the test suite | The key is in the same folder. Someone who can read both can read the requests. |
| No agent tool can move traffic | [test_agent_surfaces.py](../tests/test_agent_surfaces.py), [test_mcp_resources.py](../tests/test_mcp_resources.py) | in the test suite | An agent that can type in your terminal can run the same commands you can. |
| The command onpar writes keeps working without onpar | [vllm.rs](../onpar-core/src/runtime/vllm.rs), [06-cmd.txt](guide/_runs/aws-l40s-2026-12-25/06-cmd.txt) | in the test suite | vLLM and SGLang started from the printed command. No recording removes onpar first. |
| Looking at the results many times does not raise the error rate | [test_migrate.py](../tests/test_migrate.py), [ADR-0021](adr/0021-an-advance-pays-for-every-look.md) | in the test suite | A simulation of thirty looks. |
| The model you pay for now can come from sixteen kinds of API | [test_providers.py](../tests/test_providers.py), [50-providers.md](guide/reference/50-providers.md), [providers-live.txt](guide/_runs/providers-live.txt) | in the test suite | Four have answered one real short prompt, plain and streamed: openai, openai-responses, anthropic, gemini. The rest have never been sent a request. All sixteen are tested against a local server that replays the documented reply: openai, openai-responses, anthropic, gemini, vertex, bedrock, azure, mistral, cohere, xai, deepseek, groq, together, fireworks, openrouter, compatible. |
| onpar adds itself to twelve coding agents | [test_clients.py](../tests/test_clients.py), [mcp-install.txt](guide/_runs/mcp-install.txt), [mcp-inspector.txt](guide/_runs/mcp-inspector.txt), [agents-live.txt](guide/_runs/agents-live.txt) | in the test suite | The files were written in temporary folders, in the shape each project documents. Six agents have called a tool on the installed server from the inside, once each: Claude Code, Gemini CLI, Codex, OpenCode, Copilot CLI and Continue. The other six are desktop apps and have not: Cursor, Claude Desktop, VS Code, Windsurf, Zed and Cline. |

### Not verified: 6

Nobody has checked it.

| Claim | Evidence | When and where | Limit |
|---|---|---|---|
| It works on a real company's requests | [95-ga-readiness.md](95-ga-readiness.md) | not run | Never tried. This is the largest gap. |
| AMD, Intel and Google TPU plans are right | [95-ga-readiness.md](95-ga-readiness.md) | not run | They are sized. None has been run. |
| llm-d, vLLM-TPU and Ollama work as planned | [95-ga-readiness.md](95-ga-readiness.md) | not run | Three of the seven engines. The other four have run. |
| The app works on Windows, on Linux, and for someone using a screen reader | [95-ga-readiness.md](95-ga-readiness.md), [browser-accessibility.md](browser-accessibility.md) | not run | A person has used it on one Mac. CI starts its server on Linux and Windows and asks it one question; nobody has opened the page there. Scripts have checked it in three browser engines. No person using a screen reader has. |
| The Intel Mac package works | [95-ga-readiness.md](95-ga-readiness.md), [release.yml](../.github/workflows/release.yml) | not run | It is built on another kind of Mac and has never been run on Intel. |
| Five of the 28 catalogue models are described correctly | [models.json](../src/onpar/models.json), [95-ga-readiness.md](95-ga-readiness.md) | not run | glm-5.2, kimi-k2.7-code, kimi-k3, deepseek-v4-pro and minimax-m3. |
<!-- /gen:ledger -->

The table is drawn from [`claims.json`](assets/trust/claims.json). A test fails if a file it points to is missing.

## Check it in five minutes

### 1. Run it

```bash
python3 -m venv try-onpar && . try-onpar/bin/activate
pip install onpar
onpar
```

Choose a goal. You get a plan for your computer and a list of what is not proven. Nothing is downloaded or started.

### 2. Do one sum by hand

```bash
onpar fit --explain qwen3-30b-a3b --context 32k --concurrency 8
```

It prints 98,304 bytes for each token of conversation. Multiply by 32,768 tokens and by 8 people. Divide by 1,073,741,824. You get 24.0 GB, the figure on the screen. The 98,304 comes from the model's own [config.json](https://huggingface.co/Qwen/Qwen3-30B-A3B/blob/main/config.json): 48 layers x 2 x 4 heads x 128 x 2 bytes.

The speed on the last lines is an estimate, and says so.

### 3. Cut the network and run it again

On a Mac, this runs one command with every connection outside your computer refused by the system:

```bash
sandbox-exec -p '(version 1)(allow default)(deny network-outbound (remote ip))' onpar fit
```

On Linux, this runs it in a network of its own, with nothing in it:

```bash
unshare -rn onpar fit
```

Both should print the same list as before. That proves the command does not need the network. It does not prove that it never tries. For that, run the longer check from a copy of the source:

```bash
git clone https://github.com/dshakes/onpar && cd onpar
python3 tools/egress_check.py --with llama-3.1-8b
```

It cuts the network, sends every request to a listener that writes down the address and refuses, and runs eleven commands and the app. Then it runs one command that does use the network, to show that the listener notices.

[The recorded result](guide/_runs/demo-egress.txt), on a Mac on 2026-12-25:

- The eleven commands asked for nothing. Neither did the app when it opened and planned a goal.
- Starting a model on MLX from a copy already on the disk asked for nothing. Before 1.8.0 it asked for huggingface.co: MLX checks the repo at start. onpar now starts MLX with `HF_HUB_OFFLINE=1` when a complete copy is on disk.
- The model answered a prompt, and nothing was asked for.
- The command that was meant to use the network was caught.

It cannot list requests from a program that is not Python and ignores the proxy settings. Such a program is still cut off. **The Linux method has not been run**, because Docker was not answering on the machine used.

## When onpar uses the network

There is no telemetry, no update check and no account. These are all the cases found by reading the code. Nothing else in it opens a connection to another computer.

| When | Where to | What is sent | Code |
|---|---|---|---|
| You install or upgrade it | PyPI, npm or Homebrew | what your installer sends | your installer |
| You start a model whose download name is not yet known, in the app or with `onpar run` | huggingface.co | the model's name | [`launch.py`](../src/onpar/launch.py), `hf_exists` |
| The app shows how big a download is | huggingface.co | the model's name | [`app.py`](../src/onpar/app.py), `weights` |
| The engine loads a model, even one already on your disk | huggingface.co | decided by the engine, not by onpar | vLLM, SGLang, llama.cpp, MLX |
| `onpar box` pins a model's exact version | huggingface.co | the model's name | [`box.py`](../src/onpar/box.py), `hf_revision` |
| `catalog update`, `catalog-add`, `discover` and `watch`, only with `--network` | huggingface.co | model names | [`catalog_update.py`](../src/onpar/catalog_update.py), `http_fetch` |
| `onpar observe` runs | the provider you name | your app's requests, as they were | [`proxy.rs`](../onpar-gateway/src/proxy.rs) |
| The gateway sends a copy to the open model | the server you name | the same requests | [`proxy.rs`](../onpar-gateway/src/proxy.rs) |
| `onpar prove`, with or without a judge | the servers you name | your saved requests | [`collect.py`](../src/onpar/prove/collect.py) |
| `onpar distill --name-endpoint` | the server you name | samples of your saved requests | [`cli.py`](../src/onpar/cli.py), `_namer_from` |
| `onpar crew --brain-endpoint` | the server you name | your goal, and figures about your computer | [`crew.py`](../src/onpar/crew.py), `endpoint_brain` |
| `onpar measure` | the server you name | a fixed test prompt, or yours | [`measure.py`](../src/onpar/measure.py) |
| `onpar migrate --gateway` | the gateway you name | nothing of yours | [`gateway_read.py`](../src/onpar/gateway_read.py) |
| Anything with Kubernetes | your cluster | through your own `kubectl` | [`controller.py`](../src/onpar/k8s/controller.py) |

Two of these send your prompts somewhere: `prove` and `distill --name-endpoint`. If you name a server on the internet, they go there. Use a local one to keep them.

onpar keeps MLX off the network when the model is already on disk. That was checked with MLX only; for the other engines, set `HF_HUB_OFFLINE=1` yourself and check.

## What is not proven

Most of this will matter to you more than anything above.

- **No real company's requests.** Capture has met test servers and one script.
- **No real cutover.** The automatic way back has been tested only against servers built to fail. A drop in answer quality does not trigger it.
- **Two kinds of NVIDIA card, for one day.** No AMD, Intel or Google TPU. No run where llm-d shares traffic between machines.
- **Memory sums checked on few models.** Published speedups are not reproduced.
- **No speed timed on the Mac counts yet.** onpar times a model five times and refuses the result when the replies disagree by more than 20% or the computer is busy. Every timing recorded there was refused. [Watch it happen](https://dshakes.github.io/onpar/demos/#app-run-measure).
- **A person has used the app on one Mac only.** On Windows and Linux, CI starts its server and asks it one question; nobody has opened the page there. Windows cannot start a model. The app is not signed by Apple.
- **No person has tested this with a screen reader.** Scripts checked every page and the app in the engines behind Safari, Firefox and Chrome, and read what a screen reader is given. [What they found](browser-accessibility.md). Real Safari and real phones have not been used.
- **The job API has no TLS and no single sign-on.** Put your own in front of it.
- **One of the three AI reviewers cannot run.** An account setting blocks it. The pull requests say so.
- **The Intel Mac package has never run on an Intel Mac.**
- **One person builds this.** Nobody outside has audited it. If that person stops, you have the source and the licence.

[The full list, ranked, with what would close each one](95-ga-readiness.md).

## How it is built and checked

<!-- gen:tests -->
- **Tests.** 3,898 automated tests: 3,550 in Python and 348 in Rust. They run on every pull request. Most use made-up input. They show that the code does what its author meant, not that it suits you.
<!-- /gen:tests -->

- **Review.** AI agents review each pull request. A blocking finding fails a required check. A person merges. The agents are not independent auditors, and they have missed defects.
- **Licences.** onpar is [Apache-2.0](../LICENSE). `onpar fit` prints each model's licence and marks those with conditions.
- **Security.** Report a problem in private, through the repository's Security tab. [The policy](../SECURITY.md) lists what the code enforces and the limit of each item. Only the latest release gets fixes.

### What a release proves

The three Python packages are published from [one workflow](../.github/workflows/release.yml) with PyPI attestations, and the workflow checks that PyPI lists them for `onpar`. The npm package is published with provenance. The Homebrew formula pins the checksum of the source archive.

There is no list of components (SBOM). The files attached to a GitHub release have no signature. An attestation tells you which workflow built a file. It does not tell you the code is safe.

### What happens to your requests

Capture is off until you run `onpar observe`. Then, for each request, in this order:

1. The gateway strikes out emails, phone numbers, card numbers, US social security numbers, API keys, access tokens, IP addresses and private keys that it recognises.
2. If it cannot scan all the text, it drops the copy. Your app still gets its answer.
3. It encrypts what is left and writes it to one file.

It misses names, postal addresses and secrets with no fixed shape. The key is beside the file, so keep other people out of that folder.

### What is kept on your disk

| Folder | What is in it | When it appears |
|---|---|---|
| `~/.onpar/` | saved requests, their key, migration state, agent plans, app settings | when you run an agent, the app or `observe` |
| `~/.config/onpar/` | models you added to the list | when you use `catalog-add` or `watch` |
| `~/.local/state/onpar/` | the name of the download found for each model | when you start a model |
| `~/.cache/huggingface/hub/` | the models. Large, and shared with other AI tools | when an engine downloads one |
| `~/Applications/onpar.app` | the app | when you run `onpar desktop` |

`evalset.json` and `receipt.json` are written where you run the command. An eval set contains the redacted text of your requests, not encrypted.

To remove everything except the models:

```bash
pip uninstall onpar onpar-core onpar-gateway
rm -r ~/.onpar ~/.config/onpar ~/.local/state/onpar ~/Applications/onpar.app
```

`rm` complains about folders that were never made. That is fine. `onpar cache` lists the models on your disk and how big each one is. Look there before you delete any, because other tools may use them.
