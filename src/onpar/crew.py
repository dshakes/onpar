"""The crew — a goal in a sentence, driven through the verbs by role agents.

See ADR-0024. The short version of what this module will and will not do:

- A **conductor** runs four roles in order over an append-only log. The log is
  the state: every line is an event, and a host platform reads the same lines.
- A **fact** is a value plus where it came from. Only a tool result becomes a
  fact, so an agent has no way to introduce a number.
- The **brain** is optional. Without one each role runs its playbook, which is
  plain code, and nothing leaves the machine. With one, a model may classify
  the goal and write the summary, and its words are recorded as a note.
- **Memory** holds measurements keyed to the exact stack, and they expire.
- No tool here moves traffic, and a run with no receipt is reported unproven.

Stdlib only, like everything `onpar fit` can reach.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from . import catalog, sdk
from .hardware import Hardware
from .intent import PEOPLE_PER_REQUEST
from .intent import read as read_intent
from .observe import state_dir
from .plan import Requirements, plan
from .techniques import UseCase, Verdict, recommend, requirements_for

__all__ = [
    "MEMORY_TTL_DAYS",
    "SCHEMA",
    "Event",
    "Memory",
    "Run",
    "conduct",
    "demo",
    "endpoint_brain",
]

#: Event schema. Adding a field is compatible; renaming or removing one is not.
SCHEMA = "onpar.crew/v1"

#: How long a stored measurement is believed. A throughput figure describes one
#: engine build, one driver and one thermal state; a month is already generous.
#: Lower it on machines that change often. There is no value that means forever.
MEMORY_TTL_DAYS = 30

#: Steps a run may take before it stops with what it has. A step is one event,
#: so this is a ceiling on the log, not a tuning knob: the playbook uses under
#: thirty. It exists so a model-driven role can never loop without bound.
MAX_STEPS = 80

#: What a fact's value is. `assumed` is a default nobody stated or measured.
KINDS = ("computed", "estimate", "measured", "assumed")

#: A brain: (system, user) -> text. Empty text means it had nothing to say,
#: which is also what an unreachable endpoint returns.
Brain = Callable[[str, str], str]


@dataclass(frozen=True, slots=True)
class Event:
    """One line of the run log."""

    seq: int
    role: str
    #: `fact`, `note`, `block`, `verdict` or `step`.
    type: str
    name: str
    value: Any = None
    #: For a fact: one of `KINDS`.
    kind: str = ""
    #: For a fact: the tool that produced it. Never empty on a fact.
    source: str = ""
    why: str = ""
    #: The run this event belongs to, so a host reading several streams can tell
    #: them apart. Empty on events logged before the field existed.
    run: str = ""

    def to_json(self) -> str:
        return json.dumps({"schema": SCHEMA, **asdict(self)}, default=str, sort_keys=True)


@dataclass
class Run:
    """A goal, the events it produced, and where they are written."""

    goal: str
    id: str
    path: Path | None = None
    events: list[Event] = field(default_factory=list)
    on_event: Callable[[Event], None] | None = None

    def _emit(self, role: str, type_: str, name: str, **kw: Any) -> Event:
        if len(self.events) >= MAX_STEPS:
            raise _BudgetSpentError(f"run stopped at its {MAX_STEPS}-step ceiling")
        return self._write(Event(len(self.events), role, type_, name, run=self.id, **kw))

    def _write(self, e: Event) -> Event:
        """Append to the run, the log and the stream. No ceiling: the event that
        reports the ceiling has to get out too."""
        self.events.append(e)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(e.to_json() + "\n")
        if self.on_event is not None:
            self.on_event(e)
        return e

    def fact(
        self, role: str, name: str, value: Any, *, kind: str, source: str, why: str = ""
    ) -> Any:
        """Record a tool result. The only way a value enters a run."""
        if kind not in KINDS:
            raise ValueError(f"fact kind must be one of {KINDS}, got {kind!r}")
        if not source:
            raise ValueError(
                f"fact {name!r} has no source; a value with no tool behind it is a claim"
            )
        self._emit(role, "fact", name, value=value, kind=kind, source=source, why=why)
        return value

    def note(self, role: str, name: str, text: str) -> None:
        """Prose. Never a number anyone should rely on."""
        self._emit(role, "note", name, value=text)

    def block(self, role: str, name: str, why: str) -> None:
        self._emit(role, "block", name, why=why)

    def get(self, name: str) -> Any:
        """The latest fact by name, or None."""
        return next(
            (e.value for e in reversed(self.events) if e.type == "fact" and e.name == name), None
        )

    @property
    def blocks(self) -> list[Event]:
        return [e for e in self.events if e.type == "block"]

    @property
    def verdict(self) -> str:
        return next((e.name for e in reversed(self.events) if e.type == "verdict"), "INCOMPLETE")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "id": self.id,
            "goal": self.goal,
            "verdict": self.verdict,
            "log": str(self.path) if self.path else None,
            "events": [asdict(e) for e in self.events],
        }

    def render(self) -> str:
        """The run for a person: what was understood, chosen, assumed and refused."""
        out = [f'  goal      "{self.goal}"', ""]
        role = ""
        for e in self.events:
            if e.type in ("step", "verdict", "goal"):
                continue
            if e.role != role:
                role = e.role
                out.append(f"  {role.upper()}")
            if e.type == "fact":
                tag = "" if e.kind == "computed" else f"  [{e.kind}]"
                out.append(f"    {e.name:<18} {_short(e.value)}{tag}")
                if e.why:
                    out.append(f"      {e.why}")
            elif e.type == "block":
                out.append(f"    BLOCKED  {e.name}: {e.why}")
            elif e.type == "note":
                label = "model-written, unverified" if e.name == "summary" else e.name
                out.append(f"    ({label}) {e.value}")
        last = next((e for e in reversed(self.events) if e.type == "verdict"), None)
        out += ["", f"  {self.verdict}"]
        if last is not None and last.why:
            out.append(f"    {last.why}")
        if last is not None and last.value:
            out += ["", "  next, and it is yours to run:"] + [f"    {c}" for c in last.value]
        return "\n".join(out)


class _BudgetSpentError(RuntimeError):
    """The step ceiling. Ends the run; never escapes `conduct`."""


def _short(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.1f}"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value) or "none"
    return str(value)


# --------------------------------------------------------------------------- #
# Memory
# --------------------------------------------------------------------------- #


@dataclass
class Memory:
    """Measurements keyed to the exact stack that produced them.

    One JSON file. There is deliberately no free-text store: a remembered
    sentence cannot be re-verified, and a remembered measurement can.
    """

    path: Path

    @staticmethod
    def key(hardware: str, engine: str, model: str, quant: str) -> str:
        return "|".join((hardware, engine, model, quant))

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def remember(self, key: str, tokens_per_sec: float, *, observed: date, basis: str) -> None:
        from .atomicio import atomic_write_json

        data = self._load()
        data[key] = {
            "tokens_per_sec": tokens_per_sec,
            "observed": observed.isoformat(),
            "basis": basis,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.path, data, sort_keys=True)

    def recall(self, key: str, *, today: date) -> tuple[dict[str, Any] | None, str]:
        """(entry, reason). The entry is None when absent, malformed or expired."""
        entry = self._load().get(key)
        if not isinstance(entry, dict):
            return None, "no measurement is stored for this exact stack"
        try:
            observed = date.fromisoformat(str(entry["observed"]))
            float(entry["tokens_per_sec"])
        except (KeyError, ValueError):
            return None, "the stored measurement is malformed and was ignored"
        age = (today - observed).days
        if age > MEMORY_TTL_DAYS or age < 0:
            return None, (
                f"a measurement from {observed.isoformat()} exists but is {age} days old, "
                f"past the {MEMORY_TTL_DAYS}-day limit; run `onpar measure` again"
            )
        return entry, f"measured {observed.isoformat()}, {age} days ago"


# --------------------------------------------------------------------------- #
# Roles
# --------------------------------------------------------------------------- #

#: Words that name a use case. Most-specific first: "agent that extracts JSON"
#: is an agent loop with a structured reply, not an extraction job.
_USE_CASE_WORDS: tuple[tuple[UseCase, tuple[str, ...]], ...] = (
    (UseCase.AGENT, ("agent", "tool call", "tool-call", "tools", "function call", "copilot")),
    (UseCase.VOICE, ("voice", "speech", "call centre", "call center", "phone")),
    (UseCase.COMPLETION, ("autocomplete", "code completion", "fill-in-the-middle", "tab complet")),
    (
        UseCase.RAG,
        ("rag", "retrieval", "documents", "knowledge base", "search over", "long context"),
    ),
    (UseCase.EXTRACTION, ("extract", "json", "structured", "schema", "classif", "parse")),
    (UseCase.EMBEDDINGS, ("embedding", "rerank")),
    (UseCase.REASONING, ("reasoning", "think step", "math", "proof")),
    (UseCase.BATCH, ("batch", "overnight", "offline", "backfill")),
    (UseCase.CHAT, ("chat", "assistant", "support", "q&a")),
)


def _use_case_from_words(goal: str) -> tuple[UseCase, str] | None:
    low = goal.lower()
    for use_case, words in _USE_CASE_WORDS:
        for w in words:
            if re.search(rf"(?<![a-z]){re.escape(w)}", low):
                return use_case, w
    return None


def at_once(people: int, concurrency: int) -> str:
    """Why a headcount became a smaller number, and how to say otherwise."""
    return (
        f"{concurrency} of {people:,} people are taken to be waiting for an answer at the "
        f"same moment. That is an assumed 1 in {PEOPLE_PER_REQUEST}, not a measurement; say "
        f'"{people} at once" to plan for all of them'
    )


def _profiler(run: Run, brain: Brain | None) -> Requirements | None:
    role = "profiler"
    intent = read_intent(run.goal)
    found = _use_case_from_words(run.goal)
    if found is not None:
        use_case, word = found
        run.fact(
            role,
            "use case",
            use_case.value,
            kind="computed",
            source="crew.words",
            why=f'from "{word}"',
        )
    else:
        use_case = UseCase.CHAT
        picked = ""
        if brain is not None:
            options = ", ".join(u.value for u in UseCase)
            reply = (
                brain(
                    "Classify the deployment goal. Reply with exactly one word from this "
                    f"list and nothing else: {options}.",
                    run.goal,
                )
                .strip()
                .lower()
            )
            picked = reply if reply in {u.value for u in UseCase} else ""
        if picked:
            use_case = UseCase(picked)
            # A model chose it, so it is an assumption, not a computed fact.
            run.fact(
                role,
                "use case",
                picked,
                kind="assumed",
                source="brain.classify",
                why="chosen by the model from the goal; say the use case to override",
            )
        else:
            run.fact(
                role,
                "use case",
                use_case.value,
                kind="assumed",
                source="crew.default",
                why="the goal names no use case, so chat is assumed",
            )

    try:
        req, assumptions = requirements_for(use_case, intent.requirements)
    except ValueError as e:
        run.block(role, "use case", str(e))
        return None
    run.fact(role, "workload", req.workload.value, kind="computed", source="intent.read")
    stated = {i.field for i in intent.inferred}
    for name, value in (("concurrency", req.concurrency), ("context", req.context)):
        kind = "computed" if name in stated else "assumed"
        why = "" if name in stated else "not stated in the goal; say it to change the sizing"
        if name == "concurrency" and intent.people is not None:
            # The headcount was stated. How many of them ask at once was not.
            run.fact(role, "people", intent.people, kind="computed", source="intent.read")
            kind, why = "assumed", at_once(intent.people, value)
        run.fact(role, name, value, kind=kind, source="intent.read", why=why)
    for a in assumptions:
        run.note(role, "assumed", a)
    return req


def _scout(run: Run, req: Requirements, hw: Hardware) -> tuple[Any, Any] | None:
    role = "scout"
    report = sdk.fit(context=req.context, concurrency=req.concurrency, hw=hw)
    run.fact(
        role,
        "hardware",
        f"{hw.name} · {hw.usable_gb:.0f} GB usable",
        kind="computed",
        source="hardware.detect",
    )
    run.fact(role, "fits", [c.model_id for c in report.feasible], kind="computed", source="sdk.fit")
    if not report.feasible:
        reason = report.rejected[0].reason if report.rejected else "the catalogue is empty"
        run.block(
            role,
            "nothing fits",
            f"no catalogue model runs here at this context and concurrency; e.g. {reason}",
        )
        return None
    best = report.best()
    run.fact(
        role,
        "candidate",
        f"{best.model_id} at {best.quant}",
        kind="computed",
        source="sdk.fit",
        why=f"{best.total_gb:.1f} GB needed, {best.headroom_gb:.1f} GB free after it",
    )
    if best.tokens_per_sec_estimate is not None:
        run.fact(
            role,
            "decode tok/s",
            best.tokens_per_sec_estimate,
            kind="estimate",
            source="sdk.fit",
            why=best.estimate_basis,
        )
    if not best.license_clean_commercial:
        run.note(role, "licence", f"{best.license} needs a review before commercial use")
    if not best.architecture_verified:
        run.note(role, "architecture", "unverified in the catalogue; the KV figure is an estimate")
    return best, catalog.get(best.model_id)


def _tuner(
    run: Run, req: Requirements, hw: Hardware, best: Any, model: Any, memory: Memory, today: date
) -> Any:
    role = "tuner"
    p = plan(hw, req, model, best.quant)
    _argv, gaps = p.command(model.repo or model.id)
    run.fact(role, "engine", p.engine.value, kind="computed", source="plan.plan", why=p.engine_why)
    # The settings, not the argv. The raw plan pads interactive slots for
    # bursts, and only `onpar run` shrinks them to what the sizing covers and
    # resolves which weights to fetch. Printing the unguarded command here
    # handed a 4-user sizing a 32-slot server.
    run.fact(
        role,
        "settings",
        [k.render() for k in p.knobs],
        kind="computed",
        source="plan.plan",
        why="`onpar run` turns these into the engine's own flags and checks they fit",
    )
    for gap in gaps:
        run.note(role, "not expressed", gap)
    for w in p.warnings:
        run.block(role, "cannot meet", w)

    use_case = UseCase(run.get("use case"))
    # GGUF is a file format two engines load. Hardware alone does not decide
    # it: Apple silicon planned onto MLX serves MLX weights.
    advice = [
        r
        for r in recommend(use_case, hw.kind)
        if r.technique.id != "gguf-q4" or p.engine.value in ("llama.cpp", "ollama")
    ]
    applied = [r.technique.name for r in advice if r.verdict is Verdict.APPLY]
    measure = [r.technique.name for r in advice if r.verdict is Verdict.MEASURE]
    run.fact(
        role,
        "apply",
        applied,
        kind="computed",
        source="techniques.recommend",
        why="where to start for this use case, from the dated literature table; not a forecast",
    )
    run.fact(role, "measure first", measure, kind="computed", source="techniques.recommend")

    key = Memory.key(hw.name, p.engine.value, model.id, best.quant)
    entry, reason = memory.recall(key, today=today)
    if entry is not None:
        run.fact(
            role,
            "measured tok/s",
            float(entry["tokens_per_sec"]),
            kind="measured",
            source="crew.memory",
            why=f"{reason}; {entry.get('basis', '')}".rstrip("; "),
        )
    else:
        run.note(role, "memory", reason)
    return p


def _critic(run: Run, model: Any) -> None:
    """Checks the run and writes the verdict. It can block. It cannot approve."""
    role = "critic"
    # The use case travels with the command: without it `onpar run` would plan for
    # chat, and a goal that needs a schema enforced would start an engine that cannot.
    serve = (
        f"onpar run {model.id} --context {run.get('context')} "
        f"--concurrency {run.get('concurrency')} --use-case {run.get('use case')}"
    )
    if run.blocks:
        run._emit(
            role,
            "verdict",
            "BLOCKED",
            why=f"{len(run.blocks)} requirement(s) cannot be met as stated; see BLOCKED above",
            value=["onpar fit --explain " + model.id],
        )
        return
    assumed = [e.name for e in run.events if e.type == "fact" and e.kind == "assumed"]
    why = (
        "Sized and configured. UNPROVEN: nothing here says this model is on par with "
        "the one you pay for. Only a receipt from `onpar prove` on your own traffic does."
    )
    if assumed:
        why += f" Assumed, not stated: {', '.join(assumed)}."
    run._emit(
        role,
        "verdict",
        "READY TO SERVE, NOT TO CUT OVER",
        why=why,
        value=[
            f"{serve}   # serve it",
            "onpar measure   # turn the estimate into a measurement",
            "onpar observe --upstream <your API>   # record real traffic, redacted",
            "onpar distill && onpar prove   # the proof, with intervals",
        ],
    )


# --------------------------------------------------------------------------- #
# Conductor
# --------------------------------------------------------------------------- #


def conduct(
    goal: str,
    *,
    hw: Hardware | None = None,
    home: Path | None = None,
    brain: Brain | None = None,
    today: date | None = None,
    on_event: Callable[[Event], None] | None = None,
    persist: bool = True,
) -> Run:
    """Run the crew on one goal.

    Args:
        goal: what the person wants, in their words.
        hw: plan for this machine instead of the one detected.
        home: state root. A host platform passes one per tenant.
        brain: optional model. None is the default and sends nothing anywhere.
        today: for memory expiry; injectable so a test can age a measurement.
        on_event: called with each event as it is written.
        persist: write the run log. False keeps the run in memory only.

    Returns:
        The run. Never raises for a goal it cannot satisfy: a block is an
        event, and the verdict says so.
    """
    if not goal.strip():
        raise ValueError("the goal is empty; say what you are building")
    root = (home or state_dir()) / "crew"
    run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    path = None
    if persist:
        path = root / run_id / "events.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
    run = Run(goal=goal.strip(), id=run_id, path=path, on_event=on_event)
    # First line of every log: without it the log does not say what was asked.
    run._emit("conductor", "goal", run.goal)
    memory = Memory(root / "memory.json")
    today = today or date.today()
    target = hw or sdk.detect_hardware()

    try:
        req = _profiler(run, brain)
        model = None
        if req is not None:
            found = _scout(run, req, target)
            if found is not None:
                best, model = found
                _tuner(run, req, target, best, model, memory, today)
        if model is None:
            run._emit(
                "critic",
                "verdict",
                "BLOCKED",
                why=run.blocks[-1].why if run.blocks else "the run could not continue",
                value=["onpar where <model-id>   # which hardware would run it"],
            )
        else:
            _critic(run, model)
            if brain is not None:
                facts = [
                    f"{e.name}: {_short(e.value)} [{e.kind}]"
                    for e in run.events
                    if e.type == "fact"
                ]
                text = brain(
                    "Explain this deployment plan to someone who is not an engineer, in "
                    "four sentences or fewer. Use only the facts given. Do not add numbers. "
                    "Say that it is unproven until `onpar prove` has run.",
                    "\n".join(facts),
                ).strip()
                if text:
                    run.note("narrator", "summary", text)
    except _BudgetSpentError as e:
        # A host reading the stream must see why it ended, so this goes to the
        # log and the stream like any other event, only without the ceiling.
        run._write(
            Event(len(run.events), "conductor", "verdict", "STOPPED", why=str(e), run=run.id)
        )
    return run


def endpoint_brain(base: str, model: str) -> Brain:
    """A brain over an OpenAI-compatible endpoint, on the prove package's wire.

    The same single file every other byte leaves from. A failed round trip is
    empty text, which every caller reads as "the brain had nothing to say".
    """
    from .prove.collect import endpoint_ask

    headers = {}
    if key := os.environ.get("ONPAR_BRAIN_API_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    ask = endpoint_ask(base=base, model=model, headers=headers or None, timeout=60.0, retries=1)

    def brain(system: str, user: str) -> str:
        text, _calls = ask(
            [{"role": "system", "content": system}, {"role": "user", "content": user}], []
        )
        return text

    return brain


def remember_measurement(
    hardware: str,
    engine: str,
    model: str,
    quant: str,
    tokens_per_sec: float,
    *,
    basis: str,
    home: Path | None = None,
    observed: date | None = None,
) -> None:
    """Store a usable measurement for the crew. Called by `onpar measure`."""
    memory = Memory((home or state_dir()) / "crew" / "memory.json")
    memory.remember(
        Memory.key(hardware, engine, model, quant),
        tokens_per_sec,
        observed=observed or date.today(),
        basis=basis,
    )


def demo() -> None:
    global MAX_STEPS
    import tempfile

    h100 = Hardware(
        kind="nvidia",
        name="H100 80GB",
        total_bytes=80 * 2**30,
        usable_bytes=76 * 2**30,
        bandwidth_gbps=3350.0,
        cores=32,
    )
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        run = conduct("a coding agent with tool calls for 8 developers", hw=h100, home=home)

        # Every fact names the tool behind it, and nothing else carries a value
        # a reader could mistake for one.
        facts = [e for e in run.events if e.type == "fact"]
        assert facts and all(e.source and e.kind in KINDS for e in facts)
        assert run.get("use case") == "agent"
        assert run.get("engine") in ("vllm", "sglang")
        assert any(s.startswith("max_concurrent") for s in run.get("settings"))
        # 8 developers became 2 in flight. That is a guess, and it is labelled as one.
        crowd = next(e for e in facts if e.name == "concurrency")
        assert (run.get("people"), crowd.value, crowd.kind) == (8, 2, "assumed")
        assert '"8 at once"' in crowd.why
        # Sized is not proven, and the verdict has to say so.
        assert run.verdict == "READY TO SERVE, NOT TO CUT OVER"
        assert "UNPROVEN" in run.render()
        # The ceiling has to sit near the playbook's own length. One that is many
        # times longer would let a looping brain run for a long while first.
        assert len(run.events) < MAX_STEPS <= 5 * len(run.events), (len(run.events), MAX_STEPS)
        # A fact cannot be written without a source.
        try:
            run.fact("x", "n", 1, kind="computed", source="")
        except ValueError:
            pass
        else:
            raise AssertionError("a sourceless fact was accepted")

        # The log on disk is the run, line for line.
        lines = run.path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == len(run.events)
        assert all(json.loads(line)["schema"] == SCHEMA for line in lines)
        assert all(json.loads(line)["run"] == run.id for line in lines)

        # Memory: a measurement is recalled for the exact stack and then expires.
        engine = run.get("engine")
        model_id, quant = run.get("candidate").split(" at ")
        day = date(2026, 12, 1)
        remember_measurement(
            h100.name, engine, model_id, quant, 71.0, basis="demo", home=home, observed=day
        )
        fresh = conduct(run.goal, hw=h100, home=home, today=day + timedelta(days=3), persist=False)
        assert fresh.get("measured tok/s") == 71.0
        # Five weeks is past any limit this module should ship with.
        old = conduct(run.goal, hw=h100, home=home, today=day + timedelta(days=35), persist=False)
        assert old.get("measured tok/s") is None, MEMORY_TTL_DAYS
        stale = conduct(
            run.goal,
            hw=h100,
            home=home,
            today=day + timedelta(days=MEMORY_TTL_DAYS + 1),
            persist=False,
        )
        assert stale.get("measured tok/s") is None
        assert any("past the" in str(e.value) for e in stale.events if e.type == "note")

        # A requirement the hardware cannot meet blocks; the critic never approves it.
        tiny = Hardware(
            kind="cpu",
            name="laptop",
            total_bytes=4 * 2**30,
            usable_bytes=2 * 2**30,
            bandwidth_gbps=20.0,
            cores=4,
        )
        blocked = conduct("chat for 500 people at once", hw=tiny, home=home, persist=False)
        assert blocked.verdict == "BLOCKED" and blocked.blocks

        # A brain's words become a note. They never become a fact.
        told = conduct(
            "something for my team",
            hw=h100,
            home=home,
            persist=False,
            brain=lambda system, user: "agent" if "Classify" in system else "It is 9000 tok/s.",
        )
        assert told.get("use case") == "agent"
        assert next(e for e in told.events if e.name == "use case").kind == "assumed"
        assert not any(e.type == "fact" and "9000" in str(e.value) for e in told.events)
        assert "model-written, unverified" in told.render()

        # The log's first line is the goal, and a log is the whole run.
        logged = [json.loads(line) for line in run.path.read_text(encoding="utf-8").splitlines()]
        assert logged[0]["type"] == "goal" and logged[0]["name"] == run.goal
        assert len(logged) == len(run.events)
        assert "gguf" not in " ".join(run.get("apply") + run.get("measure first")).lower()

        # The step ceiling ends a run instead of raising, and says so on the stream.
        seen: list[Event] = []
        ceiling, MAX_STEPS = MAX_STEPS, 3
        try:
            conduct(run.goal, hw=h100, home=home, persist=False, on_event=seen.append)
        finally:
            MAX_STEPS = ceiling
        assert seen[-1].name == "STOPPED" and seen[-1].run == seen[0].run != ""

        ceiling, MAX_STEPS = MAX_STEPS, 3
        try:
            assert conduct(run.goal, hw=h100, home=home, persist=False).verdict == "STOPPED"
        finally:
            MAX_STEPS = ceiling
    print("crew: ok")


if __name__ == "__main__":
    demo()
