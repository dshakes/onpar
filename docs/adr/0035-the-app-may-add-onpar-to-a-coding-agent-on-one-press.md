# ADR-0035 — The app may add onpar to a coding agent, on one press

**Status:** accepted · 2026-12-25. Adds to
[ADR-0032](0032-the-desktop-app-is-a-control-room-not-a-chat-product.md) and
[ADR-0034](0034-an-agent-may-start-a-local-model-if-the-operator-says-so.md).

## Context

A coding agent can drive onpar through MCP, but a new person had to find that out from
a docs page. The guided start, the app and `onpar doctor` never said so. And an agent
that had the tools was given nineteen of them and no order to call them in.

Telling an agent about onpar means writing a settings file that belongs to another
program. In the terminal, `onpar mcp install --client NAME` does that when a person
types it. The app is a page in a browser. A page that writes such a file is a new power,
because the file names a command that the other program will run.

## Decision

**1. The app and the guided start may add onpar to a coding agent.** They call the same
code as the command: the same refusals, the same backup, the same result on a second
run.

**2. Only on an explicit press, after the change is on screen.** The person sees the
path and the diff first. The page sends both back with the press. The server works the
change out again, and if either differs it writes nothing and answers 409 with the new
one. A yes to one change is not a yes to another. The guided start shows the same two
things and asks once. Its default is no.

**3. Only a fixed set of files.** The request names a client from a table in the code.
It cannot name a path, a command or an argument. A name outside the table is a 400. So is a
client whose file lives in each project (VS Code, Continue), because the app has no
project: the page gives the command to type instead.

**4. Never with local actions.** The app and the guided start always write the server
that reads and plans. No field turns `--allow-local-actions` on. A person who wants an
agent to start models types that flag.

**5. Every rule for a state-changing request holds**: POST only, the session token, the
exact `Host`, this page's own `Origin`, JSON only, the size limit. One write at a time.

**6. What the page can read about the file is small**: whether onpar is in it, and the
lines onpar would change. Other servers in that file, and their keys, are not sent.
Paths have the home folder shortened.

**7. One tool says what is next.** `onpar_next` returns the state of this machine and
the one next tool with its arguments: goal, size, start, measure, cost, proof. It works
that out from the machine and from what this server's tools last returned, never from
the conversation. It calls nothing. The start step gives the arguments without `confirm`
and says to ask the person, so ADR-0034 is unchanged. It ends at a proof plan, and says
that moving traffic is a person's decision (invariant 8).

**8. A script or an agent is never asked a question.** Without a terminal, with `--json`,
or when the agent's own environment variable says an agent ran it, `onpar` prints what
it found and the command to run. It writes nothing.

## Consequences

- Another program running as the same person could already write these files. This adds
  no power to it. It could also read the token from the browser, as before.
- An agent sees one more tool. `onpar_next` can ask a server on this machine for its
  model's name, only when it is given an address, and only a loopback one.
- `onpar_next` forgets its progress when the server restarts. It then repeats a step.
- `onpar doctor` reports a broken entry in an agent's file. It does not change the exit
  code, because onpar itself still works.
- Recognising an agent depends on variables those programs set and can rename. If one
  is missed on a terminal, it gets the questions a person gets.

## References

- `src/onpar/clients.py`, `src/onpar/journey.py`, `src/onpar/app.py`
- `tests/test_app_connect.py`, `tests/test_journey.py`, `tests/test_start.py`
