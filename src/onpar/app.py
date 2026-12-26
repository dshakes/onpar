"""What the desktop app does, behind the page `onpar ui` serves.

[`ui`][onpar.ui] owns the HTTP surface and its checks. This owns the one engine
the app may be running and the answers its screens show. ADR-0032.

**Nothing here is a second implementation.** Planning and starting are
`launch.plan` and `launch.serve`; measuring is `measure.measure`; suggestions are
`advise.suggest`; prices are `host.survey`; receipts are `Receipt.render`. Every
action carries the `onpar` command that does the same thing, so a person can
check the app by typing it.

**It downloads nothing itself.** The engine fetches its own weights on first
start (see `launch`). What this adds is what the engine does not say first: the
repo, its size and the free disk, and a refusal to start until the person has
seen them.

**Memory only.** Test-bench messages, engine output and the egress ledger live in
this process and go with it. Engine output is read through a pipe rather than a
log file because an engine may print a prompt (invariant 4).
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
import re
import shlex
import shutil
import socket
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

from . import advise, cache, catalog, fit, hardware, launch, sdk
from .catalog import QUANT_BITS, ModelSpec
from .hardware import Hardware

__all__ = ["Choice", "Conflict", "Ledger", "Session", "cost", "demo", "goal", "receipts"]

GB = 1024**3

#: Average hours in a month, 8,760 / 12. What an always-on machine is billed for.
HOURS_PER_MONTH = 730

#: Lines of engine output kept. Enough to hold a Python traceback.
LOG_LINES = 200

#: How long a start may take, download included. `onpar run` waits 30 minutes;
#: here there is a Stop button, and 60 GB on a home line takes hours.
START_TIMEOUT_SECONDS = 6 * 3600.0

#: The one host weights may come from: the one `launch.MODEL_URL` asks.
HUB_HOST = urlparse(launch.MODEL_URL).hostname or ""

#: Variables that make an engine fetch from somewhere else.
HUB_OVERRIDES = ("HF_ENDPOINT", "MODEL_ENDPOINT")

#: How each engine writes its own name.
ENGINE_NAMES = {"mlx": "MLX", "vllm": "vLLM", "sglang": "SGLang", "ollama": "Ollama"}

#: `onpar advise`, for someone who does not run servers. The exact one is a press away.
PLAIN_ADVICE = {
    "measure-prefix-sharing": "If your prompts all start with the same text, measure how much. "
    "That text can be read once instead of every time.",
    "right-size-context": "Allow shorter conversations, if yours never get this long. "
    "It frees memory.",
    "verify-speculative-at-your-batch": "Check that the speed-up trick in use still helps when "
    "several people ask at once.",
    "spend-the-headroom": "There is memory to spare. A more precise copy of the model may "
    "answer better.",
    "consider-pd-disaggregation": "Long prompts and fast replies are competing. A second "
    "machine could take one of the two.",
    "state-a-latency-budget": "Decide how long a person should wait for a reply, so onpar can "
    "warn you when it takes longer.",
    "structured-output-unenforced": "This program does not enforce the format you asked for. "
    "Check each reply before you use it.",
}

MAX_CHAT_CHARS = 200_000
MAX_CHAT_TOKENS = 4096
MAX_GOAL_CHARS = 2000
#: The most requests at once a start may ask for.
MAX_CONCURRENCY = 1024
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
_SHARD = re.compile(r"-\d{5}-of-(\d{5})\.gguf$")


class Conflict(Exception):
    """The request was understood and the answer right now is no (HTTP 409)."""

    def __init__(self, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.extra = extra


# --------------------------------------------------------------------------- #
# What left this machine
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class Ledger:
    """Every outbound request the app caused, in order. Never written to disk."""

    entries: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=500))

    def add(self, host: str, why: str, by: str = "onpar") -> None:
        self.entries.append(
            {"at": time.strftime("%H:%M:%S"), "host": host, "why": why, "by": by},
        )


# --------------------------------------------------------------------------- #
# Weights: where they are, how big, and that the path stays inside the cache
# --------------------------------------------------------------------------- #


def repo_dir(repo: str, root: Path | None = None) -> Path:
    """The hub cache directory for `repo`, confirmed to sit directly inside the cache.

    Raises:
        ValueError: `repo` is not a plain `org/name`, or its directory is a link
            that leads somewhere else.
    """
    if not _REPO.fullmatch(repo) or ".." in repo:
        raise ValueError(f"not a model repo name: {repo!r}")
    base = root or cache.hub_dir()
    path = base / f"models--{repo.replace('/', '--')}"
    if path.resolve().parent != base.resolve():
        raise ValueError(f"{repo!r} would be stored outside the model cache: {path}")
    return path


def _safe_name(name: str) -> bool:
    """Whether a file name from a repo listing stays inside the repo's directory."""
    p = PurePosixPath(name)
    return bool(name) and not p.is_absolute() and ".." not in p.parts and "\\" not in name


def _wanted(name: str, tag: str) -> bool:
    """Whether the engine loads this file: one GGUF precision, or the repo's top level."""
    if tag:
        return launch.is_gguf_at(name, tag)
    return "/" not in name and name.endswith(
        (".safetensors", ".json", ".txt", ".model", ".jinja", ".tiktoken", ".py")
    )


def on_disk(repo: str, root: Path | None = None, *, commit: str = "*") -> int | None:
    """Bytes of weights if a complete copy of `repo` is cached, else None.

    Any copy counts unless `commit` names one. `repo` may carry llama.cpp's `:QUANT`
    suffix. An interrupted download has a directory and an index and not every file, so
    the files are what is checked.
    """
    name, _, tag = repo.partition(":")
    for snap in sorted((repo_dir(name, root) / "snapshots").glob(commit)):
        if tag:
            files = [
                p for p in snap.rglob("*.gguf") if _wanted(p.relative_to(snap).as_posix(), tag)
            ]
            shard = _SHARD.search(files[0].name) if files else None
            complete = bool(files) and (shard is None or len(files) == int(shard[1]))
        else:
            index = snap / "model.safetensors.index.json"
            files = sorted(snap.glob("*.safetensors"))
            if index.is_file():
                with contextlib.suppress(OSError, ValueError, KeyError, AttributeError):
                    named = set(
                        json.loads(index.read_text(encoding="utf-8"))["weight_map"].values()
                    )
                    files = [snap / n for n in sorted(named) if _safe_name(n)]
            complete = bool(files) and (snap / "config.json").is_file()
        if complete and all(p.is_file() for p in files):
            return sum(p.stat().st_size for p in files)
    return None


def _free_bytes(path: Path) -> int:
    while not path.exists():
        path = path.parent
    return shutil.disk_usage(path).free


@dataclass(frozen=True, slots=True)
class Weights:
    """What starting this model will fetch, and whether there is room for it."""

    repo: str
    folder: str
    #: Total size of the files the engine loads. None when the Hub did not say.
    total_bytes: int | None
    #: 0 when a complete copy is already here.
    to_fetch_bytes: int | None
    free_bytes: int
    #: Bytes in the folder before the start, and how many of them count.
    before_bytes: int = 0
    partial_bytes: int = 0

    @property
    def fits_disk(self) -> bool:
        return self.to_fetch_bytes is not None and self.to_fetch_bytes < self.free_bytes

    def fetched(self) -> int:
        """Bytes of this download on disk now."""
        now = cache._measure(Path(self.folder))[0] if Path(self.folder).is_dir() else 0
        got = max(0, now - self.before_bytes) + self.partial_bytes
        return min(got, self.total_bytes) if self.total_bytes else got


# --------------------------------------------------------------------------- #
# What the person chose
# --------------------------------------------------------------------------- #


def _number(value: Any, name: str, low: float, high: float) -> float:
    """A finite number in range from an untrusted body, or a sentence saying why not."""
    try:
        n = float(value)
    except (TypeError, ValueError) as e:
        raise ValueError(f"{name} must be a number, got {value!r:.40}") from e
    if isinstance(value, bool) or not math.isfinite(n) or not low <= n <= high:
        raise ValueError(f"{name} must be between {low:g} and {high:g}, got {value!r:.40}")
    return n


@dataclass(frozen=True, slots=True)
class Choice:
    """A model and the settings that decide how it is started."""

    model: str
    quant: str | None = None
    context: int = 32_768
    concurrency: int = 4
    engine: str | None = None

    @classmethod
    def of(cls, body: dict[str, Any]) -> Choice:
        """Validate a request body. Unknown models raise `KeyError`, as everywhere."""
        model = body.get("model")
        if not isinstance(model, str) or not model:
            raise ValueError("model is required")
        spec = catalog.get(model)
        quant, engine = body.get("quant") or None, body.get("engine") or None
        if quant is not None and quant not in QUANT_BITS:
            raise ValueError(f"unknown precision {quant!r:.40}")
        if engine is not None and engine not in {e.value for e in launch.Engine}:
            raise ValueError(f"unknown engine {engine!r:.40}")
        context = body.get("context", cls.__dataclass_fields__["context"].default)
        if isinstance(context, str):
            context = sdk.parse_size(context)
        return cls(
            spec.id,
            quant,
            int(_number(context, "context", 256, 10_000_000)),
            int(_number(body.get("concurrency", 4), "concurrency", 1, MAX_CONCURRENCY)),
            engine,
        )

    def flags(self) -> list[str]:
        out = ["--context", str(self.context), "--concurrency", str(self.concurrency)]
        if self.quant:
            out += ["--quant", self.quant]
        if self.engine:
            out += ["--engine", self.engine]
        return out

    def command(self, *more: str) -> str:
        return shlex.join(["onpar", "run", self.model, *self.flags(), *more])


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --------------------------------------------------------------------------- #
# The one engine
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _Running:
    """One start of one engine."""

    choice: Choice
    plan: launch.LaunchPlan
    weights: Weights
    started: float = field(default_factory=time.monotonic)
    log: deque[str] = field(default_factory=lambda: deque(maxlen=LOG_LINES))
    endpoint: launch.Endpoint | None = None
    ready_seconds: float | None = None
    stopping: bool = False


class Session:
    """The app's state: at most one engine, its measurement, and one trial change.

    One engine at a time on purpose. Two would share the memory each was sized
    against, and both verdicts would be wrong.
    """

    def __init__(self, hw: Hardware | None = None) -> None:
        self.hw = hw or hardware.detect()
        self.ledger = Ledger()
        self._lock = threading.RLock()
        self._closed = False
        self.state = "stopped"  # stopped planning starting ready stopping failed
        self.error = ""
        self.run: _Running | None = None
        self.measuring = False
        self.measurement: dict[str, Any] | None = None
        self.measure_error = ""
        self.trial: dict[str, Any] | None = None
        self._chats = 0
        self._workers: list[threading.Thread] = []

    # -- planning ----------------------------------------------------------- #

    def _exists(self, repo: str) -> bool:
        """`launch.hf_exists`, unless the answer is already on this disk."""
        name, _, tag = repo.partition(":")
        with contextlib.suppress(ValueError):
            # Any file from it is proof the repo is real; complete is a later question.
            # A GGUF repo is asked about one precision, so the file has to be that one.
            here = (repo_dir(name) / "snapshots").glob("*/**/*" if tag else "*/*")
            if any(not tag or launch.is_gguf_at(p.name, tag) for p in here):
                return True
        self.ledger.add(HUB_HOST, f"does {repo} exist?")
        return launch.hf_exists(repo)

    def weights(self, repo: str) -> Weights:
        """Size and place of `repo`. Asks the Hub only when there is no complete copy."""
        name, _, tag = repo.partition(":")
        folder = repo_dir(name)
        free = _free_bytes(folder)
        have = on_disk(repo)
        if have is not None:
            return Weights(repo, str(folder), have, 0, free)

        from .catalog_update import http_fetch

        self.ledger.add(HUB_HOST, f"how big is {name}?")
        try:
            listing = json.loads(http_fetch(launch.MODEL_URL.format(repo=name) + "?blobs=true"))
            files = [(str(s["rfilename"]), int(s.get("size") or 0)) for s in listing["siblings"]]
        except (OSError, ValueError, KeyError, TypeError):
            files = []
        for file, _size in files:
            if not _safe_name(file):
                raise Conflict(f"{name} lists a file outside its own folder ({file!r}); refused")
        total = sum(size for file, size in files if _wanted(file, tag)) or None
        before = cache._measure(folder)[0] if folder.is_dir() else 0
        partial = (
            sum(p.stat().st_size for p in (folder / "blobs").glob("*.incomplete"))
            if tag
            else before
        )
        return Weights(repo, str(folder), total, total, free, before, partial)

    def _plan(self, choice: Choice) -> tuple[launch.LaunchPlan, Weights]:
        p = launch.plan(
            choice.model,
            quant=choice.quant,
            context=choice.context,
            concurrency=choice.concurrency,
            engine=choice.engine,
            port=_free_port(),
            hw=self.hw,
            exists=self._exists,
        )
        if isinstance(p, launch.Refusal):
            raise Conflict(p.reason, tried=list(p.tried), next_step=p.next_step, absent=p.absent)
        return p, self.weights(p.repo)

    def preview(self, body: dict[str, Any]) -> dict[str, Any]:
        """What Start would do: the repo, its size, free disk and the command."""
        choice = Choice.of(body)
        p, w = self._plan(choice)
        return _described(choice, p, w)

    # -- starting and stopping ---------------------------------------------- #

    def deploy(self, body: dict[str, Any]) -> dict[str, Any]:
        """Start an engine. Refuses a download the person has not been shown."""
        choice = Choice.of(body)
        if sys.platform == "win32":  # before planning, which asks the Hub
            raise Conflict(launch.NO_WINDOWS_START)
        with self._lock:
            if self._closed or self.state not in ("stopped", "failed"):
                raise Conflict(
                    f"a model is already {self.state}; stop it first. "
                    f"One runs at a time, because each is sized for the whole machine"
                )
            self.state, self.error = "planning", ""
        try:
            self._launch(choice, accept=body.get("accept_download") is True)
        except BaseException:
            with self._lock:
                if self.state == "planning":
                    self.state = "stopped"
            raise
        self._work(self._await_ready)
        return self.status()

    def _launch(self, choice: Choice, *, accept: bool) -> None:
        """Plan, check the download, spawn. Leaves `state` at `starting`."""
        p, w = self._plan(choice)
        if w.to_fetch_bytes != 0:
            _check_download(w, accept, _described(choice, p, w))
            self.ledger.add(HUB_HOST, f"download {w.repo}", by=f"{p.engine} (engine process)")
        else:
            self.ledger.add(
                HUB_HOST,
                f"{p.engine} may check {w.repo} for updates; onpar cannot see its requests",
                by=f"{p.engine} (engine process)",
            )
        run = _Running(choice, p, w)
        with self._lock:
            # The spawn is inside the lock, so `close` can never miss one.
            if self._closed or self.state != "planning":
                raise Conflict("stopped before it started")
            run.endpoint = launch.serve(
                p, wait=False, echo=lambda line: run.log.append(line.strip()), piped=True
            )
            self.run, self.state = run, "starting"
            self.measurement, self.measure_error = None, ""
        threading.Thread(target=_read_log, args=(run,), daemon=True).start()

    def _await_ready(self) -> None:
        """Wait for a completed token; record how the start ended."""
        run = self.run
        if run is None or run.endpoint is None:
            return
        try:
            ep = launch.wait_ready(run.endpoint, run.plan, timeout=START_TIMEOUT_SECONDS)
        except (ChildProcessError, TimeoutError) as e:
            time.sleep(0.2)  # let the reader take the engine's last lines
            with self._lock:
                if self.run is run and not run.stopping:
                    self.state, self.error = "failed", str(e)
            return
        with self._lock:
            if self.run is run and self.state == "starting":
                run.ready_seconds = ep.ready_seconds
                self.state = "ready"

    def stop(self) -> dict[str, Any]:
        """Stop the engine this app started, and any trial in progress."""
        with self._lock:
            if self.trial and self.trial["state"] == "running":
                self.trial = None
            if self.state in ("stopped", "stopping"):
                return self.status()
        self._halt()
        return self.status()

    def _halt(self, then: str = "stopped") -> None:
        with self._lock:
            run = self.run
            self.state, self.error = "stopping", ""
            if run is not None:
                run.stopping = True
        left = run.endpoint.stop() if run is not None and run.endpoint is not None else ()
        with self._lock:
            if left:
                self.state = "failed"
                self.error = (
                    f"{len(left)} process(es) would not stop and may still hold memory: "
                    f"{', '.join(map(str, left))}"
                )
            else:
                self.state = then

    def close(self) -> None:
        """Stop everything this session started. Nothing can start afterwards."""
        with self._lock:
            self._closed, self.trial = True, None
        self._halt()
        for w in self._workers:
            w.join(timeout=5)

    def _work(self, fn: Callable[[], None]) -> None:
        t = threading.Thread(target=fn, daemon=True)
        self._workers = [w for w in self._workers if w.is_alive()] + [t]
        t.start()

    # -- what is happening --------------------------------------------------- #

    def status(self) -> dict[str, Any]:
        with self._lock:
            run = self.run
            alive = run and run.endpoint and run.endpoint.process.poll() is None
            if self.state == "ready" and not alive:
                self.state = "failed"
                self.error = "the engine exited on its own; its last lines are below"
            out: dict[str, Any] = {
                "state": self.state,
                "error": self.error,
                "measuring": self.measuring,
                "measurement": self.measurement,
                "measure_error": self.measure_error,
                "trial": self.trial,
            }
        if run is None:
            return out
        out |= _described(run.choice, run.plan, run.weights)
        out |= {
            "pid": run.endpoint.pid if run.endpoint else None,
            "elapsed_seconds": round(time.monotonic() - run.started),
            "ready_seconds": run.ready_seconds,
            "log": list(run.log)[-12:],
        }
        total, state = run.weights.to_fetch_bytes, self.state
        if state == "starting" and total:
            got = run.weights.fetched()
            out["fetched_bytes"] = got
            out["phase"] = "downloading" if got < total else "loading"
        elif state == "starting":
            out["phase"] = "loading"
        else:
            out["phase"] = state
        return out

    def _ready(self) -> _Running:
        """The running engine, or a sentence about why there is none to use."""
        self.status()  # notices an engine that died
        if self.state != "ready" or self.run is None or self.run.endpoint is None:
            raise Conflict("no model is running; start one in Deploy first")
        return self.run

    # -- optimising ----------------------------------------------------------- #

    def measure(self) -> dict[str, Any]:
        """Start a measurement. `status` carries the result."""
        with self._lock:
            run = self._ready()
            self._idle()
            self.measuring, self.measure_error = True, ""
        self._work(lambda: self._measure(run))
        return self.status()

    def _idle(self) -> None:
        """Anything else using the engine would be measured along with it."""
        if self.measuring:
            raise Conflict("a measurement is running; wait for it to finish")
        if self._chats:
            raise Conflict("the test bench is waiting for a reply; let it finish first")
        if self.trial and self.trial["state"] == "running":
            raise Conflict("a change is being tried; wait for it to finish")

    def _measure(self, run: _Running) -> None:
        from . import measure as M
        from .crew import remember_measurement

        p = run.plan
        try:
            result = M.measure(p.base, p.repo, cores=self.hw.cores)
            if result.context_tokens:
                result = M.against_roofline(
                    result, p.model, p.quant, self.hw, basis=f"--quant {p.quant}"
                )
            if result.usable:
                remember_measurement(
                    self.hw.name,
                    p.engine,
                    p.model.id,
                    p.quant,
                    float(result.median or 0),
                    basis=f"--quant {p.quant}",
                )
            ttft = sorted(s.ttft_seconds for s in result.samples)
            doc = json.loads(result.to_json()) | {
                "text": result.render(),
                "ttft_ms": round(ttft[len(ttft) // 2] * 1000),
                "choice": asdict(run.choice),
            }
            with self._lock:
                if self.run is run:
                    self.measurement = doc
        except (OSError, ValueError) as e:
            with self._lock:
                if self.run is run and not run.stopping:
                    self.measure_error = str(e)
        finally:
            with self._lock:
                self.measuring = False

    def suggestions(self) -> dict[str, Any]:
        """`onpar advise` for the running model, with the change each one allows."""
        run = self._ready()
        choice, p = run.choice, run.plan
        req, plan = self._configured(choice, p)
        rows = []
        for s in advise.suggest(req, plan):
            change = self._change_for(s.id, choice, p)
            command = replace(choice, **change).command() if change else None
            rows.append(
                asdict(s)
                | {"impact": s.impact.value, "change": change, "command": command}
                | {"plain": PLAIN_ADVICE.get(s.id, s.action)}
            )
        named = replace(choice, quant=p.quant, engine=p.engine)
        return {
            "suggestions": rows,
            "command": shlex.join(["onpar", "advise", "--model", choice.model, *named.flags()]),
        }

    def _configured(self, choice: Choice, p: launch.LaunchPlan) -> tuple[Any, Any]:
        from .plan import Requirements, Workload, plan

        req = Requirements(
            Workload.INTERACTIVE, concurrency=choice.concurrency, context=choice.context
        )
        return req, plan(self.hw, req, p.model, p.quant, launch.Engine(p.engine))

    def _change_for(
        self, suggestion: str, choice: Choice, p: launch.LaunchPlan
    ) -> dict[str, Any] | None:
        """The launch setting that acts on this suggestion, or None.

        Only settings the engine is started with. "State a latency budget" is good
        advice and nothing a restart can try.
        """
        if suggestion == "spend-the-headroom":
            wider = [
                q
                for q in fit.loadable(p.model, p.engine)
                if QUANT_BITS[p.quant] < QUANT_BITS[q] <= 8
                and fit.solve(
                    p.model, q, self.hw, choice.context, choice.concurrency, p.engine
                ).feasible
            ]
            return {"quant": min(wider, key=lambda q: QUANT_BITS[q])} if wider else None
        if suggestion == "right-size-context":
            half = replace(choice, context=choice.context // 2)
            # MLX has no context flag: the restart would run the same command, and
            # comparing it with itself would report noise as an effect.
            now, then = (self._configured(c, p)[1].command(p.repo) for c in (choice, half))
            return {"context": half.context} if now != then else None
        return None

    def try_change(self, body: dict[str, Any]) -> dict[str, Any]:
        """Restart with one suggested change, measure again, keep both numbers."""
        with self._lock:
            run = self._ready()
            self._idle()
            if self.measurement is None:
                raise Conflict("measure first; without a before there is nothing to compare")
            change = body.get("change")
            offered = [s["change"] for s in self.suggestions()["suggestions"] if s["change"]]
            if change not in offered:
                raise ValueError(f"not a change onpar suggested for this model: {change!r:.80}")
            after = replace(run.choice, **change)
        accept = body.get("accept_download") is True
        p, w = self._plan(after)
        if w.to_fetch_bytes != 0:
            _check_download(w, accept, _described(after, p, w))
        with self._lock:
            self._ready()
            self._idle()
            trial = self.trial = {
                "state": "running",
                "change": change,
                "before": self.measurement,
                "after": None,
                "error": "",
                "command": after.command(),
            }
        self._work(lambda: self._run_trial(trial, run.choice, after, accept))
        return self.status()

    def _restart(self, trial: dict[str, Any], choice: Choice, accept: bool) -> str:
        """Swap the engine for `choice`. Returns "" when it is ready, else why not."""
        with self._lock:
            if self.trial is not trial or self._closed:
                return "cancelled"
        self._halt(then="planning")
        if self.state != "planning":
            return self.error
        with self._lock:
            # Stop may have been pressed while the old engine was going down.
            if self.trial is not trial or self._closed:
                self.state = "stopped"
                return "cancelled"
        try:
            self._launch(choice, accept=accept)
        except (Conflict, ValueError, OSError) as e:
            with self._lock:
                self.state = "failed" if self.state == "planning" else self.state
                self.error = str(e)
            return str(e)
        self._await_ready()
        return "" if self.state == "ready" else self.error or "stopped"

    def _run_trial(self, trial: dict[str, Any], old: Choice, new: Choice, accept: bool) -> None:
        why = self._restart(trial, new, accept)
        run = self.run
        if not why and run is not None:
            self.measuring = True
            self._measure(run)
            why = self.measure_error
        if why and self.trial is trial:
            # The person had a working model before they pressed the button.
            back = self._restart(trial, old, accept=False)
            self.measurement = trial["before"] if not back else None
            why += "" if not back else f". Going back failed too: {back}"
        with self._lock:
            if self.trial is trial:
                trial |= {
                    "state": "failed" if why else "done",
                    "error": why,
                    "after": None if why else self.measurement,
                }
                self.trial = dict(trial)

    def keep(self) -> dict[str, Any]:
        """Accept the change that was tried. The engine is already running it."""
        with self._lock:
            if self.trial and self.trial["state"] == "running":
                raise Conflict("the change is still being tried")
            self.trial = None
        return self.status()

    def revert(self) -> dict[str, Any]:
        """Go back to the settings from before the change."""
        with self._lock:
            done = self.trial
            if done is None or done["state"] != "done":
                raise Conflict("there is no tried change to undo")
            self._idle()
            old = Choice(**done["before"]["choice"])
            trial = self.trial = done | {"state": "running", "change": {}, "after": None}
            trial["command"] = old.command()

        def back() -> None:
            why = self._restart(trial, old, accept=False)
            with self._lock:
                if self.trial is trial:
                    self.measurement = None if why else done["before"]
                    self.trial = done | {"state": "failed", "error": why} if why else None

        self._work(back)
        return self.status()

    # -- using ----------------------------------------------------------------- #

    def chat(self, body: dict[str, Any], send: Callable[[dict[str, Any]], None]) -> None:
        """One reply, streamed to `send` as it arrives, then its timing.

        The conversation is whatever the caller sends; nothing is kept here.
        Raises before the first `send` when the request itself is wrong.
        """
        from http.client import HTTPException

        from . import measure as M

        messages = _messages(body.get("messages"))
        limit = int(_number(body.get("max_tokens", 512), "max_tokens", 1, MAX_CHAT_TOKENS))
        with self._lock:
            run = self._ready()
            if self.measuring or (self.trial and self.trial["state"] == "running"):
                raise Conflict("a measurement is running; a prompt now would spoil it")
            self._chats += 1
        said = False

        def on_text(text: str) -> None:
            nonlocal said
            said = True
            send({"text": text})

        try:
            s = M._decode_once(
                run.plan.base,
                run.plan.repo,
                "",
                messages=messages,
                on_text=on_text,
                max_tokens=limit,
                timeout=300.0,
            )
            send(
                {
                    "done": True,
                    "ttft_ms": round(s.ttft_seconds * 1000),
                    "tokens": s.tokens + 1,
                    "tokens_per_sec": round(s.tokens_per_sec, 1),
                }
            )
        except ConnectionError:
            raise  # either side hung up; the page closing is the usual reason
        except (OSError, ValueError, HTTPException) as e:
            # A one-word reply has no gap between tokens to time.
            send({"done": True, "note": "too short to time"} if said else {"error": str(e)})
        finally:
            with self._lock:
                self._chats -= 1

    # -- home ------------------------------------------------------------------- #

    def ready_to_start(self, base: Choice | None = None) -> list[dict[str, Any]]:
        """Catalogue models with a complete copy already on this disk, biggest first.

        `base` carries the settings each has to fit at; its model is ignored.
        """
        base = base or Choice("")
        engine = base.engine or fit.recommend_runtime(self.hw, base.context, base.concurrency)[0]
        out = []
        for m in catalog.load():
            for quant in fit.quant_preference(fit.loadable(m, engine)):
                f = fit.solve(m, quant, self.hw, base.context, base.concurrency, engine)
                repo = _cached_repo(m, quant, engine) if f.feasible else None
                if repo:
                    out.append(
                        {
                            "model": m.id,
                            "name": m.name,
                            "quant": quant,
                            "repo": repo,
                            "bytes": on_disk(repo),
                            "params_b": m.params_b,
                            "command": replace(base, model=m.id, quant=quant).command(),
                        }
                    )
                    break
        return sorted(out, key=lambda r: -r["params_b"])

    def home(self) -> dict[str, Any]:
        """The machine in a sentence, what is on disk, and one next step."""
        hw, have = self.hw, self.ready_to_start()
        speed = f", {hw.bandwidth_gbps:g} GB/s memory" if hw.bandwidth_gbps else ""
        return {
            "machine": (
                f"{hw.name} with {hw.total_gb:.0f} GB of memory{speed}. "
                f"Models can use about {hw.usable_gb:.0f} GB of it."
            ),
            "on_disk": have,
            "next": self._next(have),
            "engine": engine_here(hw),
        }

    def _next(self, have: list[dict[str, Any]]) -> dict[str, Any]:
        state, run = self.state, self.run
        if state == "ready" and run is not None:
            if self.measurement is None:
                return _step(
                    "Measure how fast it really is",
                    f"{run.plan.model.name} is running. Its speed is still an estimate.",
                    measure_command(run.plan),
                    "optimize",
                    "measure",
                )
            return _step(
                "Ask it something you would ask your current model",
                "It is running and measured. Next is whether its answers are good enough."
                if self.measurement["measured"]
                else "It is running. Its last timing was not usable as a measurement; "
                "Optimize says why. You can still try its answers.",
                _curl(run.plan),
                "use",
            )
        if state in ("planning", "starting", "stopping"):
            return _step("Wait for the model to finish " + state, "", "", "deploy")
        if state == "failed":
            return _step("See why the last start failed", self.error, "", "deploy")
        if have:
            top = have[0]
            return _step(
                f"Start {top['name']}",
                f"{top['name']} is already on this disk ({top['bytes'] / GB:.1f} GB), so "
                f"nothing needs downloading.",
                top["command"],
                "deploy",
                "deploy",
                {"model": top["model"], "quant": top["quant"]},
            )
        return _step(
            "Pick a model that fits this machine",
            "None is downloaded yet.",
            "onpar fit --context 32k --concurrency 4",
            "explore",
        )


def _step(
    label: str,
    why: str,
    command: str,
    screen: str,
    action: str | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One thing the person can start. `command` is what they could type instead."""
    return {
        "label": label,
        "why": why,
        "command": command,
        "screen": screen,
        "action": action,
        "body": body or {},
    }


def _curl(p: launch.LaunchPlan) -> str:
    """One prompt to the running model, as a line that works when pasted."""
    body = json.dumps({"model": p.repo, "messages": [{"role": "user", "content": "Hello"}]})
    url = f"{p.base}/v1/chat/completions"
    return shlex.join(["curl", url, "-H", "Content-Type: application/json", "-d", body])


def _described(choice: Choice, p: launch.LaunchPlan, w: Weights) -> dict[str, Any]:
    """A plan as the page shows it: the command to type, and what it will fetch."""
    f = p.fit
    return {
        "choice": asdict(choice),
        "name": p.model.name,
        "license": p.model.license,
        "quant": p.quant,
        "engine": p.engine,
        "engine_why": p.engine_why,
        "command": choice.command("--port", str(p.port)),
        "engine_command": p.command,
        "endpoint": f"{p.base}/v1",
        "served_model": p.repo,
        "measure_command": measure_command(p),
        "total_gb": round(f.total_bytes / GB, 1),
        "usable_gb": round(f.usable_bytes / GB, 1),
        "tokens_per_sec_estimate": round(f.tokens_per_sec, 1) if f.tokens_per_sec else None,
        "memory": memory(f),
        "gaps": list(p.gaps),
        "notes": list(p.notes),
        "weights": asdict(w) | {"fits_disk": w.fits_disk},
    }


def memory(f: fit.Fit) -> dict[str, float]:
    """Where a model's memory goes, in GB. The parts add up to the total."""
    return {
        "weights_gb": f.weight_bytes / GB,
        "kv_gb": f.kv_bytes / GB,
        "overhead_gb": f.overhead_bytes / GB,
        "total_gb": f.total_bytes / GB,
        "usable_gb": f.usable_bytes / GB,
    }


def engine_here(hw: Hardware, name: str | None = None) -> dict[str, Any]:
    """An engine, and whether its program is on this computer.

    Without a `name`, the one a default start would use.
    """
    from .engines import adapter_for

    base, why = Choice(""), ""
    if name is None:
        name, why = fit.recommend_runtime(hw, base.context, base.concurrency)
    adapter = adapter_for(name)
    program = adapter.help_argv[0] if adapter and adapter.help_argv else name
    return {
        "name": name,
        "why": why,
        "installed": shutil.which(program) is not None,
        "install": launch.INSTALL_HINT.get(name)
        or ("brew install llama.cpp" if (name, hw.kind) == ("llama.cpp", "apple") else None),
    }


def measure_command(p: launch.LaunchPlan) -> str:
    """The `onpar measure` line for what this app is running."""
    return shlex.join(
        [
            *("onpar", "measure", "--endpoint", p.base, "--model", p.model.id),
            *("--quant", p.quant, "--engine", p.engine, "--served-model", p.repo),
        ]
    )


def _check_download(w: Weights, accepted: bool, shown: dict[str, Any]) -> None:
    """Every reason not to let an engine start fetching."""
    for var in HUB_OVERRIDES:
        elsewhere = os.environ.get(var)
        if elsewhere and urlparse(elsewhere).hostname != HUB_HOST:
            raise Conflict(
                f"{var} points the engine at {elsewhere!r}; this app downloads only from "
                f"{HUB_HOST}. Unset it, or use `onpar run` in that shell"
            )
    if w.total_bytes is None:
        raise Conflict(
            f"{HUB_HOST} did not say how big {w.repo} is, so this will not start fetching it",
            preview=shown,
        )
    if not w.fits_disk:
        raise Conflict(
            f"{w.repo} needs {w.total_bytes / GB:.1f} GB and {w.free_bytes / GB:.1f} GB is free",
            preview=shown,
        )
    if not accepted:
        raise Conflict(
            f"this downloads {w.total_bytes / GB:.1f} GB first; confirm it in Download",
            confirm_download=True,
            preview=shown,
        )


def _read_log(run: _Running) -> None:
    """Move the engine's output into memory, a line at a time, until it closes."""
    pipe = run.endpoint.process.stdout if run.endpoint else None
    if pipe is None:
        return
    with contextlib.suppress(ValueError, OSError):  # closed under us at exit
        for line in io.TextIOWrapper(pipe, encoding="utf-8", errors="replace"):
            if line.strip():
                run.log.append(line.rstrip()[:500])


def _cached_repo(m: ModelSpec, quant: str, engine: str) -> str | None:
    """The repo a start would use, if a complete copy of it is on disk."""
    for repo in launch.candidates(m, quant, engine):
        full = f"{repo}:{launch.GGUF_SUFFIX[quant]}" if engine == "llama.cpp" else repo
        with contextlib.suppress(ValueError):
            if on_disk(full) is not None:
                return full
    return None


def _messages(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("messages must be a non-empty list")
    out = []
    for m in raw:
        ok = isinstance(m, dict) and m.get("role") in ("user", "assistant")
        if not ok or not isinstance(m.get("content"), str):
            raise ValueError("each message needs a role of user or assistant and text content")
        out.append({"role": m["role"], "content": m["content"]})
    if sum(len(m["content"]) for m in out) > MAX_CHAT_CHARS:
        raise ValueError(f"the conversation is over {MAX_CHAT_CHARS:,} characters; start a new one")
    return out


# --------------------------------------------------------------------------- #
# Explore, Prove, Cost
# --------------------------------------------------------------------------- #


def refusal(model: str, context: str, concurrency: int, hw: Hardware) -> dict[str, str] | None:
    """Why `onpar run` would refuse this model here, and its ways out. None if it fits."""
    m, ctx = catalog.get(model), sdk.parse_size(context)
    f = fit.size(m, hw, ctx, concurrency)
    if f.feasible:
        return None
    r = launch._does_not_fit(m, hw, ctx, concurrency, f.engine or "")
    return {"reason": r.reason, "next_step": r.next_step}


def explain(q: dict[str, Any], hw: Hardware) -> dict[str, Any]:
    """The arithmetic for one model at the settings chosen, and the same figures as fields.

    With no precision named it is `onpar fit --explain`. With one, it is the size
    `onpar run --quant` checks, so the page never explains q8 beside a q4 start.
    """
    choice = Choice.of(q)
    m = catalog.get(choice.model)
    if choice.quant or choice.engine:
        engine = choice.engine or fit.recommend_runtime(hw, choice.context, choice.concurrency)[0]
        quant = choice.quant
        if quant and quant not in m.quants and quant not in fit.loadable(m, engine):
            raise ValueError(f"{m.id} does not publish {quant!r}; it has {', '.join(m.quants)}")
        f = (
            fit.solve(m, quant, hw, choice.context, choice.concurrency, engine)
            if quant
            else fit.size(m, hw, choice.context, choice.concurrency, engine)
        )
        command = choice.command("--dry-run")
    else:
        f = fit.size(m, hw, choice.context, choice.concurrency)
        command = shlex.join(["onpar", "fit", "--explain", m.id, *choice.flags()])
    no = None
    if not f.feasible:
        r = launch._does_not_fit(m, hw, choice.context, choice.concurrency, f.engine or "")
        no = {"reason": r.reason, "next_step": r.next_step}
    return {
        "model": m.id,
        "name": m.name,
        "quant": f.quant,
        "engine": f.engine,
        "memory": memory(f),
        "tokens_per_sec_estimate": f.tokens_per_sec,
        "arithmetic": f.explain(),
        # Null when it fits. The words `onpar run` would refuse with.
        "refusal": no,
        "command": command,
    }


def receipts() -> list[dict[str, Any]]:
    """The newest receipts under onpar's state directory, as `onpar receipt` prints them."""
    from .observe import state_dir
    from .prove.receipt import Receipt

    root = state_dir()
    files = [p for g in ("*.json", "receipts/*.json") for p in root.glob(g) if p.is_file()]
    out = []
    for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            r = Receipt.from_json(p.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue  # other JSON lives here too, `migration.json` for one
        out.append(
            {
                "path": str(p),
                "issued": r.issued,
                "candidate": r.candidate,
                "incumbent": r.incumbent,
                "text": r.render(),
                "command": shlex.join(["onpar", "receipt", str(p)]),
            }
        )
        if len(out) == 5:
            break
    return out


def proof() -> dict[str, Any]:
    """Receipts and where the migration stands. Reads; changes nothing."""
    from . import migrate
    from .observe import state_dir

    path = migrate.state_path()
    moving: dict[str, Any] | None = None
    if path.exists():
        try:
            st = migrate.load_state(path)
            moving = {
                "candidate": st.candidate,
                "started": st.started,
                "stage": st.stage().render(),
                "runs": [
                    {"when": r.when, "action": r.action, "items": r.items, "reason": r.reason}
                    for r in st.runs[-5:]
                ],
            }
        except (OSError, ValueError, TypeError) as e:
            moving = {"error": f"{path} could not be read: {e}"}
    return {
        "receipts": receipts(),
        "looked_in": str(state_dir()),
        "migration": moving,
        "migration_command": "onpar migrate --status",
    }


def gateway(session: Session, body: dict[str, Any]) -> dict[str, Any]:
    """Stage and health from a gateway the person names. Two GETs; moves nothing."""
    from .gateway_read import read_gateway

    url = body.get("url")
    if not isinstance(url, str):
        raise ValueError("url is required")
    session.ledger.add(urlparse(url).hostname or "?", "read gateway stage and health")
    seen = read_gateway(url)
    return {
        "stage": seen.stage.render(),
        "health": asdict(seen.health),
        "auto_rollback": seen.auto_rollback,
        "command": shlex.join(["curl", f"{url.rstrip('/')}/control/health"]),
    }


def cost(q: dict[str, Any], hw: Hardware) -> dict[str, Any]:
    """What a month of tokens costs rented, on this machine, and at a price you name.

    Every figure is an estimate and carries its own arithmetic. The closed
    model's price is the person's: a built-in list would be stale and unsourced.
    """
    from . import host

    choice = Choice.of(q)
    m = catalog.get(choice.model)
    volume = _number(q.get("mtok"), "million tokens a month", 0.001, 1e9)
    price = _number(q.get("closed"), "your current price per million tokens", 0, 1e6)
    rows = []

    def busy(f: fit.Fit) -> tuple[float, float, int]:
        """(tokens/s, busy hours, machines) for the volume. Raises if speed is unknown."""
        rate = f.aggregate_tokens_per_sec
        if not rate:
            raise ValueError(f"no speed estimate for {f.model.name} here")
        hours = volume * 1e6 / rate / 3600
        return rate, hours, max(1, math.ceil(hours / HOURS_PER_MONTH))

    def note(f: fit.Fit) -> str:
        spread = f.moe_batch_optimism
        if not spread or spread <= 1:
            return ""
        return f"Mixture-of-experts at this batch: real speed may be up to {spread:.1f}x lower."

    options = host.survey(m, context=choice.context, concurrency=choice.concurrency).options
    for o in options:
        if not o.usd_per_hour or not o.fit.aggregate_tokens_per_sec:
            continue
        rate, hours, n = busy(o.fit)
        month = o.usd_per_hour * HOURS_PER_MONTH * n
        rows.append(
            {
                "where": f"{o.provider.name} · {o.offer.label}",
                "kind": "rented",
                "month_usd": month,
                "usd_per_mtok": month / volume,
                "busy_usd_per_mtok": o.usd_per_mtok,
                "arithmetic": (
                    f"${o.usd_per_hour:g}/hour x {HOURS_PER_MONTH} hours x {n} machine(s) = "
                    f"${month:,.0f}/month, left on all month. {volume:g}M tokens at "
                    f"~{rate:,.0f} tok/s keeps it busy {hours:,.1f} hours; billed only for "
                    f"those it is ${o.usd_per_mtok or 0:,.2f} per million."
                ),
                "source": o.price_note,
                "note": note(o.fit),
            }
        )
    rows.sort(key=lambda r: r["month_usd"])

    own: dict[str, Any] | None = None
    f = fit.size(m, hw, choice.context, choice.concurrency, choice.engine)
    if not f.feasible:
        own = {"missing": f"{m.name} does not fit {hw.name} at these settings."}
    elif not f.aggregate_tokens_per_sec:
        own = {"missing": f"no speed estimate for {hw.name}, so no cost can be worked out."}
    elif not q.get("paid"):
        own = {"missing": "Type what the machine cost, its life and its power to see this."}
    else:
        paid = _number(q["paid"], "what the machine cost", 0, 1e8)
        months = _number(q.get("months"), "months you will keep it", 1, 600)
        watts = _number(q.get("watts"), "watts while busy", 0, 1e6)
        kwh = _number(q.get("kwh"), "price per kWh", 0, 100)
        rate, hours, n = busy(f)
        power = hours * watts / 1000 * kwh
        month = paid / months * n + power
        own = {
            "where": f"{hw.name} (this machine)",
            "kind": "owned",
            "month_usd": month,
            "usd_per_mtok": month / volume,
            "arithmetic": (
                f"${paid:,.0f} / {months:g} months x {n} machine(s) = ${paid / months * n:,.2f}; "
                f"{volume:g}M tokens at ~{rate:,.0f} tok/s is {hours:,.1f} hours x "
                f"{watts:g} W x ${kwh:g}/kWh = ${power:,.2f}. Total ${month:,.2f}/month."
            ),
            "source": "the figures you typed",
            "note": note(f),
        }
    return {
        "closed": {
            "month_usd": volume * price,
            "usd_per_mtok": price,
            "arithmetic": f"{volume:g}M tokens x ${price:g} = ${volume * price:,.2f}/month",
        },
        "owned": own,
        "rented": rows[:6],
        "basis": (
            "Estimates. Speeds are memory-bandwidth ceilings, not measurements, and count "
            "output tokens only, with every request slot full. Staff time is not included, "
            "and cheaper is not the same as good enough: only a receipt says that."
        ),
        "command": shlex.join(["onpar", "host", m.id, *choice.flags()[:4]]),
        "where_command": shlex.join(["onpar", "where", m.id, *choice.flags()[:4]]),
    }


# --------------------------------------------------------------------------- #
# The agent bar
# --------------------------------------------------------------------------- #

#: Goal words to a plan, first match wins. A table and not a model: it runs with
#: nothing installed, gives the same answer twice, and cannot invent an action.
INTENTS: tuple[tuple[str, str], ...] = (
    ("stop", r"^\W*(please\s+)?(stop|quit|unload|shut\s*down)\b"),
    ("slow", r"\b(slow|slower|fast|faster|speed|latency|optimi[sz]e|tune|tok/s)\b"),
    ("cost", r"\b(cost|costs|price|cheap|cheaper|save|spend|bill|rent)\b"),
    (
        "prove",
        r"\b(as good|good enough|replace|compare|prove|quality|on par|switch|migrate)\b",
    ),
    ("explore", r"^\W*(what|which|show|list)\b|\bwill .* fit\b"),
    ("run", r"\b(run|start|deploy|serve|launch|download|try|use|install)\b"),
)


def _named_model(text: str) -> ModelSpec | None:
    """A catalogue model the text names, by id or display name; the longest wins."""
    low = text.lower()
    hits = [m for m in catalog.load() if m.id.lower() in low or m.name.lower() in low]
    return max(hits, key=lambda m: len(m.id), default=None)


def goal(session: Session, text: str) -> dict[str, Any]:
    """Turn a sentence into steps the person starts one at a time. Starts nothing.

    `intent` is None when no words match; the page then hands the sentence to the
    build conversation, which asks a question instead.
    """
    from . import crew

    text = text.strip()
    if not text:
        raise ValueError("say what you want to do")
    if len(text) > MAX_GOAL_CHARS:
        raise ValueError(f"that is over {MAX_GOAL_CHARS:,} characters; say it shorter")
    intent = next((name for name, rx in INTENTS if re.search(rx, text, re.I)), None)
    run = session.run if session.state == "ready" else None
    named = _named_model(text)
    say, steps = "", []

    if intent == "stop":
        say = "This stops the engine the app started, and nothing else."
        steps = [_step("Stop the model", "Frees its memory.", "Ctrl-C in `onpar run`", "deploy")]
        steps[0]["action"] = "stop" if session.state != "stopped" else None
    elif intent == "slow":
        if run is None:
            say = "No model is running, so there is nothing to time yet."
            steps = [session.home()["next"]]
        else:
            say = "Speed here is limited by memory bandwidth. Measure first, then change one thing."
            steps = [
                _step(
                    "Measure it",
                    "Five timed replies, compared with the estimate.",
                    measure_command(run.plan),
                    "optimize",
                    "measure",
                ),
                _step(
                    "See what limits it",
                    "The arithmetic behind the estimate.",
                    f"onpar fit --explain {run.choice.model} --context {run.choice.context} "
                    f"--concurrency {run.choice.concurrency}",
                    "explore",
                ),
                _step(
                    "Look at suggestions",
                    "Try one, compare, keep or undo.",
                    session.suggestions()["command"],
                    "optimize",
                ),
            ]
    elif intent == "cost":
        m = named or (run.plan.model if run else None)
        say = "You type your current price and volume; onpar works out the rest."
        steps = [
            _step(
                "Compare the monthly cost",
                "Rented and owned hardware against what you pay now.",
                f"onpar host {m.id if m else '<model>'}",
                "cost",
                None,
                {"model": m.id} if m else {},
            )
        ]
    elif intent == "prove":
        say = (
            "Only your own requests can answer that. The app shows the result; the "
            "recording and the scoring run in a terminal, and nothing here moves traffic."
        )
        steps = [
            _step(
                "Record real requests",
                "Redacted before they are saved.",
                "onpar observe --upstream <your API>",
                "prove",
            ),
            _step("Turn them into a test set", "", "onpar distill", "prove"),
            _step(
                "Score the open model on them",
                "Writes a receipt this app can show.",
                "onpar prove evalset.json --candidate-endpoint "
                + (run.plan.base + "/v1" if run else "<endpoint>")
                + " --out ~/.onpar/receipt.json",
                "prove",
            ),
        ]
    elif intent == "explore":
        say = "These are the models sized for this machine, best first."
        steps = [
            _step(
                "See what fits",
                "",
                "onpar fit --context 32k --concurrency 4",
                "explore",
                None,
                {"model": named.id} if named else {},
            )
        ]
    elif intent == "run":
        say, steps = _run_steps(session, text, named, crew)
    return {
        "goal": text,
        "intent": intent,
        # A goal that names no model is the agents' to answer, on Home.
        "named": named.id if named else None,
        "say": say,
        "steps": steps,
    }


def start_steps(choice: Choice) -> list[dict[str, Any]]:
    """From a chosen model to a first reply, one press at a time."""
    body = asdict(choice)
    return [
        _step(
            "Check the download",
            "Repo, size and free disk. Fetches nothing.",
            choice.command("--dry-run"),
            "download",
            "plan",
            body,
        ),
        _step("Start it", "Asks first if weights are missing.", choice.command(), "deploy")
        | {"action": "deploy", "body": body},
        _step("Measure it", "Once it is ready.", "onpar measure", "optimize", "measure"),
        _step("Ask it something", "Your own prompt, timed.", "", "use"),
    ]


def agents(session: Session, body: dict[str, Any], send: Callable[[dict[str, Any]], None]) -> None:
    """Run the crew on a goal, sending each agent's progress as it happens.

    Computes and nothing else: no file, no request, no engine. The result carries the
    steps the page would run for the pick, and for each model that could stand in.
    """
    from . import start

    text = body.get("goal")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("say what you want to build")
    if len(text) > MAX_GOAL_CHARS:
        raise ValueError(f"that is over {MAX_GOAL_CHARS:,} characters; say it shorter")

    def tell(step: dict[str, Any]) -> None:
        r = step.get("result")
        if r and r["ok"]:
            for pick in (r, r["instead"], *r["next_best"]):
                if pick:
                    pick["steps"] = start_steps(Choice(**pick["body"]))
        send(step)

    start.play(text, session.hw, tell)


#: One writer at a time: two windows could otherwise both read the file before either wrote.
_ADDING = threading.Lock()


def _agent_change(name: Any) -> tuple[Any, Any]:
    """The client and what adding onpar would change. Local actions are never part of it.

    Raises:
        ValueError: not one of the clients onpar knows, or one with a file per project.
        clients.Refused: its file cannot be edited safely.
    """
    from . import clients

    if not isinstance(name, str):
        raise ValueError(f"client must be a name, got {name!r:.40}")
    c = clients.client(name)
    if c.project:
        # The app has no project. Its working folder is wherever it was opened from.
        raise ValueError(
            f"{c.title} keeps this in each project. In the project's folder, run: "
            f"onpar mcp install --client {c.id}"
        )
    return c, clients.change(c, Path.home(), Path.cwd(), clients.server_command())


def coding_agents() -> dict[str, Any]:
    """The coding agents found here, and for each the exact change. Writes nothing."""
    from . import clients

    home, cwd = Path.home(), Path.cwd()
    rows = []
    for c in clients.detect(home, cwd):
        if c.project:
            continue
        row = clients.state(c, home, cwd) | {
            "diff": "",
            "new_file": False,
            "refused": "",
            "paste": "",
            "note": c.note,
            "terminal": f"onpar mcp install --client {c.id}",
        }
        try:
            _, ch = _agent_change(c.id)
            row |= {"diff": ch.diff, "new_file": ch.before is None}
        except clients.Refused as e:
            row |= {
                "refused": clients.tidy(e, home),
                "paste": clients.block(c, clients.server_command()),
            }
        rows.append(row)
    return {
        "agents": rows,
        "say": clients.SAY,
        "others": [c.title for c in clients.CLIENTS if not c.project],
        "list_command": "onpar mcp",
    }


def add_to_agent(body: dict[str, Any]) -> dict[str, Any]:
    """Write one coding agent's file, if the change is still the one the person was shown.

    Does what `onpar mcp install --client NAME` does (ADR-0035). The file is one of the
    fixed set in `clients`; nothing in `body` can name another.
    """
    from . import clients

    home = Path.home()
    with _ADDING:
        try:
            c, ch = _agent_change(body.get("client"))
            shown = {"file": clients.tidy(ch.path, home), "diff": ch.diff}
            if not ch.needed:
                return {"added": False, "file": shown["file"], "backup": None}
            if (body.get("file"), body.get("diff")) != (shown["file"], shown["diff"]):
                raise Conflict(
                    "nothing was changed, because this is not the change you were shown",
                    next_step="Look at the change again, then add it.",
                    **shown,
                )
            backup = clients.write(ch)
        except (clients.Refused, OSError) as e:
            raise Conflict(
                clients.tidy(e, home),
                next_step=f"`onpar mcp install --client {body.get('client')} --print` shows what "
                "to add by hand.",
            ) from e
    kept = clients.tidy(backup, home) if backup else None
    return {"added": True, "file": shown["file"], "backup": kept}


def _settings_path() -> Path:
    from .observe import state_dir

    return state_dir() / "app" / "settings.json"


def technical() -> bool:
    """Whether this person asked to see the agents' working. Hidden until they do."""
    try:
        doc = json.loads(_settings_path().read_text(encoding="utf-8"))
        return doc["technical"] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def set_technical(body: dict[str, Any]) -> dict[str, bool]:
    """Remember whether to show the working. On disk, not in the page:
    the window's port changes each launch."""
    from .atomicio import atomic_write_json

    want = body.get("technical")
    if not isinstance(want, bool):
        raise ValueError(f"technical must be true or false, got {want!r:.40}")
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, {"technical": want})
    return {"technical": want}


def _run_steps(
    session: Session, text: str, named: ModelSpec | None, crew: Any
) -> tuple[str, list[dict[str, Any]]]:
    """Model and settings from the crew (no language model in it), as steps."""
    r = crew.conduct(text, hw=session.hw, persist=False)
    context, users = r.get("context") or 32_768, r.get("concurrency") or 4
    if named is not None:
        choice = Choice(named.id, None, context, users)
        say = f"You named {named.name}."
        if no := refusal(named.id, str(context), users, session.hw):
            return (
                f"{no['reason']}. {no['next_step']}",
                [
                    _step(
                        "See what does fit",
                        "",
                        f"onpar fit --context {context} --concurrency {users}",
                        "explore",
                    )
                ],
            )
    elif r.get("candidate"):
        model, _, quant = str(r.get("candidate")).partition(" at ")
        choice = Choice(model, quant or None, context, users)
        say = (
            f"{catalog.get(model).name} is the largest catalogue model that runs well here "
            f"for {r.get('use case')} at {context:,} tokens and {users} at once. Size is a "
            f"stand-in for ability: onpar has no ranking by skill, so try it on your own prompts."
        )
    else:
        return (r.blocks[-1].why if r.blocks else "Nothing fits that goal here."), [
            _step("Look at the models", "", "onpar fit", "explore")
        ]
    steps = start_steps(choice)
    here = [h for h in session.ready_to_start() if h["model"] != choice.model]
    if here and named is None:
        top = here[0]
        steps.append(
            _step(
                f"Or start {top['name']} now",
                f"Already on this disk ({top['bytes'] / GB:.1f} GB).",
                top["command"],
                "deploy",
                "deploy",
                {"model": top["model"], "quant": top["quant"]},
            )
            # Instead of the steps above, not after them.
            | {"alternative": True}
        )
    return say, steps


def demo() -> None:
    """Self-check. Run with `python -m onpar.app`. Touches no network, starts nothing."""
    import tempfile

    hw = Hardware("apple", "M4 Max", 128 * GB, 96 * GB, 546.0, 16)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        good = repo_dir("org/Model-4bit", root)
        assert good.parent == root
        for bad in ("../x", "org/../../x", "/etc/passwd", "org", "org/a/b", "org/..", ""):
            try:
                repo_dir(bad, root)
            except ValueError:
                continue
            raise AssertionError(f"{bad!r} was accepted as a repo")
        assert _safe_name("a/b.json") and not _safe_name("../b") and not _safe_name("/b")

        # An index naming a file that is not there is an interrupted download.
        snap = good / "snapshots" / "r1"
        snap.mkdir(parents=True)
        (snap / "config.json").write_text("{}", encoding="utf-8")
        (snap / "a.safetensors").write_bytes(b"1234")
        index = snap / "model.safetensors.index.json"
        index.write_text(
            '{"weight_map": {"x": "a.safetensors", "y": "b.safetensors"}}', encoding="utf-8"
        )
        assert on_disk("org/Model-4bit", root) is None
        (snap / "b.safetensors").write_bytes(b"12")
        assert on_disk("org/Model-4bit", root) == 6

    c = Choice.of({"model": "llama-3.1-8b", "quant": "q4", "context": "8k", "concurrency": 4})
    assert c.command() == "onpar run llama-3.1-8b --context 8192 --concurrency 4 --quant q4"

    # 1,000M tokens at a price is multiplication; an hour of rent is times 730.
    out = cost({"model": "llama-3.1-8b", "mtok": "1000", "closed": "2", "context": "8k"}, hw)
    assert out["closed"]["month_usd"] == 2000
    row = out["rented"][0]
    assert "x 730 hours" in row["arithmetic"] and row["month_usd"] > 0, row

    s = Session(hw)
    assert s.status()["state"] == "stopped"
    said = goal(s, "run the best coding model that fits")
    assert said["intent"] == "run" and said["steps"][1]["command"].startswith("onpar run ")
    assert goal(s, "why is it slow")["intent"] == "slow"
    assert goal(s, "blue")["intent"] is None
    assert not s.ledger.entries and s.run is None, "planning a goal must start and contact nothing"

    print(f"app: {len(INTENTS)} intents, one engine at a time")
    print("ok")


if __name__ == "__main__":
    demo()
