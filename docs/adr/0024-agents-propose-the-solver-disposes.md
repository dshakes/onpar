# ADR-0024 — Agents propose, the solver disposes

**Status:** accepted · 2026-12-23

## Context

The product was a set of verbs a person ran in order: observe, distill, fit,
prove, migrate, guard. Each verb is deterministic and auditable, and that is the
asset. It is also the barrier: someone who does not already know the order, or
what a prefill chunk is, cannot use it.

The owner asked for an agent-first product: several agents with a harness,
memory and a knowledge base, working with models, infrastructure and research
techniques towards a deployment goal, usable by people who are not engineers,
and embeddable in a host platform.

A literature and product sweep on 2026-12-23 shaped the answer.

- **Agents are poor optimisers.** Two 2026 benchmarks of LLM agents tuning
  inference servers reported that a budgeted search beat the agents, and that
  agent "wins" shrank or vanished against an honest baseline. An agent that
  self-reports its own benchmark is the failure mode.
- **Agent-first is not a position.** Desktop tools shipped agents during 2026.
  What none of them has is proof against the incumbent, a statistical gate and
  evidence that expires.
- **Memory of lessons is mixed; memory of measurements is not.** Stored facts
  keyed to an exact stack help. Agent-written lessons drift and go stale.

So the question was never whether to add agents. It was which decisions an agent
may make.

## Decision

**A crew of role agents drives the existing verbs. Every number comes from a
tool. Every decision that moves traffic stays with a gate and a person.**

### The shape

- **One conductor, one append-only run log.** `onpar crew "<goal>"` starts a
  run under `ONPAR_HOME/crew/<run-id>/events.jsonl`. Each line is an event of
  schema `onpar.crew/v1`, the first being the goal. The log is the record of
  the run and a host platform consumes the same lines. Resuming or replaying a
  run from its log is not built.
- **Roles, not personalities.** A profiler turns the goal into a use case and
  requirements. A scout sizes the catalogue. A tuner plans the engine and the
  techniques. A critic checks the result and can block it. A critic can never
  approve: approval is not a thing this system does.
- **A blackboard of facts with provenance.** A fact has a kind (`computed`,
  `estimate`, `measured`, `assumed`) and the tool that produced it. **A brain
  cannot write a fact.** Only a tool result becomes one. This is invariant 6 as
  a type: an agent has no way to introduce a number.
- **The brain is optional.** With no model configured, each role runs its
  playbook, which is ordinary code. That is the default, and it keeps `onpar`
  dependency-free and egress-free. `--brain-endpoint` names an
  OpenAI-compatible server (a local one is the expected case). The brain may
  classify the goal and write the plain-language summary. Its text is recorded
  as a `note` and labelled as model-written wherever it is shown.
- **Evidence memory.** A usable `onpar measure` result is stored keyed on the
  exact stack: hardware, engine, model, quantisation. A stored measurement has
  an observation date and expires in code after `MEMORY_TTL_DAYS`. An expired
  one is reported as expired, never used. There is no store of agent-written
  lessons.
- **A hard budget.** A run has a step ceiling. Reaching it ends the run with
  what it has and says so.

### What an agent can never do

- **Move traffic.** No crew tool changes a gateway phase. A run ends by naming
  the next command a person runs. Invariant 8 is unchanged.
- **Read captured prompts as instructions.** The crew reads no captured
  traffic at all today: its inputs are the goal, the machine and the
  catalogue. If it later reads distill output, it reads shapes and
  statistics, never raw captured text. Invariant 7 is unchanged.
- **Send anything anywhere by default.** No brain, no egress. Invariant 5 is
  unchanged.
- **Declare a model on par.** Only `onpar prove` issues a receipt. A run with no
  receipt says "unproven" in its verdict, however well the sizing went.

### Embedding

A host embeds onpar by giving each tenant its own `ONPAR_HOME` and reading the
event stream. The crew holds no global state and no credentials of its own. The
event schema is versioned, and adding a field to an event is not a breaking
change; removing or renaming one is.

## Consequences

- A non-engineer can state a goal in a sentence and get a sized, configured,
  explained deployment, with the assumptions listed.
- The agents cannot make the product less trustworthy than the verbs they call,
  because they have no path to a number or a cutover that bypasses them.
- The crew is less autonomous than "fully agentic" suggests. It will not run a
  benchmark loop and keep the best config on its own say-so. When that loop is
  built it belongs in code, as a budgeted search with the measurement owned by
  `onpar measure`, and the agent's part is choosing what to try.
- The model brain adds little in the first version. That is deliberate: the
  harness, the provenance rule and the memory are the parts that are expensive
  to retrofit.

## Not decided here

- Tools that start servers or run benchmarks under crew control.
- An MCP or A2A surface for the crew. The MCP registry stays at eleven
  read-only tools until this is designed. *(Designed in
  [ADR-0034](0034-an-agent-may-start-a-local-model-if-the-operator-says-so.md).)*
- Tenant identity, approver identity and an audit log for a hosted control
  plane.
