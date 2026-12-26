#!/usr/bin/env python3
"""Write the three docs pages that are tables of what the code already knows.

docs/guide/agents/05-any-agent.md       from onpar.clients and tools/agent_files.py
docs/guide/reference/40-mcp-tools.md    from the MCP registry
docs/guide/reference/50-providers.md    from src/onpar/providers.json

python3 tools/agent_docs.py            # write
python3 tools/agent_docs.py --check    # exit 1 if a page is out of date
"""

# ruff: noqa: E501 (page templates)

from __future__ import annotations

import inspect
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

import agent_files  # noqa: E402

from onpar import clients, mcp, mcp_tools, providers  # noqa: E402

GUIDE = ROOT / "docs" / "guide"
MADE = "<!-- Made by tools/agent_docs.py from the code. Edit that, not this. -->"

# --------------------------------------------------------------------------- #
# MCP tools
# --------------------------------------------------------------------------- #

#: For inputs whose schema leaves the meaning to the name.
MEANS = {
    "context": "Context length, such as `8k`, `32k` or `128000`.",
    "concurrency": "Requests at once.",
    "model": "Catalogue model id.",
    "model_id": "Catalogue model id.",
    "ttft_ms": "Time-to-first-token budget, in milliseconds.",
    "itl_ms": "Budget for the gap between tokens, in milliseconds.",
    "samples": "Replies to time.",
    "prefix_sharing": "Fraction of prompt tokens shared across requests.",
    "machine": "A hardware profile id. Empty: this machine.",
    "description": "What you are building, in plain language.",
    "state": "The `state` object from the previous response.",
    "observed": "Measured reality, to compare with the plan.",
    "issued": "ISO date for the receipt.",
    "structured_output": "Whether requests carry `response_format`.",
    "min_per_cluster": "The smallest task shape worth scoring separately.",
    "workload": "The kind of work.",
    "candidate": "The open model under test.",
    "incumbent": "The model being replaced.",
    "bar": "Equivalence bar. A shape moves only when its whole interval clears it.",
}


def _kind(spec: dict[str, Any]) -> str:
    if "enum" in spec:
        return " or ".join(f"`{v}`" if v else "empty" for v in spec["enum"])
    kind = spec.get("type", "")
    text = " or ".join(kind) if isinstance(kind, list) else kind
    low, high = spec.get("minimum"), spec.get("maximum")
    if low is not None and high is not None:
        return f"{text}, {low} to {high}"
    return f"{text}, at least {low}" if low is not None else text


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _tool(name: str, func: Any, spec: dict[str, Any]) -> str:
    hints = spec["annotations"]
    out = [f"## {name}", "", f"**{hints['title']}.** {_cell(spec['description'])}", ""]
    reach = "May contact huggingface.co." if hints["openWorldHint"] else "Stays on this machine."
    out += [f"{'Reads only' if hints['readOnlyHint'] else 'Changes this machine'}. {reach}", ""]
    schema = spec["inputSchema"]
    if not schema["properties"]:
        return "\n".join([*out, "It takes no inputs.", ""])
    out += ["| Input | Type | Default | Meaning |", "|---|---|---|---|"]
    given = inspect.signature(func).parameters
    for field, about in schema["properties"].items():
        needed = field in schema.get("required", ())
        default = given[field].default if field in given else None
        shown = "" if needed or default in (None, "", inspect.Parameter.empty) else f"`{default}`"
        meaning = _cell(about.get("description") or MEANS.get(field, ""))
        if not meaning:
            raise SystemExit(f"{name}.{field}: say what it means, in the schema or in MEANS")
        kind = _kind(about) + (", required" if needed else "")
        out.append(f"| `{field}` | {kind} | {shown} | {meaning} |")
    return "\n".join([*out, ""])


def tools_page() -> str:
    reading = "\n".join(_tool(n, f, s) for n, (f, s) in mcp.TOOLS.items())
    acting = "\n".join(_tool(n, f, s) for n, (f, s) in mcp_tools.ACTIONS.items())
    return (
        f"""# MCP tools

{MADE}

Every tool `onpar-mcp` serves, with its inputs. What they are for, and the wall
around them, is on [for agents](../agents/10-mcp.md). Inputs are optional unless
marked required. Every tool also declares the shape of its result, which a client
reads from `tools/list`.

{len(mcp.TOOLS)} tools read or plan. {len(mcp_tools.ACTIONS)} more change this machine, and a client sees
those only when the server was started with `--allow-local-actions`
([ADR-0034](../../adr/0034-an-agent-may-start-a-local-model-if-the-operator-says-so.md)).

{reading}
# Only with --allow-local-actions

{acting}
Next: [the provider matrix](50-providers.md), every model API onpar can use as
the baseline.
""".replace("\n# Only with", "\n## Only with")
        .replace("## onpar_start_model", "### onpar_start_model")
        .replace("## onpar_stop_model", "### onpar_stop_model")
        .replace("#### ", "### ")
    )


# --------------------------------------------------------------------------- #
# Providers
# --------------------------------------------------------------------------- #

CAPTURES = {
    "openai_pair": "Chat Completions",
    "openai_responses": "Responses",
    "anthropic": "Messages",
    "gemini": "generateContent",
    "bedrock": "Converse, and the invocation log",
    "cohere": "Chat v2",
}


def _yes(value: bool | None) -> str:
    return {True: "yes", False: "no", None: "`?`"}[value]


def _usd(value: float | None) -> str:
    return "`?`" if value is None else f"${value:g}"


def providers_page() -> str:
    rows = providers.matrix()
    table = "\n".join(
        f"| [{r['name']}]({r['docs']}) | `{r['id']}` | yes | yes | {_yes(r['tools'])} "
        f"| {_yes(r['vision'])} | {_yes(r['stream_usage'])} "
        f"| {CAPTURES[r['capture_format']]} | {r['prices_verified']} of {r['prices']} |"
        for r in rows
    )
    keys = "\n".join(
        f"| `{r['id']}` | {', '.join(f'`{k}`' for k in r['key_env'])} "
        f"| {', '.join(f'`{s}`' for s in r['settings']) or 'nothing'} |"
        for r in rows
    )
    unknown = "\n".join(f"- **{r['name']}**: {_cell(u)}" for r in rows for u in r["unconfirmed"])
    notes = "\n".join(f"- **{r['name']}**: {_cell(r['notes'])}" for r in rows if r["notes"])
    prices = "\n".join(
        f"| `{p['provider']}` | `{p['model']}` | {_usd(p['input'])} | {_usd(p.get('cached'))} "
        f"| {_usd(p['output'])} | {p['verified'] or 'not verified'} | [page]({p['source']}) "
        f"| {_cell(p['note'])} |"
        for p in providers.prices("")
        if not p.get("yours")
    )
    return f"""# Provider matrix

{MADE}

Every model API onpar can use as the model you pay for now: as the baseline in
`onpar prove`, as the judge, and in `onpar cost`. `onpar providers` prints the same
table, and `--json` gives it to a program.

**Most rows are tested on stubs only.** Automated tests send each provider's request
to a server on this machine that replays the reply shown in that provider's
documentation. Four rows have also answered one real short prompt, plain and
streamed: `openai`, `openai-responses`, `anthropic` and `gemini`
([recording](../_runs/providers-live.txt)). Before you rely on one, send it one
short prompt with your own key:

```bash
onpar providers check NAME --model MODEL
```

## What works

| Provider | Name to use | Chat | Streaming | Tools | Images | Tokens counted in a stream | Log format read | Prices checked |
|---|---|---|---|---|---|---|---|---|
{table}

`?` means the documentation did not settle it.

## Keys

A key is read when a command names the provider, and only from the environment or,
on a Mac, from a keychain item with the service `onpar` and the provider's name as
the account. It is never written to disk, a log, a receipt or an error. No `.env`
or credentials file is opened. A key is not sent over plain `http` except to this
machine ([ADR-0033](../../adr/0033-one-provider-layer-and-a-key-only-when-named.md)).

| Name | Key, first one set wins | Also needs |
|---|---|---|
{keys}

## Use one

```bash
# collect the answers you get today, and compare a local model with them
onpar prove evalset.json --incumbent-provider anthropic --incumbent-model MODEL \\
    --candidate-endpoint http://127.0.0.1:8080/v1 --candidate-model MODEL

# what a month costs there, beside this machine
onpar cost qwen3.5-9b --provider anthropic --provider-model MODEL --mtok-in 50 --mtok-out 10
```

The first `prove` command sends your eval set to that provider and is billed. onpar sends nothing to
a provider you did not name.

One comparison, as it printed:

<!-- run: cost -->

## Prices

US dollars per million tokens. Each was read on the provider's own page on the date
shown. Prices change: check the page before you decide anything on them. A row that
could not be confirmed has no number.

Give your own with `--prices FILE` or `ONPAR_PRICES`: a JSON list of rows with
`provider`, `model`, `input` and `output`. Yours are used first, and are marked as
yours.

| Provider | Model | Input | Cached input | Output | Checked | Source | Note |
|---|---|---|---|---|---|---|---|
{prices}

## What differs between them

{notes}

## Not confirmed

{unknown}

## Logs you already have

`onpar distill --import FILE` also reads OpenAI and Anthropic batch files, and exports
from OpenTelemetry (GenAI spans), LangSmith, Langfuse, Helicone and LiteLLM. Text is
redacted before anything is stored, and a record that cannot be redacted is dropped.
The documentation of the last three shows no complete sample record, so those readers
were written from field lists and may need a fix for your export.

The capture gateway, `onpar observe`, records OpenAI Chat Completions,
OpenAI Responses and Anthropic Messages. For Gemini, Bedrock or Cohere in their own
format, import logs instead.

Next: [use onpar from your coding agent](../agents/05-any-agent.md).
"""


# --------------------------------------------------------------------------- #
# Coding agents
# --------------------------------------------------------------------------- #


def _block(c: clients.Client) -> str:
    # What a machine without onpar installed would get. Not this machine's own path.
    command = ["uvx", "--from", "onpar", "onpar-mcp"]
    where = "./" if c.project else "~/"
    path = where + "/".join(c.path)
    out = [f"### {c.title}", "", "```bash", f"onpar mcp install --client {c.id}", "```", ""]
    if own := clients.own_command(c, command):
        out += ["Or with its own command:", "", "```bash", own, "```", ""]
    mac = f" (on a Mac, `~/{'/'.join(c.mac)}`)" if c.mac else ""
    out += [f"Or by hand, in `{path}`{mac}:", "", f"```{'toml' if c.toml else 'json'}"]
    out += [clients._nested(c, c.entry(command)), "```", ""]
    if c.note:
        out += [c.note, ""]
    return "\n".join([*out, f"From [its documentation]({c.source}).", ""])


def agents_page() -> str:
    blocks = "\n".join(_block(c) for c in clients.CLIENTS)
    refused = "\n".join(f"- {why}" for why in clients.NOT_SUPPORTED.values())
    folders = "\n".join(
        f"| {agent} | `{at}` | [documentation]({doc}) |" for agent, at, doc in agent_files.FOLDERS
    )
    rules = "\n".join(
        f"| {agent} | `integrations/{folder}/` | `{at}` |"
        for folder, agent, at, _, _ in agent_files.RULES
    )
    return f"""# Use onpar from your coding agent

{MADE}

Any coding agent can drive onpar, whichever company made it. There are two parts, and
either works alone. The **tools** let the agent size, plan, scan and prove. The
**skills** tell it when to, and what never to do.

## Add the tools

See which agents are on this machine, look at the change, then make it:

```bash
onpar mcp                                        # the agents onpar knows
onpar mcp install --client cursor --print        # show the change, write nothing
onpar mcp install --client cursor                # make it
onpar mcp uninstall --client cursor              # take it out again
```

Without `--client` nothing is written. The file is backed up beside itself first, your
other servers are left alone, and a file onpar cannot parse is not touched. Running it
twice changes nothing.

The app shows the same change with a button, on its Home page. `onpar` offers it after a
plan ([recording](../_runs/start-agent.txt)). `onpar doctor` says which agents have onpar
and whether it still works ([recording](../_runs/doctor-agents.txt)).

Then tell your agent: *“{clients.SAY}”* It calls
`onpar_next`, which gives it one step at a time: a plan, the size, a start if you allow
it, a measured speed, the cost, and how to prove it on your own requests. Here are
[three real runs](../_runs/agent-onboarding.txt). In a client that lists MCP prompts, pick
`get-started`.

## What the agent can and cannot do

By default every tool reads or plans. Add `--allow-local-actions` to the install
command if you want the agent to be able to start and stop a model on this machine.
Even then, each start has to repeat the exact model and download size, which the agent
gets by looking it up and is told to show you first.

No tool moves production traffic, with or without that flag.

What a tool returns goes to your agent, and so to the company that runs its model. That
includes prompts from an eval set or a capture log. If those may not leave, use the
command line, or an agent running on a local model.

Set `ONPAR_EVAL_ROOT` to a folder that holds only eval sets and receipts. It is the
folder the agent's tools may read from, and without it that is wherever the server was
started, which can be a whole project or your home directory.

## Agent by agent

`uvx` runs onpar without installing it. If `onpar-mcp` is on your PATH, `onpar mcp
install` writes its full path instead. File locations were read from each project's
documentation on {clients.CHECKED}. The writer is tested in temporary folders. The
server was driven by the MCP Inspector ([transcript](../_runs/mcp-inspector.txt)) and by a
script that calls every tool ([transcript](../_runs/mcp-session.txt)). Six of the agents
below have called it from the inside, once each: Claude Code, Gemini CLI, Codex, OpenCode,
Copilot CLI and Continue ([recording](../_runs/agents-live.txt)). The desktop apps have not. Claude Code lists the entry onpar wrote, and stopped there at its own
question about trusting the folder.

{blocks}
### Not set up by onpar

{refused}

## Add the skills

`skills/onpar` says how to answer "what can I run" and "is it good enough".
`skills/onpar-migrate` takes a codebase off a closed model: find the calls, prove a
replacement, prepare a diff, stop. Copy both folders from
[the repository](https://github.com/dshakes/onpar/tree/main/skills) to where your agent
looks:

| Agent | Put them in | |
|---|---|---|
{folders}

Some agents take rule files instead. These hold the same text:

| Agent | Copy | To |
|---|---|---|
{rules}

For an agent that reads `AGENTS.md`, paste in `integrations/agents-md/AGENTS.md`.

## Try it

Ask your agent:

- "What can this machine run for a support chatbot with 20 people?"
- "Find every call to a paid model in this repository."
- "Does receipt.json still hold?"

The second question runs `onpar scan`. Here it is on a small test project:

<!-- run: scan -->

An agent that reads the web can start from
[llms.txt](https://dshakes.github.io/onpar/llms.txt), or take every page at once from
[llms-full.txt](https://dshakes.github.io/onpar/llms-full.txt).

Next: [what an agent may call](10-mcp.md), written for the agent itself.
"""


def pages() -> dict[Path, str]:
    return {
        GUIDE / "agents" / "05-any-agent.md": agents_page(),
        GUIDE / "reference" / "40-mcp-tools.md": tools_page(),
        GUIDE / "reference" / "50-providers.md": providers_page(),
    }


def main(argv: list[str]) -> int:
    stale = [p for p, t in pages().items() if not p.is_file() or p.read_text() != t]
    names = ", ".join(p.relative_to(ROOT).as_posix() for p in stale)
    if "--check" in argv:
        print(f"out of date: {names}" if stale else "agent docs are current")
        return 1 if stale else 0
    for p in stale:
        p.write_text(pages()[p])
    print(f"wrote {names}" if stale else "nothing to write")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
