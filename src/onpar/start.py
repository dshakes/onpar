"""The guided start: what a bare `onpar` does, and what the app's Home shows.

Someone who has just installed this does not know which verb they want. This says
what the computer is, asks what they want to build, runs the real crew on the
answer with each agent's result on screen as it lands, and offers the next step.

**One set of words.** The terminal and the app both read `welcome` and `play`, so
the two cannot describe the same run differently. Every result carries a plain
sentence and a technical one; the surface picks.

**Nothing is decided here.** The crew plans, `app.explain` does the arithmetic,
`app.Session` says what is on disk and how big a download is, and `onpar run`
starts. This module only asks, shows, and hands back the command that was picked.

**A coding agent is a way in too.** The menu offers to add onpar to the ones found here,
after showing the change. When an agent is the one running this, it is told where the
tools and the skill are, and nothing waits for an answer.

**Nothing starts or leaves by itself.** Planning contacts nothing. Picking "start"
asks huggingface.co for a size when the model is not on disk, states it, and waits
for a yes.
"""

from __future__ import annotations

import json
import shlex
import socket
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import app, catalog, clients, crew, intent, sdk, term
from .hardware import Hardware
from .techniques import UseCase

__all__ = ["AGENTS", "CHOICES", "demo", "guide", "overview", "play", "welcome"]

#: (what the person reads, one line about it, the goal the crew is given). The goal
#: has to contain a word the Profiler knows; a test holds each to its use case.
CHOICES: tuple[tuple[UseCase, str, str, str], ...] = (
    (
        UseCase.CHAT,
        "A chat assistant",
        "Answers questions, drafts text",
        "a chat assistant",
    ),
    (
        UseCase.AGENT,
        "An agent that does things",
        "Writes code, looks things up",
        "an agent that uses tools",
    ),
    (
        UseCase.RAG,
        "Answers from my documents",
        "Reads your files and replies from them",
        "answer questions from my documents",
    ),
    (
        UseCase.EXTRACTION,
        "Pull facts out of text",
        "Emails and forms in, tidy rows out",
        "extract structured data from text",
    ),
    (
        UseCase.VOICE,
        "A voice assistant",
        "Has to reply fast enough to talk to",
        "a voice assistant",
    ),
    (
        UseCase.BATCH,
        "A big job overnight",
        "Thousands of items, nobody waiting",
        "process a large batch of text overnight",
    ),
)

#: The crew's roles in the order they run: (role, name, what it does).
AGENTS: tuple[tuple[str, str, str], ...] = (
    ("profiler", "Profiler", "Works out what the job needs"),
    ("scout", "Scout", "Checks every model against this computer"),
    ("tuner", "Tuner", "Chooses how to run it"),
    ("critic", "Critic", "Looks for what is not proven"),
)
_ORDER = tuple(role for role, _, _ in AGENTS)

#: The least a job can ask for. What `welcome` counts models at, and what a refusal
#: checks before it says a smaller job would fit. The app's `SMALL` is the same pair.
SMALL_CONTEXT, SMALL_CONCURRENCY = 8192, 1

#: How many other models to try when the pick has no download. Each costs a few short
#: requests to huggingface.co.
NEXT_BEST = 5

#: A token is about three quarters of an English word.
WORDS_PER_TOKEN = 0.75

#: Seconds each agent's line stays "working" on a styled terminal. The crew answers
#: in milliseconds and four lines at once cannot be followed. Presentation only: the
#: true time is what `play` reports and what the technical wording prints.
PACE = 0.5

_JOB = {
    UseCase.CHAT: "a chat assistant",
    UseCase.RAG: "answers from your documents",
    UseCase.AGENT: "an agent that uses tools",
    UseCase.EXTRACTION: "facts pulled out of text",
    UseCase.BATCH: "a big job nobody waits for",
    UseCase.COMPLETION: "code finished as you type",
    UseCase.VOICE: "a voice assistant",
    UseCase.EMBEDDINGS: "embeddings",
    UseCase.REASONING: "careful step-by-step thinking",
}


def _name(model_id: str) -> str:
    """The display name without the architecture note in brackets."""
    return catalog.get(model_id).name.split(" (")[0]


def _people(n: int) -> str:
    return "one person at a time" if n == 1 else f"{n} people at once"


def _crowd(at_once: int, people: int) -> str:
    """The step from a headcount to a load, why, and the words that replace it."""
    return (
        f"{at_once} of them waiting for an answer at the same moment, because most people are "
        f"reading or typing. That is an assumption, 1 in {intent.PEOPLE_PER_REQUEST}; say "
        f"“{people} at once” to plan for everyone"
    )


def _words(tokens: int) -> str:
    return f"{int(tokens * WORDS_PER_TOKEN) // 1000 * 1000:,} words"


# --------------------------------------------------------------------------- #
# What both surfaces show
# --------------------------------------------------------------------------- #


def welcome(hw: Hardware) -> dict[str, Any]:
    """The machine in plain words, and what can be asked for. Contacts nothing."""
    from . import __version__

    report = sdk.fit(context=SMALL_CONTEXT, concurrency=SMALL_CONCURRENCY, hw=hw)
    fits, known = len(report.feasible), len(report.feasible) + len(report.rejected)
    memory = "graphics memory" if hw.kind in ("nvidia", "amd", "intel") else "memory"
    return {
        "version": __version__,
        "machine": f"{hw.name}, {hw.total_gb:.0f} GB of {memory}",
        "total_gb": round(hw.total_gb, 1),
        "usable_gb": round(hw.usable_gb, 1),
        "says": (
            f"This computer: {hw.name}, {hw.total_gb:.0f} GB of {memory}. "
            f"AI models can use about {hw.usable_gb:.0f} GB of it."
        ),
        "fits": fits,
        "known": known,
        "choices": [
            {"use_case": u.value, "label": label, "about": about, "goal": goal}
            for u, label, about, goal in CHOICES
        ],
        "agents": [{"role": r, "name": n, "job": j} for r, n, j in AGENTS],
    }


def _facts(events: list[crew.Event]) -> dict[str, crew.Event]:
    return {e.name: e for e in events if e.type == "fact"}


def _tell(role: str, events: list[crew.Event], hw: Hardware) -> tuple[str, str]:
    """(plain, technical) for what one agent found. Reads events; adds no figure."""
    f = _facts(events)
    blocked = next((e for e in events if e.type == "block"), None)
    if role == "profiler" and "use case" in f:
        job = UseCase(f["use case"].value)
        if blocked:
            return f"You want {_JOB[job]}. onpar cannot size that kind of model.", blocked.why
        users, context = f["concurrency"], f["context"]
        technical = (
            f"use case {job.value} [{f['use case'].kind}] · {f['workload'].value} · "
            f"concurrency {users.value} [{users.kind}] · "
            f"context {context.value:,} [{context.kind}]"
        )
        if "people" in f:
            crowd = f["people"].value
            return (
                f"You want {_JOB[job]} for {crowd:,} people, with conversations of about "
                f"{_words(context.value)}. I plan for {_crowd(users.value, crowd)}.",
                f"{technical} · {users.why}",
            )
        guess = " My guess; say otherwise." if users.kind == "assumed" else ""
        return (
            f"You want {_JOB[job]}, for {_people(users.value)} and conversations of "
            f"about {_words(context.value)}.{guess}",
            technical,
        )
    if role == "scout" and "candidate" in f:
        model, _, quant = f["candidate"].value.partition(" at ")
        n = len(f["fits"].value)
        speed = f.get("decode tok/s")
        rate = f" · ~{speed.value:.0f} tok/s [estimate]" if speed else ""
        return (
            f"{n} model{'s' if n > 1 else ''} can do this here. {_name(model)} is the largest "
            f"that runs well.",
            f"{n} fit {hw.usable_gb:.0f} GB usable · {model} at {quant} · "
            f"{f['candidate'].why}{rate}",
        )
    if role == "scout":
        return "No model onpar knows can do this on this computer.", blocked.why if blocked else ""
    if role == "tuner" and "engine" in f:
        engine = f["engine"].value
        if blocked:
            return f"Part of this cannot be done here: {blocked.why}", blocked.why
        seen = f.get("measured tok/s")
        return (
            f"{app.ENGINE_NAMES.get(engine, engine)} is the right program to run it with here."
            + (" Its speed was measured before on this computer." if seen else ""),
            f"engine {engine} · {', '.join(f['settings'].value)}",
        )
    last = next((e for e in reversed(events) if e.type == "verdict"), None)
    if last is not None and last.name.startswith("READY"):
        return (
            "It will run. Whether its answers are as good as the paid AI you use now is not "
            "proven.",
            last.why,
        )
    why = last.why if last else ""
    return "This plan does not work as asked, so onpar will not start it.", why


def play(goal: str, hw: Hardware, tell: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Run the crew on `goal`, reporting each agent as it starts and finishes.

    `tell` gets one dict per change: `{"role", "state"}` with state `working`,
    `done`, `blocked` or `skipped`, and at the end `{"result": ...}`, which is also
    returned. Nothing is written to disk and nothing is contacted.
    """
    mine: dict[str, list[crew.Event]] = {role: [] for role in _ORDER}
    at, since = -1, 0.0

    def finish() -> None:
        role = _ORDER[at]
        took = (time.perf_counter() - since) * 1000
        events = mine[role]
        plain, technical = _tell(role, events, hw)
        bad = any(e.type == "block" or e.name in ("BLOCKED", "STOPPED") for e in events)
        tell(
            {
                "role": role,
                "state": "blocked" if bad else "done",
                "plain": plain,
                "technical": technical,
                "ms": round(took, 1),
                "facts": [
                    {
                        "name": e.name if e.type != "verdict" else "verdict",
                        "value": crew._short(e.name if e.type == "verdict" else e.value or ""),
                        "kind": e.kind or e.type,
                        "source": e.source,
                        "why": e.why,
                    }
                    for e in events
                    if e.type != "goal"
                ],
            }
        )

    def on_event(e: crew.Event) -> None:
        nonlocal at, since
        # The conductor speaks twice: the goal opens the run, a step ceiling ends it.
        role = {"goal": "profiler", "verdict": "critic"}.get(e.type, e.role)
        step = _ORDER.index(role)
        if step != at:
            if at >= 0:
                finish()
            for skipped in _ORDER[at + 1 : step]:
                tell({"role": skipped, "state": "skipped"})
            tell({"role": role, "state": "working"})
            at, since = step, time.perf_counter()
        mine[role].append(e)

    run = crew.conduct(goal, hw=hw, persist=False, on_event=on_event)
    finish()
    out = _result(run, hw)
    tell({"result": out})
    return out


def _result(run: crew.Run, hw: Hardware) -> dict[str, Any]:
    """The plan as fields: what was picked, what kind each figure is, what is unproven."""
    f = _facts(run.events)
    last = next((e for e in reversed(run.events) if e.type == "verdict"), None)
    out: dict[str, Any] = {
        "ok": run.verdict.startswith("READY"),
        "goal": run.goal,
        "verdict": run.verdict,
        "why": last.why if last else "",
    }
    if not out["ok"]:
        return out | _refusal(run, hw)
    model, _, quant = f["candidate"].value.partition(" at ")
    body = {
        "model": model,
        "quant": quant,
        "context": f["context"].value,
        "concurrency": f["concurrency"].value,
        "engine": f["engine"].value,
    }
    engine = app.engine_here(hw, body["engine"])
    seen, guess = f.get("measured tok/s"), f.get("decode tok/s")
    speed = seen or guess
    sized = app.explain(body, hw)
    here = app._cached_repo(catalog.get(model), quant, body["engine"])
    # Only a copy that fits the same job, under the same engine, is an alternative to it.
    others = [m for m in app.Session(hw).ready_to_start(app.Choice(**body)) if m["model"] != model]
    return out | {
        "name": _name(model),
        "body": body,
        "command": _run(body, f["use case"].value),
        "engine": engine | {"title": app.ENGINE_NAMES.get(body["engine"], body["engine"])},
        "speed": {
            "tokens_per_sec": round(speed.value, 1) if speed else None,
            "words_per_sec": round(speed.value * WORDS_PER_TOKEN) if speed else None,
            "kind": "measured" if seen else "estimate" if speed else "unknown",
            "why": speed.why if speed else "",
        },
        "memory": sized["memory"],
        "arithmetic": sized["arithmetic"],
        "licence_note": next((str(e.value) for e in run.events if e.name == "licence"), ""),
        "assumed": [
            text
            for name, text in (
                (
                    "concurrency",
                    f"{body['concurrency']} of your {f['people'].value:,} people waiting at the "
                    f"same moment, 1 in {intent.PEOPLE_PER_REQUEST}; say "
                    f"“{f['people'].value} at once” to plan for everyone"
                    if "people" in f
                    else _people(body["concurrency"]),
                ),
                ("context", f"conversations of about {_words(body['context'])}"),
            )
            if f[name].kind == "assumed"
        ],
        "unproven": (
            "Nothing here shows its answers are as good as the paid AI you use now. "
            "Only a test on your own requests can."
        ),
        "on_disk": here is not None,
        "instead": _as_plan(others[0], body, f["use case"].value) if others else None,
        # Fitting is arithmetic; having a file to download is not. When the Hub has none
        # for the pick, these are tried in order.
        "next_best": [
            _as_plan({"model": c.model_id, "quant": c.quant}, body, f["use case"].value)
            for c in sdk.fit(
                context=body["context"], concurrency=body["concurrency"], hw=hw
            ).feasible
            if not c.slow and c.model_id != model
        ][:NEXT_BEST],
    }


def _run(body: dict[str, Any], use_case: str) -> str:
    """The Critic's `onpar run` line, with the precision the Scout sized pinned to it."""
    return shlex.join(
        [
            *("onpar", "run", body["model"], "--quant", body["quant"]),
            *("--context", str(body["context"]), "--concurrency", str(body["concurrency"])),
            *("--use-case", use_case),
        ]
    )


def _as_plan(pick: dict[str, Any], body: dict[str, Any], use_case: str) -> dict[str, Any]:
    """Another model for the same job: same people, same length, same engine."""
    same = body | {"model": pick["model"], "quant": pick["quant"]}
    return {
        "name": _name(pick["model"]),
        "bytes": pick.get("bytes"),
        "body": same,
        "command": _run(same, use_case),
    }


def _refusal(run: crew.Run, hw: Hardware) -> dict[str, Any]:
    """Why the answer is no, and a way out that would work."""
    block = run.blocks[0] if run.blocks else None
    smallest = min(catalog.load(), key=lambda m: m.params_b).id
    if block is not None and block.name == "use case":
        return {
            "plain": "onpar does not size that kind of model.",
            "way_out": "Ask for something that writes answers: chat, documents, an agent.",
            "commands": ["onpar models"],
        }
    if block is not None and block.name == "nothing fits":
        small = sdk.fit(context=SMALL_CONTEXT, concurrency=SMALL_CONCURRENCY, hw=hw)
        if small.feasible:
            return {
                "plain": "That job is too big for this computer.",
                "way_out": (
                    "A smaller one fits: one person at a time, and conversations of about "
                    f"{_words(SMALL_CONTEXT)}."
                ),
                "commands": [
                    f"onpar fit --context {SMALL_CONTEXT} --concurrency {SMALL_CONCURRENCY}"
                ],
            }
        return {
            "plain": (
                f"Models can use about {hw.usable_gb:.0f} GB here, and the smallest one onpar "
                f"knows needs more."
            ),
            "way_out": "Rent a machine by the hour instead. This lists them, free ones first.",
            "commands": [f"onpar host {smallest}", f"onpar where {smallest}"],
        }
    return {
        "plain": "Part of what you asked for cannot be met here.",
        "way_out": "Ask for less: fewer people at once, or shorter conversations.",
        "commands": ["onpar fit"],
    }


# --------------------------------------------------------------------------- #
# The terminal
# --------------------------------------------------------------------------- #


#: Where the skill is, for an agent that does not have it.
SKILL = "https://github.com/dshakes/onpar/blob/main/skills/onpar/SKILL.md"


def coding_agents(run_by: str = "") -> dict[str, Any]:
    """The coding agents found here, whether onpar is in them, and how to add it.

    Reads their files and changes nothing. `run_by` names the agent asking, if one is.
    """
    home, cwd = Path.home(), Path.cwd()
    found = [clients.state(c, home, cwd) for c in clients.detect(home, cwd)]
    mine = next((c.id for c in clients.CLIENTS if c.title == run_by), None)
    target = mine or next((f["client"] for f in found if f["state"] == "absent"), None)
    ready = any(f["client"] == mine and f["state"] == "added" for f in found)
    return {
        "run_by": run_by or None,
        "found": found,
        "tools": "call onpar_next and follow it" if ready else None,
        "see_the_change": f"onpar mcp install --client {target} --print" if target else "onpar mcp",
        "add": f"onpar mcp install --client {target}" if target else None,
        "say": clients.SAY,
        "skill": SKILL,
    }


def overview(hw: Hardware, *, as_json: bool = False, run_by: str = "") -> int:
    """What a script, a CI step or an agent gets: the machine and what to run. No prompt.

    Returns:
        0, or 1 when no model in the catalogue fits this machine at any setting.
    """
    w = welcome(hw)
    steps = [
        ("onpar", "in a terminal: say what you want, and four agents plan it"),
        (f'onpar crew "{CHOICES[0][3]}"', "the same plan, with no questions asked"),
        ("onpar fit", "every model that fits, with the arithmetic"),
        ("onpar ui", "the app, in your browser"),
        ("onpar learn", "how this works, on this computer's own numbers"),
    ]
    if not w["fits"]:
        smallest = min(catalog.load(), key=lambda m: m.params_b).id
        steps = [
            (f"onpar host {smallest}", "machines to rent that can run a model, free ones first"),
            *steps[2:],
        ]
    w["coding_agents"] = agents = coding_agents(run_by)
    if run_by:
        steps = [
            (agents["see_the_change"], "onpar's tools for you; show the person, then add them"),
            (f'onpar crew "{CHOICES[0][3]}" --json', "until then: a plan, as data"),
            *(s for s in steps if s[0].startswith(("onpar fit", "onpar host"))),
        ]
        if agents["tools"]:
            steps[0] = ("onpar_next", "you already have onpar's tools: call this, and follow it")
    elif waiting := [f for f in agents["found"] if f["state"] == "absent"]:
        names = ", ".join(f["name"] for f in waiting)
        steps.append(
            ("onpar mcp install", f"use it from {names}; shows the change, writes nothing")
        )
    if as_json:
        w["next"] = [{"command": c, "why": why} for c, why in steps]
        print(json.dumps(w, indent=2))
        return 0 if w["fits"] else 1
    print(f"\n  onpar {w['version']}\n\n  {w['says']}")
    print(
        f"  {w['fits']} of the {w['known']} models onpar knows fit here, "
        f"for {_people(SMALL_CONCURRENCY)}.\n"
    )
    if run_by:
        print(f"  {run_by} is running this, so nothing here asks a question.")
        print(f"  How to use onpar well: {SKILL}\n")
    print("  next:")
    wide = max(len(c) for c, _ in steps)
    for command, why in steps:
        print(f"    {command.ljust(wide)}   {why}")
    print()
    return 0 if w["fits"] else 1


class _LeaveError(Exception):
    """The person said they are done."""


def _ask(prompt: str = "  › ") -> str:
    said = input(prompt).strip()
    if said.lower() in ("q", "quit", "exit"):
        raise _LeaveError
    return said


def _para(text: str, indent: str = "  ") -> str:
    """Wrapped to the terminal, never wider than reads well. Captured text is escaped."""
    width = max(40, min(term.out.width, 92))
    return textwrap.fill(
        term.printable(text),
        width,
        initial_indent=indent,
        subsequent_indent=indent + "  " * text.startswith("· "),
        break_on_hyphens=False,
        break_long_words=False,
    )


def _menu(rows: list[tuple[str, str]]) -> None:
    wide = max(len(label) for label, _ in rows)
    for i, (label, about) in enumerate(rows, 1):
        number = term.out.paint(str(i), "candidate", bold=True)
        print(f"    {number}  {label.ljust(wide)}   {term.out.paint(about, 'muted')}".rstrip())


def _printer(technical: bool) -> Callable[[dict[str, Any]], None]:
    """Draws one line per agent as `play` reports it, joined into a sequence."""
    t = term.out
    names = {role: (name, job) for role, name, job in AGENTS}

    def tell(step: dict[str, Any]) -> None:
        if "result" in step:
            return
        role, state = step["role"], step["state"]
        name, job = names[role]
        if state == "working":
            if t.on:
                frames = "⠋⠙⠹⠸⠴⠦⠧⠇"
                until, i = time.monotonic() + PACE, 0
                while i == 0 or time.monotonic() < until:
                    spin = t.paint(frames[i % len(frames)], "candidate", bold=True)
                    doing = t.paint(f"{job}…", "muted")
                    t.stream.write(f"\r  {spin} {t.paint(name.ljust(9), bold=True)}  {doing}\x1b[K")
                    t.stream.flush()
                    time.sleep(0.08)
                    i += 1
                t.stream.write("\r\x1b[K")
            return
        if state == "skipped":
            print(f"  {t.badge('·')} {name.ljust(9)}  {t.paint('not needed', 'muted')}")
        else:
            # The Critic's mark is a caution even on a good plan: unproven is its finding.
            mark = "✗" if state == "blocked" else "⚠" if role == "critic" else "✓"
            text = step["technical" if technical else "plain"]
            if technical:
                text += f" ({step['ms']:g} ms)"
            body = _para(text, " " * 14).lstrip()
            print(f"  {t.badge(mark)} {t.paint(name.ljust(9), bold=True)}  {body}")
        if role != _ORDER[-1]:
            print(f"  {t.paint('│', 'muted')}")

    return tell


def _kind(kind: str) -> str:
    return term.out.paint(kind, {"measured": "proof", "estimate": "estimate"}.get(kind, "muted"))


def _show(r: dict[str, Any], technical: bool) -> None:
    """The plan, ending in what is not known."""
    t, speed, m = term.out, r["speed"], r["memory"]
    b = r["body"]
    rate, words = speed["tokens_per_sec"], speed["words_per_sec"]
    room = 24
    fill = round(min(1.0, m["total_gb"] / m["usable_gb"]) * room)
    bar = t.paint("█" * fill, "candidate") + t.paint("░" * (room - fill), "muted")
    said = f"about {words} words a second" if not technical else f"{rate:g} tok/s" if rate else "?"
    if rate is None:
        said = "?"
    rows = [
        ("Model", t.paint(r["name"], bold=True) + (f" at {b['quant']}" if technical else "")),
        ("Speed", f"{said}   {_kind(speed['kind'])}"),
        (
            "Memory",
            f"{bar} {m['total_gb']:.0f} of {m['usable_gb']:.0f} GB   {_kind('estimate')}",
        ),
        ("Runs on", r["engine"]["title"]),
        (
            "Download",
            "none, it is already on this computer"
            if r["on_disk"]
            else "needed; onpar shows the size and asks first",
        ),
    ]
    print(f"\n  {t.paint('Your plan', bold=True)}")
    print("\n".join(t.box([f"  {t.kv(k, v, 10)}" for k, v in rows])))
    if technical:
        print()
        print(textwrap.indent(r["arithmetic"], "  "))
        print(f"\n  {r['command']}")
    print()
    print(_para(f"Not proven: {r['unproven']}"))
    if r["assumed"]:
        amber = t.paint("Assumed", "estimate", bold=True)
        print(f"\n  {amber}, because you did not say:")
        for text in r["assumed"]:
            print(_para(f"· {text}.", "    "))
        print(
            _para(
                "To change it, pick “Change how many at once” below, or put it in the goal, "
                "like “20 at once” or “8k context”."
            )
        )
    if r["licence_note"]:
        print(_para(f"Licence: {r['licence_note']}."))
    if not r["engine"]["installed"]:
        hint = r["engine"]["install"] or "see its own site"
        print(_para(f"To start it you first need {r['engine']['title']}: {hint}"))


def _port() -> int:
    """8000, where `onpar run` serves by default, or a free one if that is taken."""
    with socket.socket() as s:
        s.settimeout(0.5)
        return 8000 if s.connect_ex(("127.0.0.1", 8000)) else app._free_port()


def _agreed(r: dict[str, Any], hw: Hardware) -> str:
    """The command to start with, once the download's size is known and agreed to.

    Empty when the person said no, or when nothing that fits can be downloaded.
    """
    if r["on_disk"]:
        return r["command"]
    print("\n  Asking huggingface.co how big it is. Nothing is downloaded yet.\n", flush=True)
    session = app.Session(hw)
    for pick in (r, *r["next_best"]):
        try:
            _, w = session._plan(app.Choice.of(pick["body"]))
            app._check_download(w, True, {})
        except app.Conflict as e:
            if e.extra.get("absent"):
                print(
                    _para(
                        f"{pick['name']}: no ready-made download for {r['engine']['title']}. "
                        "Trying the next largest that fits."
                    )
                )
                continue
            print(_para(f"{term.out.badge('✗')} Not started. {e}"))
            if e.extra.get("next_step"):
                print(_para(e.extra["next_step"], "    "))
            return ""
        print(
            _para(
                f"{pick['name']} is {w.to_fetch_bytes / app.GB:.1f} GB to download from "
                f"huggingface.co. {w.free_bytes / app.GB:.0f} GB is free on this disk."
            )
        )
        yes = _ask("  Download it and start? [y/N] ").lower() in ("y", "yes")
        return pick["command"] if yes else ""
    print(_para("None of them can be downloaded ready to run. Nothing was started."))
    return ""


def _how_many() -> int:
    """The person's own number of requests at once, from 1 to the app's ceiling."""
    while True:
        said = _ask("\n  How many people will be waiting for an answer at the same moment? ")
        if said.isdecimal() and 1 <= int(said) <= app.MAX_CONCURRENCY:
            return int(said)
        print(f"  A whole number from 1 to {app.MAX_CONCURRENCY:,}.")


def _connect() -> None:
    """Add onpar to one coding agent: show its file and the change, ask, then write."""
    home, cwd = Path.home(), Path.cwd()
    rows = [(c, clients.state(c, home, cwd)) for c in clients.detect(home, cwd)]
    c = rows[0][0]
    if len(rows) > 1:
        print("\n  Which one?\n")
        _menu([(c.title, AGENT_STATE[s["state"]]) for c, s in rows])
        said = _ask("\n  › ")
        if not (said.isdecimal() and 1 <= int(said) <= len(rows)):
            print("\n  Nothing was changed.")
            return
        c = rows[int(said) - 1][0]
    command = clients.server_command()
    try:
        ch = clients.change(c, home, cwd, command)
        if not ch.needed:
            print(f"\n  onpar is already in {c.title}.")
        else:
            new = "" if ch.before is not None else "  (a new file)"
            print(f"\n  This would change one file: {clients.tidy(ch.path, home)}{new}\n")
            print(textwrap.indent(ch.diff, "    "))
            print()
            print(_para("The agent can then look things up and plan. It cannot start a model."))
            if c.note:
                print(_para(c.note))
            if _ask("\n  Make this change? [y/N] ").lower() not in ("y", "yes"):
                print("\n  Nothing was changed.")
                return
            backup = clients.write(ch)
            kept = f" The old file is {clients.tidy(backup, home)}." if backup else ""
            print(f"\n  {term.out.badge('✓')} Added to {c.title}.{kept}")
    except (clients.Refused, OSError) as e:
        print()
        print(_para(f"{term.out.badge('✗')} Not changed: {clients.tidy(e, home)}."))
        print("\n  To do it yourself, add this:\n")
        print(textwrap.indent(clients.block(c, command), "    "))
        return
    print(f'\n  Ask it: "{clients.SAY}"')


#: What each state of `clients.state` is called in a menu.
AGENT_STATE = {
    "absent": "shows the change first",
    "added": "onpar is already in it",
    "broken": "onpar is in it, but what it starts is gone",
    "unreadable": "its file cannot be edited safely",
}


def _next(r: dict[str, Any], hw: Hardware, technical: bool) -> list[str] | int | None:
    """Offer the next step. Returns the `onpar` arguments picked, or None to leave.

    A number means they said how many ask at once, and the plan has to be made again.
    """
    other = r["instead"]
    size = "already on this computer" if r["on_disk"] else "shows the download size first"
    rows: list[tuple[str, str, str]] = [("start", f"Start {r['name']}", size)]
    if other and not r["on_disk"]:
        rows.append(
            (
                "instead",
                f"Start {other['name']} instead",
                "already on this computer, nothing to download",
            )
        )
    rows += [
        ("ui", "Open the app", "the same thing with buttons, in your browser"),
        ("learn", "Learn how this works", "short lessons, using this computer's numbers"),
    ]
    if here := clients.detect(Path.home(), Path.cwd()):
        names = ", ".join(c.title for c in here[:2]) + (" or another" if len(here) > 2 else "")
        rows.append(("connect", f"Use onpar from {names}", "found here; shows the change first"))
    rows.append(("crowd", "Change how many at once", f"planned for {r['body']['concurrency']}"))
    if not technical:
        rows.append(("details", "Show me the working", "the arithmetic and the exact command"))
    rows.append(("quit", "Quit", "nothing has been started"))
    while True:
        print(f"\n  {term.out.paint('What next?', bold=True)}\n")
        _menu([(label, about) for _, label, about in rows])
        said = _ask("\n  › ")
        if not (said.isdecimal() and 1 <= int(said) <= len(rows)):
            print(f"\n  Pick a number from 1 to {len(rows)}.")
            continue
        match rows[int(said) - 1][0]:
            case "start":
                if command := _agreed(r, hw):
                    return [*shlex.split(command)[1:], "--port", str(_port())]
            case "instead":
                return [*shlex.split(other["command"])[1:], "--port", str(_port())]
            case "ui":
                return ["ui"]
            case "learn":
                return ["learn", "basics"]
            case "connect":
                _connect()
            case "crowd":
                return _how_many()
            case "details":
                print("\n" + textwrap.indent(r["arithmetic"], "  "))
                print(f"\n  {r['command']}")
            case "quit":
                return None


def guide(hw: Hardware, *, technical: bool = False) -> tuple[int, list[str] | None]:
    """The conversation. Returns an exit code and the `onpar` arguments to run next.

    Runs nothing itself: the caller runs what the person picked. Exit code 1 means
    the answer was no, 130 means Ctrl-C.
    """
    t, w = term.out, welcome(hw)
    try:
        brand = t.paint(term.BRAND, "candidate", bold=True)
        print(f"\n  {brand} {t.paint('onpar', bold=True)}\n")
        print(_para(w["says"]))
        print(
            _para(
                f"{w['fits']} of the {w['known']} models onpar knows fit here. "
                "Nothing you type leaves it."
            )
        )
        print(f"\n  {t.paint('What do you want to build?', bold=True)}\n")
        _menu([(c["label"], c["about"]) for c in w["choices"]])
        print("\n  Type a number, or say it in your own words. q quits.")
        goal = ""
        while not goal:
            said = _ask()
            if said.isdecimal():
                if 1 <= int(said) <= len(CHOICES):
                    goal = CHOICES[int(said) - 1][3]
                else:
                    print(f"  Pick a number from 1 to {len(CHOICES)}, or use your own words.")
            else:
                goal = said
        asked = goal
        while True:
            print()
            print(_para(f"Four agents are planning: {asked}") + "\n")
            r = play(asked, hw, _printer(technical))
            if not r["ok"]:
                print()
                print(_para(r["plain"]))
                if technical:
                    print(_para(r["why"]))
                print(_para(r["way_out"]))
                print("\n" + "\n".join(f"    {c}" for c in r["commands"]) + "\n")
                return 1, None
            _show(r, technical)
            picked = _next(r, hw, technical)
            if not isinstance(picked, int):
                return 0, picked
            # First in the sentence, so it wins over a number already in the goal.
            asked = f"{picked} at once: {goal}"
    except (_LeaveError, EOFError):
        print("\n  Nothing was started. Run `onpar` again any time.\n")
        return 0, None
    except KeyboardInterrupt:
        print("\n\n  Stopped. Nothing was started.\n")
        return 130, None


def demo() -> None:
    """Self-check. Run with `python -m onpar.start`. Starts nothing, contacts nothing."""
    mac = Hardware("apple", "M4 Max", 128 * app.GB, 96 * app.GB, 546.0, 16)
    w = welcome(mac)
    assert 0 < w["fits"] <= w["known"] and "96 GB" in w["says"]
    # Each choice has to reach the use case it is labelled with.
    for use_case, label, _, goal in CHOICES:
        assert crew._use_case_from_words(goal)[0] is use_case, label

    steps: list[dict[str, Any]] = []
    r = play("a chat assistant", mac, steps.append)
    seen = [(s["role"], s["state"]) for s in steps if "role" in s]
    assert seen == [(role, state) for role in _ORDER for state in ("working", "done")], seen
    assert r["ok"] and r["speed"]["kind"] == "estimate" and "as good as" in r["unproven"]
    assert r["speed"]["words_per_sec"] < r["speed"]["tokens_per_sec"]
    assert _words(32_768) == "24,000 words"
    assert "--use-case chat" in r["command"]

    # A headcount is not a load. The step between them is said, and can be replaced.
    crowd = play("a chat assistant for 20 people", mac, steps.append)
    assert crowd["body"]["concurrency"] == 4 and "20 at once" in crowd["assumed"][0]
    told = play("20 at once: a chat assistant for 20 people", mac, steps.append)
    assert told["body"]["concurrency"] == 20 and len(told["assumed"]) == 1

    # Too small for anything: the agents after the refusal are skipped, not faked.
    tiny = Hardware("cpu", "laptop", 2 * app.GB, app.GB // 2, 20.0, 4)
    assert welcome(tiny)["fits"] == 0
    steps.clear()
    no = play("a chat assistant", tiny, steps.append)
    assert not no["ok"] and no["commands"][0].startswith("onpar host ")
    assert [s["state"] for s in steps if s.get("role") == "tuner"] == ["skipped"]
    print(f"start: {len(CHOICES)} choices, {len(AGENTS)} agents")
    print("ok")


if __name__ == "__main__":
    demo()
