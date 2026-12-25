"""The app's agents, over a socket: a plan arrives one agent at a time, and nothing starts."""

from __future__ import annotations

import json

import pytest

from onpar import app, start, ui
from test_app_security import HOSTILE, client  # noqa: F401  (a fixture)

AGENTS = "/api/agents"


def _lines(raw: bytes) -> list[dict]:
    return [json.loads(line) for line in raw.splitlines()]


def test_each_agent_works_then_finishes_and_the_plan_comes_last(client):  # noqa: F811
    status, headers, raw = client.post(AGENTS, {"goal": "a chat assistant"})
    assert status == 200 and headers["Content-Security-Policy"].startswith("default-src 'none'")
    *steps, last = _lines(raw)
    roles = [r for r, *_ in start.AGENTS]
    assert [(s["role"], s["state"]) for s in steps] == [
        (r, state) for r in roles for state in ("working", "done")
    ]
    r = last["result"]
    assert r["ok"] and r["speed"]["kind"] == "estimate"
    # The buttons are the plan it just showed, and pressing them is the page's job.
    assert [s["action"] for s in r["steps"]][:2] == ["plan", "deploy"]
    assert r["steps"][1]["body"]["model"] == r["body"]["model"]
    assert client.server.session.run is None and not client.server.session.ledger.entries


def test_a_goal_is_data_all_the_way_back(client):  # noqa: F811
    _, headers, raw = client.post(AGENTS, {"goal": f"a chat bot {HOSTILE}"})
    assert HOSTILE in _lines(raw)[-1]["result"]["goal"]
    assert headers["Content-Type"].startswith("application/x-ndjson")
    assert headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("path", [AGENTS, "/api/wording"])
def test_the_new_paths_keep_every_rule(client, path):  # noqa: F811
    doc = {"goal": "a chat assistant", "technical": True}
    assert client.post(path, doc, token=None)[0] == 401
    assert client.post(path, doc, token="wrong")[0] == 401
    assert client.post(path, doc, Host="evil.example")[0] in (403, 421)
    assert client.post(path, doc, Origin="https://evil.example")[0] == 403
    assert client.post(path, doc, Content_Type="text/plain")[0] == 415
    assert client("GET", path)[0] in (404, 405)
    assert client("GET", "/api/welcome", token=None)[0] == 401


@pytest.mark.parametrize("goal", [None, "", "   ", 7, ["a"], "x" * (app.MAX_GOAL_CHARS + 1)])
def test_a_bad_goal_is_a_sentence(client, goal):  # noqa: F811
    status, _, raw = client.post(AGENTS, {"goal": goal})
    last = _lines(raw)[-1]
    assert status == 400 or "error" in last
    assert "Traceback" not in raw.decode() and last.get("error")


@pytest.mark.parametrize("bad", [None, "yes", 1, []])
def test_the_wording_is_a_yes_or_a_no_and_is_kept(client, bad):  # noqa: F811
    assert json.loads(client("GET", "/api/welcome")[2])["technical"] is False
    assert client.post("/api/wording", {"technical": bad})[0] == 400
    assert client.post("/api/wording", {"technical": True})[0] == 200
    assert json.loads(client("GET", "/api/welcome")[2])["technical"] is True
    assert app.technical() is True  # read back from disk, not from the server


def test_both_streams_are_known_to_the_server():
    assert set(ui.STREAMS) == {ui.CHAT, AGENTS}
