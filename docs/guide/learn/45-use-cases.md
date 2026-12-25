# Which optimisation applies to your kind of work?

Does a voice assistant want the same settings as a nightly batch job?

No. The **use case** is what the traffic is for. onpar knows nine: `chat`,
`rag` (answering from retrieved documents), `agent`, `extraction`, `batch`,
`completion` (code autocomplete), `voice`, `embeddings` and `reasoning`.

For each one, a table in `src/onpar/techniques.py` gives every technique a
verdict.

| Verdict | Meaning |
|---|---|
| `apply` | a sensible default, still behind your quality gate |
| `measure first` | it may help or harm; test it |
| `avoid` | leave it out |

Each verdict carries its **basis**: `measured on this workload`,
`measured on an adjacent workload`, or `engineering judgement`. "Measured"
means someone published a measurement. onpar has reproduced none of them.

## One worked example

Run on 2026-12-25 on an Apple M4 Max with 128 GB:

```text
$ onpar advise --use-case agent

  M4 Max · llama.cpp

  ASSUMED FOR agent

  · tool calling on: agent loops call tools
  · prefix sharing assumed 0.9 (published agent traces report 90-96%); `onpar distill` measures yours

  WORTH CHANGING

  [low] State a TTFT or ITL budget.
    because: interactive traffic with no stated budget cannot be checked against reality — the planner has nothing to warn about and the guard has nothing to detect a regression from.
    expect:  warnings when the hardware cannot meet the budget, instead of silence.

  TECHNIQUES FOR agent   (literature sweep 2026-12-23; none reproduced by onpar)
    A verdict is where to start, not a forecast. Measure and prove on your own traffic.
  
    apply         Prefix caching
        measured on this workload; planner sets prefix_reuse. On wherever the engine has it. For retrieval the hit rate is low unless the stable part of the prompt comes first.
    apply         Stable-first prompt ordering
        measured on this workload; not a flag. A client change: system prompt and tool schemas first, volatile text last, append-only history. The cache cannot reuse what moves.
    apply         Cache-aware routing across replicas
        measured on an adjacent workload; not a flag. Needs two or more replicas and a router that scores on prefix; llm-d's endpoint picker does. Not something a single server flag sets.
    apply         Prefill chunk size
        engineering judgement; planner sets prefill_chunk. Smaller when inter-token latency is the budget, larger for throughput.
    apply         Constrained decoding
        measured on an adjacent workload; planner sets structured_output. Guarantees the shape, not the content: prove accuracy under the grammar.
    measure first GGUF Q4_K_M
        measured on this workload; not a flag. Pick the file. Fine for chat on one machine; prove it before agents or long context.
    measure first KV offload to CPU memory or disk
        measured on this workload; not a flag. Worth it when the working set of live sessions overflows GPU memory. No planner knob yet.
    measure first Separate prefill and decode pools
        measured on an adjacent workload; not a flag. Off unless measured. Published tests at small scale did not beat a tuned prefill chunk, and the extra hop adds time to first token.
    measure first Priority lanes and admission limits
        engineering judgement; not a flag. For shared hardware: batch work yields to live requests. No planner knob yet.
    measure first Speculative decoding
        measured on an adjacent workload; planner sets speculative. A trained drafter where one exists for the model, prompt-lookup drafting for output that copies its input. Benchmark on against off at your concurrency.
    measure first Task fine-tune served as a LoRA
        measured on this workload; planner sets lora_fleet. onpar serves adapters and trains none. vLLM cannot combine them with speculative decoding.
    measure first Thinking off, or a trained low-effort mode
        engineering judgement; planner sets thinking. Off by default here; a reasoning model can spend its whole budget before answering.
    measure first Hard cap on thinking tokens
        engineering judgement; not a flag. A cap the model was not trained with cuts answers off mid-thought.
    avoid         3-bit or lower weights
        measured on this workload; not a flag. Nothing to do: the planner never selects these.
    avoid         Model routing or cascades
        measured on this workload; not a flag. Out of scope for a serving config; never switch models inside an agent session, because the prefix cache starts cold.
    avoid         Token-level prompt compression
        measured on this workload; not a flag. Rewrites the prompt, which defeats prefix caching and breaks tool arguments.
    avoid         Semantic response cache
        engineering judgement; not a flag. A false hit returns the wrong answer with full confidence. Not planned for.
```

Read the assumptions first. Change one and the plan changes. The 0.9 is an
assumption until `onpar distill` has read your captured traffic: it reports
the share of prompt tokens that were a re-sent prefix, as a lower-bound
estimate, and prints the `--prefix-sharing` value to plan with. Then read the
lines that say `not a flag`. Those are work for you, such as ordering your
prompt with the stable part first.

## What a use case changes

`--use-case` fills in requirements you left unset, and prints each one. `agent`
turns on tool calling and assumes 90% prefix sharing. `extraction` turns on
structured output. `voice` and `completion` are treated as real-time.
`reasoning` keeps thinking on. A value you state yourself always wins.

Hardware narrows the list too. On Apple silicon you see GGUF rows and no FP8
rows.

## What it does not do

A verdict is not a forecast. No row promises a speedup. The table is a
literature sweep dated 2026-12-23, and the date prints with every list, so
check it again when it is old. `embeddings` is not sized: there is no decode
step and no KV cache, so the memory arithmetic does not describe it.

Next: [which engine runs it](50-engines.md).
