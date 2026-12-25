# Say what you are building

Can you describe the workload in a sentence instead of filling in a form?

Type `onpar` with no verb and it asks what you want to build, then four agents plan
it: see [start with `onpar`](../start/10-install.md). `onpar build` is for refining a
description over several turns. It reads your sentence, works out what it can, and
shows a full plan straight away. Then it asks at most one question per turn, and only
a question whose answer would change the deployment.

That last rule is computed, not curated. There are three questions it can ask:
how many requests are in flight, how long the prompts are, and whether requests
share a long system prompt. Before asking one, the session re-plans under an
alternative answer. If both lead to the same
deployment, it stays silent and moves on. Your attention is
the thing a form wastes, and this spends it only where it buys a different
result.

Questions refine the answer. They never gate it. At every turn there is a usable
plan built from what you said plus assumptions it names, and you can stop and
take it.

## The run

One turn is one command, so a script or an agent can hold the conversation:

<!-- run: build -->

Every inference shows its evidence. `concurrency = 4` arrives with the words it
came from and the reasoning that turned 20 agents into 4 in flight. A misreading
is visible now, not in production. When a value is guessed rather than read, it
appears under `assuming:` instead, and the one question worth asking follows it,
marked with `?`.

The last two lines are the boundary. The session produces a command and a proof
plan. It does not run either, and nothing you say to it changes that.

## When it says no

`onpar build` never waits for input: each turn prints and exits, and the next one
continues from the saved state. A bare `onpar` asks only when both ends are a
terminal. In a script, a Dockerfile or a CI step it prints the machine and the
commands to run next, and exits. A command that waits forever for input in CI is
worse than either.

## The knobs that matter

- A flag states a value outright, and the session never asks about it again:
  `--concurrency`, `--context`, `--ttft-ms`, `--itl-ms`, `--prefix-sharing`,
  `--tool-calling`, `--structured-output`, `--thinking`.
- `--on PROFILE` plans for a hardware profile from `onpar where` rather than
  this machine.
- `--save PATH` writes the session state, and `--resume PATH` continues it in a
  later process. The whole state is JSON.
- `--json` returns the plan and the session state for a program. Over MCP,
  `onpar_build` does the same: pass back the `state` from one response to
  continue in the next.

Next: read [the receipt](../reference/20-receipt.md), the file the proof plan
ends in.
