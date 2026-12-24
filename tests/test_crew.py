"""The crew, through the surfaces a person and a host platform use."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from onpar import cli, crew, ui
from onpar.hardware import Hardware

H100 = Hardware(
    kind="nvidia",
    name="H100 80GB",
    total_bytes=80 * 2**30,
    usable_bytes=76 * 2**30,
    bandwidth_gbps=3350.0,
    cores=32,
)


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("ONPAR_HOME", str(tmp_path))
    return tmp_path


def test_no_crew_tool_can_move_traffic():
    """ADR-0024: a run ends by naming commands for a person. Nothing in the
    module may import the gateway control surface or the migrate step."""
    source = Path(crew.__file__).read_text()
    for forbidden in ("migrate", "/control", "gateway_argv", "subprocess"):
        assert not re.search(rf"^\s*(from|import)\b.*{re.escape(forbidden)}", source, re.M), (
            forbidden
        )
    assert "subprocess" not in source


def test_every_value_in_a_run_names_the_tool_that_produced_it():
    run = crew.conduct("an agent with tool calls for 40 people", hw=H100, persist=False)
    facts = [e for e in run.events if e.type == "fact"]
    assert facts
    assert all(e.source and e.kind in crew.KINDS for e in facts)


def test_sized_is_never_reported_as_proven():
    run = crew.conduct("chat for my team", hw=H100, persist=False)
    assert "CUT OVER" in run.verdict and "UNPROVEN" in run.render()
    assert any("onpar prove" in c for c in run.to_dict()["events"][-1]["value"])


def test_the_run_command_carries_the_sizing_it_was_checked_at():
    """The crew once printed the raw plan, whose 32 padded slots a 4-user
    sizing never covered. It hands over `onpar run` with the sized numbers."""
    run = crew.conduct("an agent, 12 users at once", hw=H100, persist=False)
    serve = next(e for e in run.events if e.type == "verdict").value[0]
    assert "--concurrency 12" in serve and "--context" in serve
    assert run.get("command") is None


def test_each_tenant_gets_its_own_state(tmp_path):
    """What a host platform relies on: a state root per tenant, nothing shared."""
    a, b = tmp_path / "a", tmp_path / "b"
    one = crew.conduct("chat", hw=H100, home=a)
    crew.remember_measurement(
        H100.name, one.get("engine"), *one.get("candidate").split(" at "), 80.0, basis="t", home=a
    )
    assert crew.conduct("chat", hw=H100, home=a, persist=False).get("measured tok/s") == 80.0
    assert crew.conduct("chat", hw=H100, home=b, persist=False).get("measured tok/s") is None
    assert one.path.is_relative_to(a)


def test_cli_streams_one_versioned_event_per_line(capsys):
    code = cli.main(["crew", "--json", "chat", "for", "my", "team"])
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert code in (0, 1)
    assert lines and all(e["schema"] == crew.SCHEMA for e in lines)
    assert lines[-1]["type"] == "verdict"


def test_a_brain_endpoint_without_a_model_is_a_usage_error(capsys):
    assert cli.main(["crew", "--brain-endpoint", "http://127.0.0.1:1/v1", "chat"]) == 2


def test_the_workbench_route_runs_without_a_brain_and_writes_nothing(_home):
    out = ui.ROUTES["/api/crew"]({"goal": ["chat for my team"]})
    assert out["schema"] == crew.SCHEMA and out["log"] is None
    assert not (_home / "crew").exists()
    with pytest.raises(ValueError):
        ui.ROUTES["/api/crew"]({})


def test_workbench_handlers_receive_the_element_they_render_into():
    """`explain X` and `where X` threw "Cannot set properties of undefined" in
    the browser: the route table dropped the second argument."""
    page = (Path(ui.__file__).parent / "workbench.html").read_text()
    assert "fn: (m) =>" not in page
    assert "crewTurn(m[1], turn)" in page
