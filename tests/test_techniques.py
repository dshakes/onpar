"""Use cases and the technique table, through the surface a person uses."""

from __future__ import annotations

import json

import pytest

from onpar import cli
from onpar.techniques import TECHNIQUES, UseCase, Verdict, _cells, recommend


def test_every_setting_a_technique_names_is_one_the_planner_has():
    """A technique that claims a planner knob must name a real one, or the
    line "planner sets X" is a promise nothing keeps."""
    from onpar.engines import Setting

    for t in TECHNIQUES:
        assert t.setting is None or t.setting in Setting, t.id
        assert len(_cells(t.cells)) == len(UseCase), t.id


def test_agent_and_rag_no_longer_get_the_same_answer():
    """The reason the axis exists: one enum value used to cover both."""
    agent = {r.technique.id: r.verdict for r in recommend(UseCase.AGENT)}
    rag = {r.technique.id: r.verdict for r in recommend(UseCase.RAG)}
    assert agent != rag
    assert agent["cascade"] is Verdict.AVOID and rag["cascade"] is Verdict.MEASURE


def test_advise_reports_what_a_use_case_assumed(capsys):
    assert cli.main(["advise", "--use-case", "agent", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["use_case"] == "agent"
    assert any("assumed" in a for a in out["assumed"])


def test_advise_prints_no_speedup_figure_it_did_not_measure(capsys):
    cli.main(["advise", "--use-case", "agent"])
    text = capsys.readouterr().out
    section = text[text.index("TECHNIQUES FOR agent") :]
    assert "not a forecast" in section
    # A multiplier in this section would be someone else's benchmark read as ours.
    assert "x faster" not in section and "×" not in section


def test_a_use_case_the_solver_cannot_size_is_a_no_not_a_usage_error(capsys):
    """Exit 1: the call is well-formed and the answer is no."""
    assert cli.main(["advise", "--use-case", "embeddings"]) == 1
    assert "embeddings" in capsys.readouterr().err


def test_an_unknown_use_case_is_a_usage_error():
    with pytest.raises(SystemExit) as e:
        cli.main(["advise", "--use-case", "poetry"])
    assert e.value.code == 2
