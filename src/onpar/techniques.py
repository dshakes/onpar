"""Which optimisation applies to which kind of work, and how sure anyone is.

`plan.py` knew three workloads: interactive, realtime, batch. That is a latency
axis, and it cannot tell an agent loop from a chat window even though the two
want opposite things. An agent loop re-sends a prompt that only grows, so prefix
reuse is most of its cost; a retrieval prompt changes after the system block, so
the same cache barely hits. One enum value covered both.

This module adds the axis that was missing — what the traffic is *for* — and a
table of techniques against it. Three rules shape the table.

**A verdict is not a forecast.** `apply` means "on by default, still behind the
quality gate". Nothing here carries a speedup figure, because every published
figure was measured on someone else's model, hardware and load, and this repo
does not report a number without its confidence. `onpar measure` and
`onpar prove` are where a number for *your* deployment comes from.

**The basis is part of the answer.** Each cell says whether it rests on a
published measurement of that workload, on a measurement of an adjacent one, or
on engineering judgement. onpar has reproduced none of them. A cell with no
measurement behind it is still worth showing, and worth showing as what it is.

**Most techniques are not a flag.** Where a technique maps to a planner
`Setting` the planner already sets it. Where it does not — prompt ordering,
routing, a fine-tune — the entry says what the operator has to do, and the
planner never pretends to have done it.

The verdicts come from a literature sweep dated 2026-12-23. They age: a row is a
claim about engines and papers as of that date, and `SWEPT` is printed with
every recommendation so a stale table cannot pass for a current one.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from onpar.engines import Setting
from onpar.plan import Requirements, Workload

__all__ = [
    "SWEPT",
    "Basis",
    "Recommendation",
    "Technique",
    "UseCase",
    "Verdict",
    "demo",
    "recommend",
    "render",
    "requirements_for",
]

#: When the table below was last checked against published work.
SWEPT = "2026-12-23"


class UseCase(StrEnum):
    """What the traffic is for. Orthogonal to `Workload`, which is how fast."""

    CHAT = "chat"
    #: Long input that differs per request after a shared system prompt.
    RAG = "rag"
    #: Tool loops: the prompt grows monotonically and is re-sent every step.
    AGENT = "agent"
    #: A schema in, an object out.
    EXTRACTION = "extraction"
    BATCH = "batch"
    #: Fill-in-the-middle. Very short outputs, many cancelled.
    COMPLETION = "completion"
    VOICE = "voice"
    EMBEDDINGS = "embeddings"
    #: Output much longer than the visible answer.
    REASONING = "reasoning"


class Verdict(StrEnum):
    APPLY = "apply"
    MEASURE = "measure first"
    AVOID = "avoid"
    NA = "n/a"


class Basis(StrEnum):
    #: A published measurement on this kind of workload.
    MEASURED = "measured on this workload"
    #: Measured, on an adjacent workload, one model family or a synthetic load.
    ADJACENT = "measured on an adjacent workload"
    JUDGEMENT = "engineering judgement"


@dataclass(frozen=True, slots=True)
class Technique:
    id: str
    name: str
    #: The planner knob that expresses it, or None when no launch flag does.
    setting: Setting | None
    #: What has to be done when `setting` is None, or what the knob stands for.
    how: str
    #: One cell per `UseCase`, in declaration order. See `_cells`.
    cells: str


@dataclass(frozen=True, slots=True)
class Recommendation:
    technique: Technique
    verdict: Verdict
    basis: Basis

    def render(self) -> str:
        via = f"planner sets {self.technique.setting}" if self.technique.setting else "not a flag"
        return (
            f"{self.verdict.value:<13} {self.technique.name}\n"
            f"      {self.basis.value}; {via}. {self.technique.how}"
        )


_VERDICTS = {"A": Verdict.APPLY, "M": Verdict.MEASURE, "X": Verdict.AVOID, "-": Verdict.NA}
_BASES = {"*": Basis.MEASURED, "~": Basis.ADJACENT, "": Basis.JUDGEMENT}


def _cells(spec: str) -> dict[UseCase, tuple[Verdict, Basis]]:
    """`"A* M~ X -"` -> one (verdict, basis) per use case.

    A = apply, M = measure first, X = avoid, - = n/a. A trailing `*` is a
    measurement on that workload, `~` one on an adjacent workload, nothing is
    judgement. Nine cells, in `UseCase` order: chat, rag, agent, extraction,
    batch, completion, voice, embeddings, reasoning.
    """
    parts = spec.split()
    if len(parts) != len(UseCase):
        raise ValueError(f"expected {len(UseCase)} cells, got {len(parts)} in {spec!r}")
    return {u: (_VERDICTS[c[0]], _BASES[c[1:]]) for u, c in zip(UseCase, parts, strict=True)}


#: Columns: chat rag agent extraction batch completion voice embeddings reasoning.
TECHNIQUES: tuple[Technique, ...] = (
    Technique(
        "fp8-weights",
        "FP8 weights on hardware with native FP8",
        Setting.QUANTIZATION,
        "Serve an FP8 checkpoint; the catalogue lists which models have one.",
        "A* A* A~ A A* A~ A M M",
    ),
    Technique(
        "w4a16",
        "4-bit weights (AWQ, GPTQ)",
        None,
        "A property of the checkpoint, not a flag. Losses grow with context length "
        "and on small models' tool calls, so prove it on your traffic at that quant.",
        "A~ M* M* M~ M* M~ M M M*",
    ),
    Technique(
        "gguf-q4",
        "GGUF Q4_K_M",
        None,
        "Pick the file. Fine for chat on one machine; prove it before agents or long context.",
        "A~ M M* M X M M M M~",
    ),
    Technique(
        "sub-4bit",
        "3-bit or lower weights",
        None,
        "Nothing to do: the planner never selects these.",
        "X~ X* X* X~ X X X X X~",
    ),
    Technique(
        "kv-fp8",
        "FP8 KV cache",
        Setting.KV_CACHE_DTYPE,
        "The planner turns it on only when KV is the binding constraint.",
        "M~ M* M~ M M~ M M - M*",
    ),
    Technique(
        "prefix-cache",
        "Prefix caching",
        Setting.PREFIX_REUSE,
        "On wherever the engine has it. For retrieval the hit rate is low unless "
        "the stable part of the prompt comes first.",
        "A~ A* A* A~ A~ A A - A",
    ),
    Technique(
        "prompt-order",
        "Stable-first prompt ordering",
        None,
        "A client change: system prompt and tool schemas first, volatile text last, "
        "append-only history. The cache cannot reuse what moves.",
        "A A* A* A A M A - A",
    ),
    Technique(
        "cache-routing",
        "Cache-aware routing across replicas",
        None,
        "Needs two or more replicas and a router that scores on prefix; llm-d's "
        "endpoint picker does. Not something a single server flag sets.",
        "A~ M~ A~ M M M M - M",
    ),
    Technique(
        "kv-offload",
        "KV offload to CPU memory or disk",
        None,
        "Worth it when the working set of live sessions overflows GPU memory. No planner knob yet.",
        "M~ M~ M* M M~ X M - M",
    ),
    Technique(
        "prefill-chunk",
        "Prefill chunk size",
        Setting.PREFILL_CHUNK,
        "Smaller when inter-token latency is the budget, larger for throughput.",
        "A* A~ A A A A A - A",
    ),
    Technique(
        "pd-disaggregation",
        "Separate prefill and decode pools",
        None,
        "Off unless measured. Published tests at small scale did not beat a tuned "
        "prefill chunk, and the extra hop adds time to first token.",
        "M* M* M~ X X X X~ - M",
    ),
    Technique(
        "priority-lanes",
        "Priority lanes and admission limits",
        None,
        "For shared hardware: batch work yields to live requests. No planner knob yet.",
        "M M M M A M A M M",
    ),
    Technique(
        "constrained-decoding",
        "Constrained decoding",
        Setting.STRUCTURED_OUTPUT,
        "Guarantees the shape, not the content: prove accuracy under the grammar.",
        "- - A~ A* M~ - M - M*",
    ),
    Technique(
        "speculative",
        "Speculative decoding",
        Setting.SPECULATIVE,
        "A trained drafter where one exists for the model, prompt-lookup drafting "
        "for output that copies its input. Benchmark on against off at your concurrency.",
        "M~ M~ M~ M~ M~ M M - M",
    ),
    Technique(
        "cascade",
        "Model routing or cascades",
        None,
        "Out of scope for a serving config; never switch models inside an agent "
        "session, because the prefix cache starts cold.",
        "M* M~ X* M~ M X X - M~",
    ),
    Technique(
        "lora",
        "Task fine-tune served as a LoRA",
        Setting.LORA_FLEET,
        "onpar serves adapters and trains none. vLLM cannot combine them with "
        "speculative decoding.",
        "M M M* M M M~ M M M",
    ),
    Technique(
        "prompt-compression",
        "Token-level prompt compression",
        None,
        "Rewrites the prompt, which defeats prefix caching and breaks tool arguments.",
        "X M~ X* X M X~ X - X",
    ),
    Technique(
        "semantic-cache",
        "Semantic response cache",
        None,
        "A false hit returns the wrong answer with full confidence. Not planned for.",
        "M~ M X X X X X - X",
    ),
    Technique(
        "thinking-off",
        "Thinking off, or a trained low-effort mode",
        Setting.THINKING,
        "Off by default here; a reasoning model can spend its whole budget before answering.",
        "M M M M M A A - M*",
    ),
    Technique(
        "thinking-cap",
        "Hard cap on thinking tokens",
        None,
        "A cap the model was not trained with cuts answers off mid-thought.",
        "X X M M M - X - M*",
    ),
)


#: Techniques that exist only on some hardware, keyed on `Hardware.kind`. FP8
#: and AWQ/GPTQ checkpoints are loaded by the CUDA-family engines; on Apple
#: silicon and CPU the engines serve GGUF or MLX quantisations instead.
ONLY_ON = {
    "fp8-weights": ("nvidia", "amd"),
    "w4a16": ("nvidia", "amd"),
    "kv-fp8": ("nvidia", "amd"),
    "gguf-q4": ("apple", "cpu"),
}


def recommend(use_case: UseCase, hardware_kind: str | None = None) -> list[Recommendation]:
    """Every technique's verdict for one use case: apply, then measure, then avoid.

    With `hardware_kind`, techniques that do not exist on that hardware are
    left out, so an Apple machine is not told to serve FP8.
    """
    order = {Verdict.APPLY: 0, Verdict.MEASURE: 1, Verdict.AVOID: 2}
    out = [
        Recommendation(t, *_cells(t.cells)[use_case])
        for t in TECHNIQUES
        if _cells(t.cells)[use_case][0] is not Verdict.NA
        and (hardware_kind is None or hardware_kind in ONLY_ON.get(t.id, (hardware_kind,)))
    ]
    return sorted(out, key=lambda r: order[r.verdict])


def render(use_case: UseCase, hardware_kind: str | None = None) -> str:
    """The recommendation list, dated, with what the verdicts are not."""
    lines = [
        f"TECHNIQUES FOR {use_case.value}   (literature sweep {SWEPT}; none reproduced by onpar)",
        "  A verdict is where to start, not a forecast. Measure and prove on your own traffic.",
        "",
    ]
    lines += [f"  {r.render()}" for r in recommend(use_case, hardware_kind)]
    return "\n".join(lines)


#: The share of an agent's prompt taken to repeat when none was measured. A judgement
#: with no source in this repo: each step resends the instructions, the tool list and
#: everything said so far, so most of a long prompt is old. `--prefix-sharing` replaces
#: it, `onpar distill` measures the real figure, and a measured one wins.
AGENT_PREFIX_SHARE = 0.9


def requirements_for(
    use_case: UseCase, base: Requirements | None = None
) -> tuple[Requirements, tuple[str, ...]]:
    """Planner inputs for a use case, and every assumption made to get there.

    Anything the caller already set on `base` is kept: a use case fills in what
    was left at its default, it does not override a stated requirement.

    Raises:
        ValueError: for embeddings. The solver sizes decoder serving — weights
            plus a KV cache — and an encoder has no KV cache to size.
    """
    if use_case is UseCase.EMBEDDINGS:
        raise ValueError(
            "use case 'embeddings' is not sized: there is no decode and no KV cache, "
            "so the fit arithmetic does not describe it"
        )
    req = base or Requirements(Workload.INTERACTIVE)
    notes: list[str] = []
    match use_case:
        case UseCase.AGENT:
            req = replace(req, tool_calling=True)
            notes.append("tool calling on: agent loops call tools")
            if req.prefix_sharing == 0.0:
                req = replace(req, prefix_sharing=AGENT_PREFIX_SHARE)
                notes.append(
                    f"prefix sharing assumed {AGENT_PREFIX_SHARE}: an agent sends its "
                    "instructions and history again on every step. Nobody measured yours; "
                    "`onpar distill` does, and `onpar advise --prefix-sharing` takes it"
                )
        case UseCase.EXTRACTION:
            req = replace(req, structured_output=True)
            notes.append("structured output on: the reply is a schema-valid object")
        case UseCase.BATCH:
            req = replace(req, workload=Workload.BATCH)
        case UseCase.COMPLETION | UseCase.VOICE:
            req = replace(req, workload=Workload.REALTIME, thinking=False)
            notes.append("realtime: tail latency is the requirement, and thinking stays off")
        case UseCase.REASONING:
            req = replace(req, thinking=True)
            notes.append("thinking on: size the context for the reasoning, not the visible answer")
        case UseCase.CHAT | UseCase.RAG:
            pass
    return req, tuple(notes)


def demo() -> None:
    # Every row has one cell per use case and parses.
    for t in TECHNIQUES:
        assert len(_cells(t.cells)) == len(UseCase), t.id
    assert len({t.id for t in TECHNIQUES}) == len(TECHNIQUES)

    # The distinction the old enum could not make: prefix caching is measured
    # for agents, and compression that rewrites the prompt is avoided for them.
    agent = {r.technique.id: r for r in recommend(UseCase.AGENT)}
    assert agent["prefix-cache"].verdict is Verdict.APPLY
    assert agent["prefix-cache"].basis is Basis.MEASURED
    assert agent["prompt-compression"].verdict is Verdict.AVOID
    # Hardware narrows the list: no FP8 checkpoint is served on Apple silicon.
    on_apple = {r.technique.id for r in recommend(UseCase.CHAT, "apple")}
    assert "fp8-weights" not in on_apple and "gguf-q4" in on_apple
    assert "fp8-weights" in {r.technique.id for r in recommend(UseCase.CHAT, "nvidia")}
    # Apply sorts before avoid.
    verdicts = [r.verdict for r in recommend(UseCase.AGENT)]
    assert verdicts.index(Verdict.APPLY) < verdicts.index(Verdict.AVOID)
    # Nothing decode-side is offered for embeddings beyond weights.
    assert {r.technique.id for r in recommend(UseCase.EMBEDDINGS)} <= {
        "fp8-weights",
        "w4a16",
        "gguf-q4",
        "sub-4bit",
        "priority-lanes",
        "lora",
    }

    # High enough to matter to the engine choice, and never a claim that all of it repeats.
    assert 0.55 <= AGENT_PREFIX_SHARE < 1, AGENT_PREFIX_SHARE
    # A use case fills defaults and reports each assumption.
    req, notes = requirements_for(UseCase.AGENT)
    assert req.tool_calling and req.prefix_sharing == AGENT_PREFIX_SHARE
    assert any("assumed" in n for n in notes)
    # A stated requirement is never overridden.
    stated, notes = requirements_for(
        UseCase.AGENT, Requirements(Workload.INTERACTIVE, prefix_sharing=0.4)
    )
    assert stated.prefix_sharing == 0.4 and not any("assumed" in n for n in notes)
    assert requirements_for(UseCase.VOICE)[0].workload is Workload.REALTIME
    try:
        requirements_for(UseCase.EMBEDDINGS)
    except ValueError as e:
        assert "embeddings" in str(e)
    else:
        raise AssertionError("embeddings must be refused, not sized as a decoder")

    # No verdict line carries a number that could read as a prediction.
    text = render(UseCase.AGENT)
    assert SWEPT in text and "not a forecast" in text
    print("techniques: ok")


if __name__ == "__main__":
    demo()
