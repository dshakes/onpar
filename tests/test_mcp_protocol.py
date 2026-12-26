"""The MCP server as a client meets it: both eras of the protocol, every tool's declared
result shape, and the two tools that change this machine."""

from __future__ import annotations

import json
import signal
import sys
import time
from pathlib import Path

import pytest

from conftest import needs_engine_start
from onpar import launch, mcp, mcp_tools

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mcp_drive import CALLS, META, MODERN, Client, call_all, fill

from test_app_engine import _left, env  # noqa: F401  (a fixture)

MODEL, SIZE = "qwen3.5-4b", {"context": "2k", "concurrency": 1, "quant": "q4"}


@pytest.fixture
def root(tmp_path):
    (tmp_path / "root").mkdir()
    fill(tmp_path / "root")
    return tmp_path / "root"


def conforms(value, schema, at="result"):
    """The part of JSON Schema the server's output schemas use."""
    kinds = [k["type"] for k in schema["anyOf"]] if "anyOf" in schema else schema.get("type", [])
    names = {
        "object": dict,
        "array": list,
        "string": str,
        "boolean": bool,
        "integer": int,
        "number": (int, float),
        "null": type(None),
    }
    for kind in [kinds] if isinstance(kinds, str) else kinds:
        if isinstance(value, names[kind]) and (kind == "boolean" or not isinstance(value, bool)):
            break
    else:
        raise AssertionError(f"{at} is {type(value).__name__}, declared {kinds}")
    for name in schema.get("required", ()):
        assert name in value, f"{at} lacks {name}"
    for name, sub in schema.get("properties", {}).items():
        if name in value:
            conforms(value[name], sub, f"{at}.{name}")


def test_every_tool_answers_in_the_shape_it_declares(root):
    c = Client(root)
    tools = {t["name"]: t for t in c.ask("tools/list")["result"]["tools"]}
    # distill needs a capture log; measure needs an engine. Both are called elsewhere.
    assert set(tools) - set(CALLS) == {"onpar_distill", "onpar_measure"}
    for name, got in call_all(c, root).items():
        assert not got.get("isError"), (name, got)
        body = got["structuredContent"]
        conforms(body, tools[name]["outputSchema"], name)
        undeclared = set(body) - set(tools[name]["outputSchema"]["properties"])
        assert not undeclared or not tools[name]["outputSchema"]["properties"], (name, undeclared)
        assert json.loads(got["content"][0]["text"]) == body
        assert ("data_notice" in body) == (name in mcp_tools.QUOTES)
    assert c.close() == 0


def test_a_modern_client_needs_no_handshake(root):
    c = Client(root)
    found = c.ask("server/discover")["result"]
    assert found["supportedVersions"] == [MODERN]
    for method in ("tools/list", "prompts/list", "resources/list", "resources/templates/list"):
        got = c.ask(method)["result"]
        assert got["resultType"] == "complete" and got["cacheScope"] in ("public", "private")
        assert isinstance(got["ttlMs"], int)
        assert got["_meta"][META + "serverInfo"]["name"] == "onpar"
    # The handshake and its ping are gone from this revision.
    assert c.ask("ping")["error"]["code"] == -32601
    assert c.ask("initialize")["error"]["code"] == -32601
    assert c.ask("resources/read", uri="onpar:///nope.json")["error"]["code"] == -32602
    c.close()


def ask(method, meta=None, **params):
    if meta is not None:
        params["_meta"] = meta
    return mcp.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def test_a_version_it_does_not_speak_is_named_with_the_ones_it_does():
    meta = {META + "protocolVersion": "2031-01-01", META + "clientCapabilities": {}}
    error = ask("tools/list", meta)["error"]
    assert error["code"] == -32022
    assert error["data"] == {"supported": [MODERN], "requested": "2031-01-01"}
    lacking = ask("tools/list", {META + "protocolVersion": MODERN})["error"]
    assert lacking["code"] == -32602 and "clientCapabilities" in lacking["message"]
    assert ask("server/discover")["error"]["code"] == -32602


@pytest.mark.parametrize(
    ("asked", "answered"),
    [(v, v) for v in mcp.LEGACY] + [("1999-01-01", mcp.LEGACY[0]), (None, mcp.LEGACY[0])],
)
def test_an_earlier_client_gets_the_version_it_asked_for(asked, answered):
    got = ask("initialize", protocolVersion=asked)["result"]
    assert got["protocolVersion"] == answered
    assert ask("ping")["result"] == {}
    assert "resultType" not in ask("tools/list")["result"], "a field its revision does not have"


def test_the_hints_are_true():
    for name, (_, spec) in {**mcp.TOOLS, **mcp_tools.ACTIONS}.items():
        hints = spec["annotations"]
        assert hints["readOnlyHint"] == (name not in mcp_tools.ACTIONS), name
        assert set(hints) == {
            "title",
            "readOnlyHint",
            "destructiveHint",
            "idempotentHint",
            "openWorldHint",
        }
    for _, spec in mcp_tools.ACTIONS.values():
        assert spec["description"].startswith("CHANGES THIS MACHINE")
        assert {"model"} < set(spec["inputSchema"]["required"])


def test_reading_tools_open_no_connection(root, monkeypatch):
    """The descriptions say so, and `openWorldHint` repeats it."""
    import socket

    def refuse(*a, **k):
        raise AssertionError("a tool that says it stays on this machine opened a connection")

    monkeypatch.setenv("ONPAR_EVAL_ROOT", str(root))
    monkeypatch.setenv("ONPAR_HOME", str(root / "home"))
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)

    class Direct:
        def call(self, name, **args):
            return ask("tools/call", name=name, arguments=args)["result"]

    for name, got in call_all(Direct(), root).items():
        assert not got.get("isError"), (name, got["content"])
    mcp_tools.close()


def test_the_acting_tools_do_not_exist_without_the_flag(root):
    c = Client(root)
    names = {t["name"] for t in c.ask("tools/list")["result"]["tools"]}
    assert not names & set(mcp_tools.ACTIONS)
    for name in mcp_tools.ACTIONS:
        assert "--allow-local-actions" in c.call(name, model=MODEL)["error"]["message"]
    c.close()


@needs_engine_start
def test_start_measure_stop(root, env):  # noqa: F811
    c = Client(root, "--allow-local-actions", env=env)
    here = c.call("onpar_weights", model=MODEL, engine="llama.cpp", **SIZE)["structuredContent"]
    assert here["on_disk"] and here["contacted"] == []

    want = SIZE | {"model": MODEL, "engine": "llama.cpp"}
    for guess in ("", "yes", MODEL, f"{MODEL} q4", f"{MODEL} q4 download 0 GB"):
        no = c.call("onpar_start_model", confirm=guess, **want)
        assert no["isError"] and "nothing was started" in no["content"][0]["text"]
    assert _left(env) == []

    confirm = f"{MODEL} q4 download 0.0 GB"
    got = c.call("onpar_start_model", confirm=confirm, **want)["structuredContent"]
    conforms(got, mcp_tools.output_schema("onpar_start_model"))
    deadline = time.monotonic() + 30
    while (now := c.call("onpar_local_status")["structuredContent"])["state"] != "ready":
        assert now["state"] == "starting" and time.monotonic() < deadline, now
        time.sleep(0.1)
    again = c.call("onpar_start_model", confirm=confirm, **want)
    assert again["isError"] and "stop it first" in again["content"][0]["text"]
    timed = c.call("onpar_measure", samples=2)
    assert not timed.get("isError"), timed
    conforms(timed["structuredContent"], mcp_tools.output_schema("onpar_measure"))

    for model, handle in ((MODEL, "1"), ("glm-5.2", got["handle"])):
        no = c.call("onpar_stop_model", model=model, handle=handle)
        assert no["isError"] and "nothing was stopped" in no["content"][0]["text"]
    done = c.call("onpar_stop_model", model=MODEL, handle=got["handle"])["structuredContent"]
    conforms(done, mcp_tools.output_schema("onpar_stop_model"))
    assert done["state"] == "stopped" and _left(env) == []
    c.close()


@needs_engine_start
@pytest.mark.parametrize("how", ["hang up", "SIGTERM"])
def test_the_engine_does_not_outlive_the_server(root, env, how):  # noqa: F811
    c = Client(root, "--allow-local-actions", env=env)
    want = SIZE | {"model": MODEL, "engine": "llama.cpp"}
    got = c.call("onpar_start_model", confirm=f"{MODEL} q4 download 0.0 GB", **want)
    # No wait: the engine may be forking its worker while it is being stopped.
    group = int(got["structuredContent"]["handle"])
    if how == "SIGTERM":
        c.process.send_signal(signal.SIGTERM)
        c.process.wait(30)
    c.close()
    assert launch._members(group) == ()
    assert _left(env) == []


def test_the_newest_receipt_has_its_own_address(root, monkeypatch):
    monkeypatch.setenv("ONPAR_EVAL_ROOT", str(root))
    listed = [r["uri"] for r in ask("resources/list")["result"]["resources"]]
    assert mcp.CATALOG_URI in listed and mcp.LATEST_URI not in listed
    assert "no receipt" in ask("resources/read", uri=mcp.LATEST_URI)["error"]["message"]
    for day in ("2026-02-01", "2026-03-01", "2026-01-01"):
        args = CALLS["onpar_prove"] | {"issued": day}
        got = ask("tools/call", name="onpar_prove", arguments=args)["result"]["structuredContent"]
        doc = {"digest": got["receipt_digest"], "receipt": got["receipt"]}
        (root / f"{day}.json").write_text(json.dumps(doc))
    read = ask("resources/read", uri=mcp.LATEST_URI)["result"]["contents"][0]
    assert read["uri"].endswith("2026-03-01.json")
    assert "data" in read["_meta"]["onpar/notice"]


def test_a_receipt_is_compared_with_another(root, monkeypatch):
    monkeypatch.setenv("ONPAR_EVAL_ROOT", str(root))
    for name, bar in (("a", 0.9), ("b", 0.5)):
        got = mcp._prove("evalset.json", bar=bar, issued="2026-01-01")
        doc = {"digest": got["receipt_digest"], "receipt": got["receipt"]}
        (root / f"{name}.json").write_text(json.dumps(doc))
    assert mcp._receipt("a.json", "a.json")["verified"] is True
    differs = mcp._receipt("a.json", "b.json")
    assert differs["verified"] is False and differs["differences"]
    with pytest.raises(ValueError, match="outside the eval root"):
        mcp._receipt("a.json", "/etc/hosts")
    with pytest.raises(ValueError, match="outside the eval root"):
        mcp_tools._scan("..")


@pytest.mark.parametrize(
    "url", ["http://example.com/v1", "http://127.0.0.1@example.com/v1", "http://10.0.0.1/v1", "x"]
)
def test_measure_stays_on_this_machine(url):
    with pytest.raises(ValueError, match="not an address on this machine"):
        mcp_tools._measure(url, "m")


@pytest.mark.parametrize(
    "content",
    [
        b'{"key": "s3cr3t", ',
        b"s3cr3t",
        b'{"key": "s3cr3t"}',
        b"\xffs3cr3t",
        b'["s3cr3t"]',
        b'{"items": [{"step": "s3cr3t"}]}',
    ],
)
def test_a_file_that_is_not_ours_is_refused_without_quoting_it(root, monkeypatch, content):
    monkeypatch.setenv("ONPAR_EVAL_ROOT", str(root))
    (root / "other.json").write_bytes(content)
    for tool, arg in (
        ("onpar_prove", "eval_set"),
        ("onpar_receipt", "path"),
        ("onpar_guard", "path"),
    ):
        got = ask("tools/call", name=tool, arguments={arg: "other.json"})["result"]
        said = got["content"][0]["text"]
        assert got["isError"] and "not an onpar" in said, said
        assert "s3cr3t" not in said and "0xff" not in said and "column" not in said, said
