# Which optimisation applies to your kind of work?

Does a voice assistant want the same settings as a nightly batch job? No.

onpar knows nine **use cases**: `chat`, `rag` (answering from retrieved documents),
`agent`, `extraction`, `batch`, `completion` (code autocomplete), `voice`,
`embeddings` and `reasoning`. For each, a table in `src/onpar/techniques.py` gives
every technique a verdict.

| Verdict | Meaning |
|---|---|
| `apply` | a sensible default, still behind your quality gate |
| `measure first` | it may help or harm; test it |
| `avoid` | leave it out |

Each carries its **basis**: `measured on this workload`, `measured on an adjacent
workload`, or `engineering judgement`. "Measured" means someone published a
measurement. onpar has reproduced none of them.

## One worked example

Run on 2026-12-25 on an Apple M4 Max with 128 GB. This is an excerpt:

```text
$ onpar advise --use-case agent

  ASSUMED FOR agent

  · tool calling on: agent loops call tools
  · prefix sharing assumed 0.9: an agent sends its instructions and history again on every step. Nobody measured yours; `onpar distill` does, and `onpar advise --prefix-sharing` takes it

  TECHNIQUES FOR agent   (literature sweep 2026-12-23; none reproduced by onpar)
    A verdict is where to start, not a forecast. Measure and prove on your own traffic.

    apply         Prefix caching
        measured on this workload; planner sets prefix_reuse. On wherever the engine has it. For retrieval the hit rate is low unless the stable part of the prompt comes first.
    apply         Stable-first prompt ordering
        measured on this workload; not a flag. A client change: system prompt and tool schemas first, volatile text last, append-only history. The cache cannot reuse what moves.
    measure first Speculative decoding
        measured on an adjacent workload; planner sets speculative. A trained drafter where one exists for the model, prompt-lookup drafting for output that copies its input. Benchmark on against off at your concurrency.
    avoid         3-bit or lower weights
        measured on this workload; not a flag. Nothing to do: the planner never selects these.
```

Read the assumptions first. The 0.9 stays an assumption until `onpar distill` has
read your captured traffic. Lines that say `not a flag` are work for you.

## What a use case changes

`--use-case` fills in requirements you left unset, and prints each one. `agent`
turns on tool calling and assumes 90% prefix sharing. `extraction` turns on
structured output. `voice` and `completion` are treated as real-time. `reasoning`
keeps thinking on. A value you state yourself always wins.

## What it does not do

A verdict is not a forecast. The sweep is dated 2026-12-23 and the date prints with
every list, so check it again when it is old. `embeddings` is not sized: it has no
decode step and no KV cache.

Next: [which engine runs it](50-engines.md).
