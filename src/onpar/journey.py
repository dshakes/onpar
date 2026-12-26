"""`onpar_next`: from nothing to a measured local model and a proof plan, one call at a time.

An agent calls this, does the one thing it says, and calls it again. That is all it has to
remember. Where it has got to is worked out here every time, from this machine and from
what this server has already done: which engine is running, what the last size check
returned, which files are under the eval root. Never from the conversation, so an agent
that forgets, or is replaced half way, is told the same next step.

It decides nothing new. The plan is the crew's (`start.play`), the sizes are
`onpar_weights`, and starting is `onpar_start_model` with every rule of ADR-0034. It runs
none of them: it names the next one and its arguments.
"""

from __future__ import annotations

import json
import re
import shlex
import urllib.request
from pathlib import Path
from typing import Any

__all__ = ["STEPS", "demo", "forget", "note", "step"]

STEPS = ("goal", "plan", "size", "start", "measure", "cost", "prove")

#: What this server's own tools last returned: tool -> (arguments, result). Losing it, when
#: the server restarts, repeats a step. It is never written to disk.
_DONE: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
#: Models the Hub had no ready-made download for.
_ABSENT: set[str] = set()

RULES = (
    "Tell the person `say`. If `ask` is set, ask it and wait for their answer before you call "
    "anything. Then call `next_tool` with `arguments`, and call onpar_next again with the same "
    "inputs plus anything they told you. Stop when `next_tool` is null. A command in "
    "`person_runs` is theirs to run, not yours. Moving traffic is never your call."
)


def note(name: str, arguments: dict[str, Any], result: dict[str, Any]) -> None:
    """Remember what a tool returned. The server calls this after each success."""
    if name == "onpar_start_model":
        _DONE.pop("onpar_measure", None)  # it timed another run
    _DONE[name] = (arguments, result)


def absent(model: str) -> None:
    """Remember that `model` has no ready-made download, so the next one is offered."""
    _ABSENT.add(model)


def forget() -> None:
    _DONE.clear()
    _ABSENT.clear()


def _last(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    return _DONE.get(name, ({}, {}))


def step(
    goal: str = "",
    model: str = "",
    endpoint: str = "",
    provider: str = "",
    provider_model: str = "",
    mtok_out: float | None = None,
    mtok_in: float = 0.0,
    path: str = "",
    start: bool = True,
) -> dict[str, Any]:
    """Where this machine is on the way, and the one thing to do next."""
    from . import hardware
    from . import start as guided

    hw = hardware.detect()
    out: dict[str, Any] = {
        "step": "goal",
        "steps": [],
        "machine": guided.welcome(hw)["says"],
        "plan": None,
        "say": "",
        "ask": None,
        "next_tool": None,
        "arguments": {},
        "person_runs": None,
        "rules": RULES,
    }

    def at(name: str, say: str, **more: Any) -> dict[str, Any]:
        i = STEPS.index(name)
        states = ("done", "now", "later")
        out["steps"] = [
            {"step": s, "state": states[(n >= i) + (n > i)]} for n, s in enumerate(STEPS)
        ]
        return out | {"step": name, "say": say} | more

    if not goal.strip():
        return at(
            "goal",
            f"{out['machine']} Four agents can plan a model for it.",
            ask="What do you want to build, and for how many people? For example: "
            + ", ".join(label.lower() for _, label, _, _ in guided.CHOICES)
            + ".",
            next_tool="onpar_next",
            arguments={"goal": "<their answer>"},
        )

    told: list[dict[str, Any]] = []
    plan = guided.play(goal, hw, told.append)
    if not plan["ok"]:
        return at(
            "plan",
            f"{plan['plain']} {plan['way_out']}",
            ask="Would you like something smaller, or a rented machine?",
            next_tool="onpar_next",
            arguments={"goal": "<a smaller goal>"},
            person_runs=plan["commands"][0],
        )
    pick = _pick(plan, model, hw)
    body = pick["body"]
    out["plan"] = {
        "model": body["model"],
        "name": pick["name"],
        "agents": [s["plain"] for s in told if s.get("plain")],
        "why_not_the_first": pick.get("why", ""),
        "speed": plan["speed"] if body["model"] == plan["body"]["model"] else None,
        "assumed": plan["assumed"],
        "unproven": plan["unproven"],
        "already_here": _name_and_id(plan["instead"]),
    }

    running = _running(endpoint) if start else None
    if start and not (running and running["state"] == "ready"):
        return _to_running(at, plan, pick, running)
    if running:
        timed, result = _last("onpar_measure")
        if not result or timed.get("endpoint", "") != endpoint:
            args = {"endpoint": endpoint, "model": running["model"]} if endpoint else {}
            return at(
                "measure",
                f"{running['model']} is running at {running['endpoint']}. Next: time it. Until "
                "then any speed is an estimate.",
                next_tool="onpar_measure",
                arguments=args,
            )
        speed = _speed(result)
    else:
        speed = "Nothing was started, so its speed is an estimate."

    if provider.lower() != "none":
        used, _ = _last("onpar_cost")
        if not (provider and provider_model and mtok_out):
            return at(
                "cost",
                speed,
                ask="Which paid model do you use now, and about how many million tokens a month "
                "does it read and write? Say “none” if you do not pay for one.",
                next_tool="onpar_next",
                arguments={
                    "goal": goal,
                    "provider": "<an id onpar_providers lists, or none>",
                    "provider_model": "<their model>",
                    "mtok_in": "<number>",
                    "mtok_out": "<number>",
                },
            )
        args = {
            "model": body["model"],
            "provider": provider,
            "provider_model": provider_model,
            "mtok_in": mtok_in,
            "mtok_out": mtok_out,
            "context": str(body["context"]),
            "concurrency": body["concurrency"],
        }
        if any(used.get(k) != args[k] for k in ("model", "provider", "provider_model")):
            return at(
                "cost",
                f"{speed} Next: what a month costs there, beside a month on a machine.",
                next_tool="onpar_cost",
                arguments=args,
            )
    if running and not endpoint:
        speed += " It keeps running until onpar_stop_model, or until this server exits."
    return _to_proof(at, speed, body["model"], path, endpoint or (running or {}).get("endpoint"))


def _name_and_id(pick: dict[str, Any] | None) -> dict[str, str] | None:
    return pick and {"name": pick["name"], "model": pick["body"]["model"]}


def _pick(plan: dict[str, Any], model: str, hw: Any) -> dict[str, Any]:
    """The crew's model, or the one named, or the next that can be downloaded.

    Raises:
        ValueError: `model` does not fit this machine at the plan's settings.
    """
    from . import app, sdk
    from . import start as guided

    base, job = plan["body"], shlex.split(plan["command"])[-1]
    if model:
        if model == base["model"]:
            return plan
        for m in app.Session(hw).ready_to_start(app.Choice(**base)):
            if m["model"] == model:
                return guided._as_plan(m, base, job)
        fits = sdk.fit(context=base["context"], concurrency=base["concurrency"], hw=hw).feasible
        for c in fits:
            if c.model_id == model:
                return guided._as_plan({"model": model, "quant": c.quant}, base, job)
        raise ValueError(
            f"{model!r:.60} does not fit here for that goal. These do: "
            + ", ".join(c.model_id for c in fits[:6])
        )
    options = [plan, *plan["next_best"]]
    found = next((o for o in options if o["body"]["model"] not in _ABSENT), plan)
    if found is plan:
        return plan
    return found | {"why": f"{plan['name']} has no ready-made download for this engine."}


def _running(endpoint: str) -> dict[str, Any] | None:
    """The model this server started, or the one answering at `endpoint`.

    Raises:
        ValueError: `endpoint` is not on this machine, or nothing answers there.
    """
    from .mcp_tools import _loopback_url, _session

    if not endpoint:
        now = _session().status()
        if now["state"] == "stopped":
            return None
        model = now.get("served_model") or (now.get("choice") or {}).get("model") or "a model"
        return {
            "state": now["state"],
            "endpoint": now.get("endpoint"),
            "model": model,
            "error": now["error"],
        }
    url = _loopback_url(endpoint).rstrip("/") + "/models"
    try:
        # No proxy: the address is on this machine, and the request must stay here.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=5) as r:
            listed = [str(m["id"]) for m in json.loads(r.read(1_000_000))["data"]]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ValueError(
            f"no model answers at {endpoint!r:.80} ({type(e).__name__}). It may still be loading. "
            "The address ends in /v1, and `onpar run` prints it"
        ) from e
    if not listed:
        raise ValueError(f"the server at {endpoint!r:.80} has no model loaded")
    # The name is whatever that program says, and it goes into a sentence an agent follows.
    if not re.fullmatch(r"[\w./:@+ -]{1,200}", listed[0]):
        raise ValueError(
            f"the server at {endpoint!r:.80} gives its model a name onpar will not use"
        )
    return {"state": "ready", "endpoint": endpoint, "model": listed[0], "error": ""}


def _to_running(
    at: Any, plan: dict[str, Any], pick: dict[str, Any], running: dict[str, Any] | None
) -> dict[str, Any]:
    """From a plan to a model that answers: size it, ask, start it, wait."""
    from . import launch, mcp_tools

    body, name = pick["body"], pick["name"]
    if running and running["state"] == "failed":
        _DONE.pop("onpar_start_model", None)
        return at(
            "start",
            f"The model did not start, or stopped by itself. The engine said: "
            f"{running['error']!r:.300}",
            ask="Try again, or pick a smaller model?",
            next_tool="onpar_local_status",
        )
    if running:
        return at(
            "start",
            f"{running['model']} is {running['state']}. Large models take minutes to load.",
            next_tool="onpar_local_status",
        )
    _, size = _last("onpar_weights")
    if not size.get("confirm") or (size["model"], size["quant"]) != (body["model"], body["quant"]):
        here = plan["instead"]
        other = (
            f" {here['name']} is already on this computer, if they would rather not download: "
            f"pass model {here['body']['model']!r}."
            if here and not plan["on_disk"] and body["model"] != here["body"]["model"]
            else ""
        )
        return at(
            "size",
            f"The plan is {name}. {plan['unproven']} Next: check whether it is already here, and "
            f"how big it is if not. That may ask huggingface.co, by the model's name.{other}",
            next_tool="onpar_weights",
            arguments=body | {"context": str(body["context"]), "ask_hub": True},
        )
    fetch = size["download_bytes"]
    need = (
        "It is already on this computer, so nothing is downloaded"
        if fetch == 0
        else "huggingface.co did not say how big the download is"
        if fetch is None
        else f"It downloads {fetch / mcp_tools.GB:.1f} GB first"
    )
    if size["fits_disk"] is False:
        return at(
            "size",
            f"{name} does not fit on this disk. {need}.",
            ask="Free some space, or choose a smaller model?",
            next_tool="onpar_fit",
            arguments={"context": str(body["context"]), "concurrency": body["concurrency"]},
        )
    if not launch.CAN_START:
        return at(
            "start",
            f"{launch.NO_WINDOWS_START}.",
            ask="Is a model server already running? Give me its address, or say “skip”.",
            next_tool="onpar_next",
            arguments={
                "goal": plan["goal"],
                "model": body["model"],
                "endpoint": "<the address, ending in /v1; or start false if they skip>",
            },
        )
    if not plan["engine"]["installed"]:
        return at(
            "start",
            f"{plan['engine']['title']} runs the model and is not installed yet.",
            ask="Could you run this command, then tell me when it is done?",
            next_tool="onpar_next",
            arguments={"goal": plan["goal"], "model": body["model"]},
            person_runs=plan["engine"]["install"] or None,
        )
    if mcp_tools.actions_allowed:
        return at(
            "start",
            f"{name} is ready to start. {need}. It holds its memory until it is stopped. Only "
            "after a yes, add `confirm` to the arguments: the exact `confirm` text "
            "onpar_weights returned.",
            ask=f"Start {name}? {need}.",
            next_tool="onpar_start_model",
            arguments=body | {"context": str(body["context"])},
        )
    return at(
        "start",
        f"{name} is ready to start. {need}. This server may not start models, so the person does.",
        ask="Could you run this in a terminal, and tell me the address it prints? Or say “skip” to "
        "go on without starting it.",
        next_tool="onpar_next",
        arguments={
            "goal": plan["goal"],
            "model": body["model"],
            "endpoint": "<the address, ending in /v1; or start false if they skip>",
        },
        person_runs=pick["command"],
    )


def _speed(result: dict[str, Any]) -> str:
    if not result["usable"]:
        return (
            "It answered, but the machine was too busy for the timing to mean anything, so its "
            "speed is still an estimate."
        )
    return f"Measured here: {result['measurement']['median_tokens_per_sec']:.0f} tokens a second."


def _artifacts() -> dict[str, Path]:
    """The newest receipt and eval set directly under the eval root. Not a search below it:
    the root can be a whole home directory."""
    from .mcp import _kind, _within_eval_root, eval_root

    found: dict[str, tuple[float, Path]] = {}
    for p in eval_root().glob("*.json"):
        try:
            kind = (
                _kind(_within_eval_root(str(p)).read_text(errors="replace", encoding="utf-8"))
                or ("",)
            )[0]
            when = p.stat().st_mtime
        except (OSError, ValueError):
            continue
        if kind and when > found.get(kind, (0.0, p))[0]:
            found[kind] = when, p
    return {kind: p for kind, (_, p) in found.items()}


def _to_proof(at: Any, speed: str, model: str, path: str, endpoint: str | None) -> dict[str, Any]:
    """What is left before anyone can say it is as good: their own requests."""
    from . import core
    from .mcp import eval_root
    from .observe import state_dir

    lead = f"{speed} Whether {model} is as good as the paid model is not proven yet."
    wall = "Only a person may move traffic, and only after shadow traffic."
    have = _artifacts()
    if receipt := have.get("receipt"):
        if _last("onpar_receipt")[0].get("path") != receipt.name:
            return at(
                "prove",
                "There is a receipt here. Read it next: what must stay comes first.",
                next_tool="onpar_receipt",
                arguments={"path": receipt.name},
            )
        return at("prove", f"The receipt says what may move and what must stay. {wall}")
    if tests := have.get("eval set"):
        where = endpoint or "http://127.0.0.1:8000/v1"
        return at(
            "prove",
            f"{lead} {tests.name} holds test requests, so the next step scores the open model on "
            f"them and writes a receipt. {wall}",
            person_runs=f"onpar prove {shlex.quote(tests.name)} --candidate {model} "
            f"--candidate-endpoint {where} --out receipt.json",
        )
    log = state_dir() / "captures.log"
    if log.is_file() and log.stat().st_size and core.available():
        return at(
            "prove",
            f"{lead} Requests were recorded here. Next: sort them into a test set.",
            next_tool="onpar_distill",
        )
    looked, calls = _last("onpar_scan")
    if not calls:
        if not path and eval_root() == Path.home().resolve():
            path = "<folder>"
        return at(
            "prove",
            f"{lead} Proof needs their own requests. Next: find where their code calls a paid "
            "model.",
            ask="Which folder holds the app that calls the paid model?",
            next_tool="onpar_scan",
            arguments={"path": path or "."},
        )
    uses = len(calls["findings"])
    return at(
        "prove",
        f"{lead} The scan of {looked.get('path', '.')!r} found {uses} sign"
        f"{'' if uses == 1 else 's'} of one in the code. To prove it on their traffic: record real "
        "requests (redacted before they are saved; onpar sits in the request path while it "
        "runs), then `onpar distill --out evalset.json`, then `onpar prove evalset.json`. Logs "
        f"they already have work too: `onpar distill --import FILE`. {wall}",
        person_runs="onpar observe --upstream https://api.openai.com/v1",
    )


def demo() -> None:
    """Walk it without an engine: goal, size, start by hand, skip, cost, proof."""
    import os
    import tempfile

    forget()
    first = step()
    assert first["step"] == "goal" and first["ask"] and first["next_tool"] == "onpar_next"
    was = {k: os.environ.get(k) for k in ("ONPAR_HOME", "ONPAR_EVAL_ROOT")}
    with tempfile.TemporaryDirectory() as d:
        os.environ |= {"ONPAR_HOME": f"{d}/home", "ONPAR_EVAL_ROOT": d}
        try:
            goal = "a chat assistant for one person"
            size = step(goal)
            if size["step"] == "plan":
                print("journey: nothing fits this machine, and it said so")
                print("ok")
                return
            assert size["next_tool"] == "onpar_weights" and size["arguments"]["ask_hub"]
            assert step(goal) == size, "the same machine, the same next step"
            assert step(goal, start=False)["step"] == "cost"
            last = step(goal, start=False, provider="none")
            assert last["step"] == "prove" and last["next_tool"] == "onpar_scan"
            note("onpar_scan", {"path": "."}, {"findings": []})
            assert step(goal, start=False, provider="none")["next_tool"] is None
        finally:
            forget()
            for k, v in was.items():
                os.environ.pop(k, None) if v is None else os.environ.update({k: v})
    print(f"journey: {len(STEPS)} steps, one tool named at each")
    print("ok")


if __name__ == "__main__":
    demo()
