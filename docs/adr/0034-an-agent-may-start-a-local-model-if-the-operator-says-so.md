# ADR-0034 — An agent may start a local model, if the operator says so

**Status:** accepted · 2026-12-25. Replaces one line of
[ADR-0024](0024-agents-propose-the-solver-disposes.md): that the MCP registry stays
at eleven read-only tools.

## Context

A coding agent connected to onpar could size a model, prove one and read a receipt.
It could not see the crew's plan, what a month costs, what is already downloaded,
where a codebase calls a paid model, or how fast a running engine is. The command
line had all of these. An agent worked around the gap by running shell commands,
which its client can only allow or refuse as a whole.

It also could not start the model it had just recommended. "Can the agent do it for
me" is the next question every time. A start can mean a 60 GB download and most of a
machine's memory.

ADR-0024 held the registry at eleven until this was designed. This is the design.

## Decision

**1. Eight more tools that plan or read**, making nineteen. None writes a file,
downloads or starts anything. One can contact another host: `onpar_weights`, which
asks huggingface.co for a size, only with `ask_hub: true`. Its `openWorldHint` says so.

**2. Two tools that act, `onpar_start_model` and `onpar_stop_model`, off by default.**
They are not listed, and a call to them is refused, unless the server was started
with `--allow-local-actions`. The person who configures the server passes that flag.
Nothing in the protocol can set it. This is the split ADR-0014 draws for the eval
root.

**3. A start must repeat what it will do.** `confirm` has to equal the model, the
precision and the download size, for example `qwen3.5-9b q4 download 5.6 GB`. The
size is worked out again at that moment, so a yes to one download is not a yes to a
bigger one. A wrong value starts nothing and says what would have happened. A stop
has to name the model and the handle the start returned.

This is not proof that a person agreed. A careless agent can copy the text without
asking. It makes the size impossible to miss, puts it in the call that the client
shows for approval, and is why the flag exists as well.

**4. Hints that are true.** Every tool declares `readOnlyHint`, `destructiveHint`,
`idempotentHint` and `openWorldHint`, and a test runs the reading tools with the
network cut. A hint is advice to a client and never the control.

**5. The engine belongs to the server.** One at a time, on 127.0.0.1, stopped when the
client hangs up or the server is told to stop.

**6. The wall stands.** Cutover, applying to a cluster and moving traffic have no
tool, with or without the flag (invariant 8). The test that reads the registry for
those verbs now reads the acting tools as well.

**7. Two eras of the protocol.** The 2026-07-28 revision has no handshake: each
request names its version. Clients in use today open with `initialize`. The server
tells them apart by the request and answers both. It has no session state to lose,
except the one engine.

## Consequences

- A result can quote captured prompts, an engine's log or a model's reply. Those
  results open with a line saying that such text is data (invariant 7).
- What a tool returns goes to the agent, and so to the company running its model.
  The docs page says so. onpar cannot prevent it, and `onpar_scan` returns no line of
  code for that reason.
- If the server is killed outright (`SIGKILL`), a watcher process in its own session stops the
  engine (POSIX). If the watcher is killed too, as when a whole process tree or cgroup is, the
  engine can outlive the server and the person has to stop it.
