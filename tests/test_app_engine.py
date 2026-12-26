"""The app starts, measures, talks to and stops an engine, and leaves nothing behind.

The engine is a small stdlib server named `llama-server`, first on `PATH`. That is
the whole seam: `launch.plan` reads flags off its `--help`, `launch.serve` spawns
it, and readiness is a completed token, all exactly as with the real one. It also
starts a child of its own, because real engines do and that child is the process a
careless stop leaves holding the memory.
"""

from __future__ import annotations

import http.client
import inspect
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from conftest import needs_engine_start
from onpar import app, engines, launch
from onpar.hardware import Hardware

GB = 1024**3
M4 = Hardware("apple", "M4 Max", 128 * GB, 96 * GB, 546.0, 16)
SRC = Path(app.__file__).parents[1]
WANTS = {
    "model": "qwen3.5-4b",
    "engine": "llama.cpp",
    "quant": "q4",
    "context": 2048,
    "concurrency": 1,
}
REPO = "Qwen/Qwen3.5-4B-GGUF"
SAYS = ["Hello ", "<img src=x onerror=alert(1)>", " wor", "ld", "."]

FAKE = """#!{python}
import json, os, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
if "--help" in sys.argv:
    print({flags!r}); sys.exit(0)
if os.environ.get("FAKE_DIES"):
    print("error: failed to load model: bad magic"); sys.exit(3)
if sys.argv[sys.argv.index("--parallel") + 1] == os.environ.get("FAKE_DIES_AT"):
    print("error: cannot allocate"); sys.exit(4)
T0, LOAD = time.monotonic(), float(os.environ.get("FAKE_LOADS_FOR", "0"))
worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
with open(os.environ["FAKE_PIDS"], "a") as f:
    f.write(f"{{os.getpid()}} {{worker.pid}}\\n")
print("loading model", flush=True)
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        doc = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if time.monotonic() - T0 < LOAD:
            self.send_response(503); self.end_headers(); return
        said = doc["messages"][-1]["content"]
        self.send_response(200); self.end_headers()
        if not doc.get("stream"):
            self.wfile.write(b'{{"choices": [{{"message": {{"content": "1"}}}}]}}'); return
        words = ["one"] if said == "brief" else {says!r}
        for w in words:
            time.sleep(0.2 if said == "slowly" else 0.01)
            self.wfile.write(b"data: " + json.dumps(
                {{"choices": [{{"delta": {{"content": w}}}}]}}).encode() + b"\\n\\n")
            self.wfile.flush()
        self.wfile.write(b"data: " + json.dumps({{"choices": [], "usage": {{
            "prompt_tokens": 20, "completion_tokens": len(words)}}}}).encode()
            + b"\\n\\ndata: [DONE]\\n\\n")
    def log_message(self, *a): pass
port = int(sys.argv[sys.argv.index("--port") + 1])
class S(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer.server_bind looks its own address up in DNS, which takes
        # tens of seconds on some CI machines; a real engine does not do that.
        import socketserver
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "fake", self.server_address[1]
S(("127.0.0.1", port), H).serve_forever()
"""


@pytest.fixture
def env(tmp_path, monkeypatch) -> dict[str, str]:
    """An environment with the fake engine on PATH and its weights in the cache."""
    source = inspect.getsource(engines.LlamaCppAdapter)
    flags = " ".join({*re.findall(r"--[a-z][a-z-]+", source), "--host", "--port", "--help"})
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "llama-server"
    fake.write_text(FAKE.format(python=sys.executable, flags=flags, says=SAYS))
    fake.chmod(0o755)
    snap = tmp_path / "hub" / f"models--{REPO.replace('/', '--')}" / "snapshots" / "r1"
    snap.mkdir(parents=True)
    for quant in ("Q4_K_M", "Q8_0"):
        (snap / f"m-{quant}.gguf").write_bytes(b"GGUF")
    out = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HF_HUB_CACHE": str(tmp_path / "hub"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "ONPAR_HOME": str(tmp_path / "home"),
        "FAKE_PIDS": str(tmp_path / "pids"),
    }
    for k, v in out.items():
        monkeypatch.setenv(k, v)
    # The weights are on disk, so nothing here has a reason to ask the Hub.
    monkeypatch.setattr(launch, "hf_exists", lambda repo: pytest.fail(f"asked the Hub for {repo}"))
    return out


@pytest.fixture
def session(env):
    s = app.Session(M4)
    yield s
    s.close()
    assert _left(env) == [], "a process this session started is still alive"


def _left(env: dict[str, str]) -> list[int]:
    path = Path(env["FAKE_PIDS"])
    pids = [int(p) for p in path.read_text().split()] if path.exists() else []
    deadline = time.monotonic() + 5
    while (alive := [p for p in pids if launch._running(p)]) and time.monotonic() < deadline:
        time.sleep(0.05)
    return alive


def _until(s: app.Session, *states: str, seconds: float = 30) -> dict:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        now = s.status()
        if now["state"] in states and not now["measuring"]:
            return now
        time.sleep(0.05)
    raise AssertionError(f"never reached {states}: {s.status()}")


def _settled(s: app.Session, seconds: float = 40) -> dict:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        now = s.status()
        if now["trial"] is None or now["trial"]["state"] != "running":
            return now
        time.sleep(0.05)
    raise AssertionError(f"the trial never ended: {s.status()}")


# --- start and stop ----------------------------------------------------------------


@needs_engine_start
def test_start_ready_stop(session, env, monkeypatch):
    monkeypatch.setenv("FAKE_LOADS_FOR", "0.5")
    now = session.deploy(WANTS)
    assert now["state"] == "starting" and now["phase"] == "loading"
    now = _until(session, "ready")
    assert now["endpoint"].startswith("http://127.0.0.1:")
    assert "loading model" in now["log"] and now["log"][0].startswith("$ llama-server")
    # The command on screen is the one a person could type for the same thing.
    assert now["command"].startswith(
        "onpar run qwen3.5-4b --context 2048 --concurrency 1 --quant q4 --engine llama.cpp --port "
    )
    assert len(Path(env["FAKE_PIDS"]).read_text().split()) == 2
    assert session.stop()["state"] == "stopped"
    assert _left(env) == [], "the engine's own child must go too"
    assert session.stop()["state"] == "stopped", "stopping twice is not an error"


@needs_engine_start
def test_only_one_model_at_a_time(session):
    session.deploy(WANTS)
    with pytest.raises(app.Conflict, match="stop it first"):
        session.deploy(WANTS)
    _until(session, "ready")
    with pytest.raises(app.Conflict, match="stop it first"):
        session.deploy(WANTS)


@needs_engine_start
def test_an_engine_that_dies_is_failed_with_its_own_last_words(session, monkeypatch):
    monkeypatch.setenv("FAKE_DIES", "1")
    session.deploy(WANTS)
    now = _until(session, "failed")
    assert "exited with code 3" in now["error"]
    assert "error: failed to load model: bad magic" in now["log"]
    monkeypatch.delenv("FAKE_DIES")
    session.deploy(WANTS)
    assert _until(session, "ready")["error"] == "", "a failure must not block the next start"


@needs_engine_start
def test_an_engine_that_dies_later_is_noticed(session, env):
    session.deploy(WANTS)
    _until(session, "ready")
    os.kill(session.run.endpoint.pid, signal.SIGKILL)
    session.run.endpoint.process.wait(5)
    now = session.status()
    assert now["state"] == "failed" and "exited on its own" in now["error"]
    with pytest.raises(app.Conflict, match="no model is running"):
        session.measure()
    for pid in Path(env["FAKE_PIDS"]).read_text().split():
        if launch._running(int(pid)):
            os.kill(int(pid), signal.SIGKILL)  # the orphan this test made


@needs_engine_start
def test_stopping_while_it_loads(session, env, monkeypatch):
    monkeypatch.setenv("FAKE_LOADS_FOR", "60")
    session.deploy(WANTS)
    deadline = time.monotonic() + 10
    while not Path(env["FAKE_PIDS"]).exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert session.stop()["state"] == "stopped"
    time.sleep(1.2)  # past the readiness poll, which must not overwrite it
    assert session.status()["state"] == "stopped" and _left(env) == []


def test_nothing_starts_after_close(session):
    session.close()
    with pytest.raises(app.Conflict):
        session.deploy(WANTS)


def test_what_the_cli_refuses_the_app_refuses_in_the_same_words(env, monkeypatch):
    monkeypatch.setattr(launch, "CAN_START", True)  # refused before anything starts
    small = app.Session(Hardware("apple", "Air", 16 * GB, 12 * GB, 100.0, 8))
    refused = launch.plan("llama-3.3-70b", hw=small.hw)
    with pytest.raises(app.Conflict) as e:
        small.deploy({"model": "llama-3.3-70b"})
    assert str(e.value) == refused.reason and e.value.extra["next_step"] == refused.next_step
    assert small.state == "stopped" and small.run is None


# --- the test bench ----------------------------------------------------------------


def _ask(s: app.Session, text: str) -> list[dict]:
    out: list[dict] = []
    s.chat({"messages": [{"role": "user", "content": text}]}, out.append)
    return out


@needs_engine_start
def test_a_reply_streams_as_it_was_written_and_is_timed(session):
    with pytest.raises(app.Conflict, match="no model is running"):
        _ask(session, "hi")
    session.deploy(WANTS)
    _until(session, "ready")
    *pieces, last = _ask(session, "hi")
    assert [p["text"] for p in pieces] == SAYS, "arrived whole, or changed on the way"
    assert last["done"] and last["ttft_ms"] >= 10 and last["tokens"] == 5
    assert last["tokens_per_sec"] > 0
    # One token has no gap to time, so there is no number to show.
    assert _ask(session, "brief")[-1] == {"done": True, "note": "too short to time"}


@pytest.mark.parametrize(
    "messages",
    [None, [], ["hi"], [{"role": "system", "content": "x"}], [{"role": "user", "content": 1}]],
)
def test_a_malformed_conversation_is_refused(session, messages):
    with pytest.raises(ValueError, match="message"):
        session.chat({"messages": messages}, lambda e: None)


@needs_engine_start
def test_the_bench_and_a_measurement_do_not_overlap(session):
    session.deploy(WANTS)
    _until(session, "ready")
    t = threading.Thread(target=_ask, args=(session, "slowly"))
    t.start()
    time.sleep(0.3)
    with pytest.raises(app.Conflict, match="waiting for a reply"):
        session.measure()
    t.join()
    session.measuring = True
    with pytest.raises(app.Conflict, match="would spoil it"):
        _ask(session, "hi")
    session.measuring = False


# --- measure, suggest, try, undo ---------------------------------------------------


def _measured(s: app.Session, **wants) -> dict:
    s.deploy(WANTS | wants)
    _until(s, "ready")
    s.measure()
    return _until(s, "ready")


@needs_engine_start
def test_a_measurement_sits_beside_the_estimate_it_tests(session):
    m = _measured(session)["measurement"]
    assert len(m["samples"]) == 5 and m["median_tokens_per_sec"] > 0
    assert m["roofline_tokens_per_sec"] > 0 and "--quant q4" in m["roofline_basis"]
    assert m["text"].strip(), "the CLI's own report travels with it"
    # Whether it counts depends on how busy this host is; that it says so does not.
    assert m["measured"] is not bool(m["refused"])


@needs_engine_start
def test_try_then_keep_and_try_then_undo(session):
    _measured(session)
    rows = {r["id"]: r for r in session.suggestions()["suggestions"]}
    assert rows["spend-the-headroom"]["change"] == {"quant": "q8"}
    assert rows["state-a-latency-budget"]["change"] is None, "no restart can try that"

    session.try_change({"change": {"quant": "q8"}})
    now = _settled(session)
    t = now["trial"]
    assert t["state"] == "done", t
    assert t["before"]["choice"]["quant"] == "q4" and t["after"]["choice"]["quant"] == "q8"
    assert now["quant"] == "q8" and now["state"] == "ready"

    session.revert()
    now = _settled(session)
    assert now["trial"] is None and now["quant"] == "q4" and now["state"] == "ready"
    assert now["measurement"]["choice"]["quant"] == "q4"

    session.try_change({"change": {"quant": "q8"}})
    _settled(session)
    now = session.keep()
    assert now["trial"] is None and now["quant"] == "q8" and now["state"] == "ready"


@needs_engine_start
def test_only_a_suggested_change_can_be_tried_and_only_after_measuring(session):
    session.deploy(WANTS)
    _until(session, "ready")
    with pytest.raises(app.Conflict, match="measure first"):
        session.try_change({"change": {"quant": "q8"}})
    session.measure()
    _until(session, "ready")
    for change in ({"quant": "fp16"}, {"engine": "ollama"}, {}, None):
        with pytest.raises(ValueError, match="not a change onpar suggested"):
            session.try_change({"change": change})


@needs_engine_start
def test_a_change_that_will_not_start_puts_the_old_one_back(session, monkeypatch):
    wide = 128 * 1024
    _measured(session, context=wide)
    row = {r["id"]: r for r in session.suggestions()["suggestions"]}["right-size-context"]
    assert row["change"] == {"context": wide // 2}
    # Half the context makes room for more slots; that count marks the new start.
    argv = session._plan(app.Choice.of(WANTS | row["change"]))[0].argv
    monkeypatch.setenv("FAKE_DIES_AT", argv[argv.index("--parallel") + 1])
    session.try_change({"change": row["change"]})
    now = _settled(session)
    assert now["trial"]["state"] == "failed" and "exited with code 4" in now["trial"]["error"]
    assert now["state"] == "ready" and now["choice"]["context"] == wide


def test_mlx_is_not_offered_a_context_change_it_has_no_flag_for(env):
    from onpar import catalog

    s = app.Session(M4)
    choice = app.Choice("llama-3.1-8b", "q4", 131_072, 4, "mlx")
    p = launch.plan(
        "llama-3.1-8b",
        quant="q4",
        context=131_072,
        engine="mlx",
        hw=M4,
        exists=lambda r: True,
    )
    assert isinstance(p, launch.LaunchPlan) and p.model == catalog.get("llama-3.1-8b")
    assert s._change_for("right-size-context", choice, p) is None


# --- home and the agent bar ---------------------------------------------------------


@needs_engine_start
def test_home_recommends_the_next_real_step(session):
    step = session.home()["next"]
    assert step["screen"] == "explore" and "None is downloaded" in step["why"], step
    session.deploy(WANTS)
    _until(session, "ready")
    assert session.home()["next"]["action"] == "measure"
    session.measure()
    _until(session, "ready")
    assert session.home()["next"]["screen"] == "use"


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("run the best coding model that fits", "run"),
        ("run qwen3.5-4b", "run"),
        ("what can I run?", "explore"),
        ("why is it slow", "slow"),
        ("what would it cost me", "cost"),
        ("is it as good as my current model", "prove"),
        ("please stop", "stop"),
        ("a support chatbot for 20 agents", None),
    ],
)
def test_a_goal_becomes_steps_and_starts_nothing(env, text, intent):
    s = app.Session(M4)
    out = app.goal(s, text)
    assert out["intent"] == intent
    assert s.run is None and s.state == "stopped" and not s.ledger.entries
    assert bool(out["steps"]) is (intent is not None)
    for step in out["steps"]:
        assert (
            step["label"]
            and step["screen"]
            and step["action"]
            in (
                None,
                "plan",
                "deploy",
                "measure",
                "stop",
            )
        )


def test_a_named_model_too_big_for_the_machine_is_refused_with_its_ways_out(env):
    s = app.Session(Hardware("apple", "Air", 16 * GB, 12 * GB, 100.0, 8))
    out = app.goal(s, "run llama-3.3-70b")
    assert "short by" in out["say"] and "onpar host llama-3.3-70b" in out["say"]
    assert all(step["action"] is None for step in out["steps"])


# --- cost and proof ------------------------------------------------------------------


def test_cost_shows_arithmetic_that_adds_up():
    out = app.cost(
        {
            "model": "llama-3.1-8b",
            "context": "8192",
            "concurrency": "4",
            "mtok": "100",
            "closed": "3",
            "paid": "3600",
            "months": "36",
            "watts": "0",
            "kwh": "0",
        },
        M4,
    )
    assert out["closed"]["month_usd"] == 300
    assert out["owned"]["month_usd"] == 100 and out["owned"]["usd_per_mtok"] == 1
    assert out["rented"] == sorted(out["rented"], key=lambda r: r["month_usd"])
    for r in out["rented"]:
        hourly, machines = re.search(
            r"\$([\d.]+)/hour x 730 hours x (\d+)", r["arithmetic"]
        ).groups()
        assert r["month_usd"] == pytest.approx(float(hourly) * 730 * int(machines))
    assert "Estimates" in out["basis"]
    with pytest.raises(ValueError, match="million tokens"):
        app.cost({"model": "llama-3.1-8b", "mtok": "0", "closed": "3"}, M4)


def test_receipts_are_shown_exactly_as_the_cli_prints_them(env):
    from onpar.prove import EvalItem, suite

    assert app.proof()["receipts"] == [] and app.proof()["migration"] is None
    same = '{"ok": true}'
    items = [EvalItem(f"i{i}", "c", f"p{i}", same, same) for i in range(40)]
    r = suite(
        items, shares={"c": 1.0}, candidate="open", incumbent="closed", issued="2026-12-25"
    ).receipt
    home = Path(env["ONPAR_HOME"])
    home.mkdir()
    (home / "receipt.json").write_text(r.to_json())
    (home / "other.json").write_text('{"not": "a receipt"}')
    (home / "broken.json").write_text("{")
    (got,) = app.receipts()
    assert got["text"] == r.render() and got["candidate"] == "open"


# --- the shell's contract -----------------------------------------------------------


def _shell(env: dict[str, str], *args: str) -> tuple[subprocess.Popen[str], dict]:
    proc = subprocess.Popen(
        [sys.executable, "-m", "onpar.cli", "ui", "--app", *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, **env, "PYTHONPATH": str(SRC)},
    )
    return proc, json.loads(proc.stdout.readline())


def _http(url: str, method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
    port, token = re.fullmatch(r"http://127\.0\.0\.1:(\d+)/#token=([\w-]+)", url).groups()
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=30)
    try:
        conn.request(
            method,
            path,
            json.dumps(body) if body is not None else None,
            {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        r = conn.getresponse()
        return r.status, r.read()
    finally:
        conn.close()


@needs_engine_start
@pytest.mark.parametrize("ending", ["eof", "sigterm", "eof while loading"])
def test_the_shell_contract(env, ending):
    """One JSON line, then serve, then on the shell's exit leave no process behind."""
    if ending == "eof while loading":
        env = env | {"FAKE_LOADS_FOR": "60"}
    proc, hello = _shell(env)
    try:
        assert hello.keys() == {"url", "port"} and f":{hello['port']}/#token=" in hello["url"]
        assert hello["port"] not in (7171, 8000, 8787)
        status, body = _http(hello["url"], "POST", "/api/deploy", WANTS)
        assert status == 200, body
        deadline = time.monotonic() + 30
        want = "starting" if "loading" in ending else "ready"
        while time.monotonic() < deadline:
            now = json.loads(_http(hello["url"], "GET", "/api/status")[1])
            if now["state"] == want and Path(env["FAKE_PIDS"]).exists():
                break
            time.sleep(0.1)
        assert now["state"] == want, now
        if want == "ready":
            ask = {"messages": [{"role": "user", "content": "hi"}]}
            status, body = _http(hello["url"], "POST", "/api/chat", ask)
            events = [json.loads(line) for line in body.splitlines()]
            assert status == 200 and "".join(e.get("text", "") for e in events) == "".join(SAYS)
        assert len(Path(env["FAKE_PIDS"]).read_text().split()) == 2

        if ending == "sigterm":
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=20)
        rest, _ = proc.communicate(timeout=20)  # closes stdin
        assert proc.returncode == 0
        assert rest == "", "stdout is one line, and the engine's output is not on it"
        assert _left(env) == []
    finally:
        if proc.poll() is None:
            proc.kill()


def test_a_named_port_is_used(env):
    port = app._free_port()
    proc, hello = _shell(env, "--port", str(port))
    proc.communicate(timeout=20)
    assert hello["port"] == port and proc.returncode == 0
