"""The loop, and the one thing it must never do.

A scheduled job that walks the chain is only safe to leave running because it
cannot promote itself. Most of these tests are about that: whatever the evidence
says, the stage on disk does not move, and the thing that moves it is a person
going through the gateway's control surface (invariant 8).

The rest are about resuming, since a loop that forgets where it was every run is
a loop that never gets past the first rung.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import replace
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from onpar import migrate
from onpar.prove import EvalItem, suite

ROOT = Path(__file__).resolve().parents[1]


def _rows(n_text: int = 60, n_tool: int = 0) -> list[dict]:
    rows = [
        {
            "request_id": f"r{i}",
            "model": "gpt-5",
            "messages": [{"role": "user", "content": f"summarise {i}"}],
            "response": "a summary",
            "prompt_tokens": 40,
            "latency_ms": 10,
            "tools": [],
            "tool_calls": [],
            "response_format": None,
        }
        for i in range(n_text)
    ]
    rows += [
        {
            "request_id": f"t{i}",
            "model": "gpt-5",
            "messages": [{"role": "user", "content": f"refund {i}"}],
            "response": "",
            "prompt_tokens": 40,
            "latency_ms": 10,
            "tools": [{"function": {"name": "refund"}}],
            "tool_calls": ["refund"],
            "response_format": "json_object",
        }
        for i in range(n_tool)
    ]
    return rows


def _judge(comparison):
    """A judge that always agrees. Its verdict does not matter here — what
    matters is that one *ran*, which is what puts scores in the JUDGE tier."""
    from onpar.prove.judge import Reply

    return Reply(winner="tie", reason="identical")


def _prover(*, matching: bool = True, judged: bool = False, bar: float = 0.9):
    """A candidate that answers exactly like the incumbent, or does not."""

    def prove(doc: dict):
        items = [
            EvalItem(
                item_id=str(i["item_id"]),
                cluster=str(i["cluster"]),
                prompt=str(i["prompt"]),
                baseline=str(i["baseline"]),
                candidate=str(i["baseline"]) if matching else "something else entirely",
            )
            for i in doc["items"]
        ]
        return suite(
            items,
            shares=doc["shares"],
            names=doc["names"],
            candidate="cand",
            incumbent="inc",
            issued="2026-08-11",
            judge=_judge if judged else None,
            judge_model="test-judge" if judged else "",
            bar=bar,
        )

    return prove


# --- the thing it must never do --------------------------------------------------


def test_a_perfect_run_does_not_advance_the_stage():
    """The whole reason this is safe to leave running on a schedule."""
    st = migrate.State(candidate="cand", started="2026-08-11")
    st, run, decision = migrate.step(st, rows=_rows(), prove=_prover(), today=date(2026, 8, 11))
    assert st.stage_phase == "shadow" and st.stage_percent == 0, "the loop moved traffic"
    assert run.stage == "shadow"


def test_when_the_gate_permits_an_advance_it_is_printed_as_a_proposal():
    """`ADVANCE` is a recommendation. The text has to say it was not applied,
    or a reader skimming a cron log will assume it was."""
    st = migrate.State(candidate="cand", started="2026-08-11")
    st, run, decision = migrate.step(
        st, rows=_rows(n_text=400), prove=_prover(), today=date(2026, 8, 11)
    )
    text = migrate.render(st, run, decision)
    if decision.action.value == "advance":
        assert "has not been applied" in text
        assert "invariant 8" in text
        assert st.stage_percent == 0, "printed a proposal and took it"
    else:
        # Not a failure — a small eval set legitimately holds. Assert the thing
        # that must be true either way rather than skipping the check.
        assert st.stage_percent == 0


def test_nothing_in_the_module_writes_a_nonzero_stage():
    """Asserted over the source, because the behavioural test above can only
    cover the paths it happens to reach.

    A future edit that sets `stage_percent` from a decision would be the one
    change here that matters, and it would look entirely reasonable in a diff.
    """
    src = (ROOT / "src" / "onpar" / "migrate.py").read_text()
    # The loop only: `demo()` builds a live stage to check that health reaches
    # the gate, which is setup and not the loop writing one.
    src, found, _ = src.partition("\ndef demo()")
    assert found, "demo() moved; this check no longer knows where the loop ends"
    # Assignments only. The lookaheads exclude the dataclass's own
    # `stage_percent: int = 0` annotation and the `== 0` comparisons in this
    # module's `demo()` — the first two versions of this regex reported each of
    # those as the violation, which is a check that cries wolf about itself.
    assignments = re.findall(r"stage_percent(?!\s*:)\s*=(?!=)\s*([^,\n)]+)", src)
    for value in assignments:
        v = value.strip()
        assert v == "0", f"migrate.py assigns stage_percent = {v}"
    assert "control" not in src.lower() or "control surface" in src, (
        "if this module ever imports the control surface, it can move traffic"
    )
    for forbidden in ("import requests", "urllib.request", "httpx"):
        assert forbidden not in src, f"the loop opened a network client: {forbidden}"


def test_a_judged_suite_is_refused_rather_than_mismodelled():
    """`Reading.judge_only` decides whether a cluster may advance a migration,
    and a `SuiteResult` does not carry per-item tiers to derive it from.

    Defaulting it to False would let exactly the cluster the flag exists to stop
    be the one that advances, so the loop refuses instead.
    """
    st = migrate.State(candidate="cand", started="2026-08-11")
    with pytest.raises(ValueError, match="judged suite"):
        migrate.step(st, rows=_rows(), prove=_prover(judged=True), today=date(2026, 8, 11))


def test_the_decision_is_made_against_the_bar_the_receipt_records():
    """`--bar` reached `suite()` and not `decide()`.

    An operator asking for 0.99 got a receipt recording 0.99 and a decision
    computed at the 0.90 default — which proposed ADVANCE, with the reason
    "proven at or above the 90% bar". A stricter setting produced a looser
    answer, and the sentence explaining it named a number nobody chose.
    """
    lenient_st = migrate.State(candidate="cand", started="2026-08-11")
    lenient_st, _, lenient = migrate.step(
        lenient_st, rows=_rows(), prove=_prover(bar=0.90), today=date(2026, 8, 11)
    )
    strict_st = migrate.State(candidate="cand", started="2026-08-11")
    strict_st, _, strict = migrate.step(
        strict_st, rows=_rows(), prove=_prover(bar=0.99), today=date(2026, 8, 11)
    )

    assert lenient.action.value == "advance", "the fixture no longer clears the low bar"
    assert strict.action.value != "advance", (
        "a 0.99 bar advanced on evidence that only clears 0.90 — the decision "
        "is not reading the receipt's bar"
    )
    assert "90% bar" in lenient.reason
    assert "90% bar" not in strict.reason, f"the reason cites a bar nobody set: {strict.reason}"


# --- resuming --------------------------------------------------------------------


def test_state_round_trips_including_its_tuples(tmp_path):
    """JSON has no tuples. A load that returns lists where the dataclass says
    tuple is a bug waiting for the first comparison."""
    st = migrate.State(candidate="cand", started="2026-08-11")
    st, _, _ = migrate.step(st, rows=_rows(), prove=_prover(), today=date(2026, 8, 11))
    p = tmp_path / "m.json"
    migrate.save_state(st, p)

    back = migrate.load_state(p, "cand")
    assert back.candidate == st.candidate
    assert len(back.runs) == len(st.runs)
    assert isinstance(back.runs[0].uncovered, tuple)
    assert back.stage().render() == st.stage().render()


def test_a_state_file_belongs_to_one_candidate(tmp_path):
    """Sharing one would interleave two histories and compare a rung reached by
    one candidate against evidence gathered by the other."""
    p = tmp_path / "m.json"
    migrate.save_state(migrate.State(candidate="cand", started="2026-08-11"), p)
    with pytest.raises(ValueError, match="not 'other'"):
        migrate.load_state(p, "other")
    assert migrate.load_state(p, "cand").candidate == "cand"
    # No candidate named: reading the state to *report* it is always allowed.
    assert migrate.load_state(p).candidate == "cand"


def test_a_missing_state_is_a_new_migration_not_an_error(tmp_path):
    st = migrate.load_state(tmp_path / "absent.json", "cand")
    assert st.candidate == "cand" and st.runs == []


def test_history_is_trimmed_so_the_file_does_not_become_a_log(tmp_path):
    st = migrate.State(candidate="cand", started="2026-08-11")
    st.runs = [
        migrate.Run(
            when="2026-08-11",
            captures=1,
            clusters=1,
            items=1,
            action="hold",
            reason="x",
            stage="shadow",
        )
        for _ in range(migrate.HISTORY + 10)
    ]
    p = tmp_path / "m.json"
    migrate.save_state(st, p)
    assert len(json.loads(p.read_text())["runs"]) == migrate.HISTORY


def test_an_unknown_field_in_the_state_is_refused(tmp_path):
    """A state file is a file; something else may have written it."""
    p = tmp_path / "m.json"
    p.write_text(json.dumps({"candidate": "cand", "stage_percent": 100, "sneaky": True}))
    with pytest.raises(ValueError, match="unknown fields"):
        migrate.load_state(p)


# --- what it reports -------------------------------------------------------------


def test_captures_that_produce_no_items_are_an_error_not_an_empty_verdict():
    """A decision over nothing would render as a clean hold, which reads as
    "checked, and fine" rather than "there was nothing to check"."""
    st = migrate.State(candidate="cand", started="2026-08-11")
    with pytest.raises(ValueError, match="no eval items"):
        migrate.step(st, rows=[], prove=_prover(), today=date(2026, 8, 11))


def test_a_narrowing_proof_is_pointed_out(tmp_path):
    """Fewer items than last time and a steadier-looking verdict are the same
    picture. The loop says so rather than letting a shrinking eval set read as
    an improving one."""
    st = migrate.State(candidate="cand", started="2026-08-11")
    st, _, _ = migrate.step(st, rows=_rows(n_text=60), prove=_prover(), today=date(2026, 8, 11))
    st, run, decision = migrate.step(
        st, rows=_rows(n_text=10), prove=_prover(), today=date(2026, 8, 12)
    )
    text = migrate.render(st, run, decision)
    assert "fewer items than last run" in text


def test_uncovered_clusters_are_named_in_the_run_record():
    """Carried into the history because "the proof got greener" and "the proof
    got narrower" look identical in a single number."""
    st = migrate.State(candidate="cand", started="2026-08-11")
    st, run, decision = migrate.step(
        st,
        rows=_rows(n_text=40, n_tool=6),
        prove=_prover(),
        budget=2,
        min_per_cluster=1,
        today=date(2026, 8, 11),
    )
    if run.uncovered:
        assert "says nothing about that traffic" in migrate.render(st, run, decision)


def test_an_interval_longer_than_a_day_is_not_silently_made_daily():
    """cron's hour field only steps within a day, so `*/48` is not a thing.

    Everything from 24 upward collapsed to `0 3 * * *`: asking for weekly got
    you daily, seven times more often than requested, and the printed fragment
    looked exactly like an answer.
    """
    assert migrate.install_schedule(interval_hours=48)[0].startswith("0 3 */2 * *")
    assert migrate.install_schedule(interval_hours=168)[0].startswith("0 3 */7 * *")
    assert migrate.install_schedule(interval_hours=24)[0].startswith("0 3 * * *")
    assert migrate.install_schedule(interval_hours=6)[0].startswith("0 */6 * * *")


@pytest.mark.parametrize(
    "hours, why",
    [
        (5, "does not divide a day"),
        (7, "does not divide a day"),
        (30, "neither a factor of 24"),
        (720, "more than 28 days"),
        (0, "must be >= 1"),
    ],
)
def test_an_interval_cron_cannot_express_is_refused_rather_than_rounded(hours, why):
    """Rounding silently is how "every 5 hours" becomes an uneven gap across
    midnight that nobody notices for a month."""
    with pytest.raises(ValueError, match=why):
        migrate.install_schedule(interval_hours=hours)


def test_the_schedule_is_printed_and_not_installed():
    """Same rule as `watch`: a recurring job that reads your captured traffic is
    your decision."""
    fragment, where = migrate.install_schedule(interval_hours=6)
    assert "onpar migrate --step" in fragment
    assert "*/6" in fragment
    assert "crontab" in where


def test_the_cli_exposes_the_loop_and_no_way_to_apply_its_proposal():
    src = (ROOT / "src" / "onpar" / "cli.py").read_text()
    block = re.search(r'mg = sub\.add_parser\("migrate".*?mg\.set_defaults', src, re.S)
    assert block, "the migrate parser moved"
    for verb in ("--apply", "--advance", "--promote", "--percent", "--cutover"):
        assert verb not in block.group(0), f"migrate must not expose {verb}"


def test_migrate_will_not_grade_answers_nobody_gave():
    """The guard `cmd_prove` already had, which `migrate` reached around.

    Its inline prover called the same grader stack without it, so a run with no
    `--candidate-endpoint` scored every item against a blank string and recorded
    the result in the state history as a real run. A verdict over answers nobody
    gave is worse than no verdict: it is one, and it looks like the others.
    """
    import re as _re

    src = (ROOT / "src" / "onpar" / "cli.py").read_text()
    # One implementation, both callers — the point of the fix. Two copies would
    # be this defect again, waiting for the next divergence.
    assert src.count("def _refuse_ungraded(") == 1
    assert len(_re.findall(r"_refuse_ungraded\(", src)) == 3, (
        "expected the definition plus a call from prove and from migrate"
    )


def test_migrate_refuses_a_blank_candidate_without_an_endpoint(monkeypatch, tmp_path):
    """`prove_it` must carry the same refusal `cmd_prove` has: `distill` writes
    every candidate answer blank, and without `--candidate-endpoint` to fill
    them, scoring them as-is would report a fabricated 0% verdict — a HOLD
    recorded and rendered with the same confidence as a real comparison."""
    from onpar import cli, core

    log, key = tmp_path / "captures.log", tmp_path / "capture.key"
    log.write_bytes(b"not read, only checked for existence")
    key.write_bytes(b"not read, only checked for existence")
    monkeypatch.setattr(core, "available", lambda: True)
    monkeypatch.setattr(core, "read_captures", lambda *a, **k: _rows())

    code = cli.main(
        [
            "migrate",
            "--candidate",
            "cand",
            "--capture",
            str(log),
            "--key",
            str(key),
            "--state",
            str(tmp_path / "migration.json"),
            "--budget",
            "50",
            "--min-per-cluster",
            "2",
        ]
    )
    assert code == 1
    assert not (tmp_path / "migration.json").exists(), (
        "a refused run must not record a state file, or the refusal reads as a run"
    )


# --- repeated looks (ADR-0021) -------------------------------------------------


def test_every_pass_is_a_look_and_each_one_is_stricter():
    st = migrate.State(candidate="cand", started="2026-12-15")
    zs = []
    for _ in range(3):
        st, run, _ = migrate.step(st, rows=_rows(), prove=_prover(), today=date(2026, 12, 15))
        zs.append(run.z)
    assert [r.look for r in st.runs] == [1, 2, 3] and st.looks == 3
    assert zs == sorted(zs) and zs[0] < zs[2], zs
    assert zs[0] > 1.96, "even the first look pays for the looks that may follow"


def test_the_look_count_outlives_the_history_trim(tmp_path):
    """`runs` is a ring of 20. A count read off its length would hand look 21
    the leniency of look 20 forever — and look 1's after a manual trim."""
    st = migrate.State(candidate="cand", started="2026-12-15")
    p = tmp_path / "m.json"
    made = 25
    for _ in range(made):
        st, _, _ = migrate.step(st, rows=_rows(), prove=_prover(), today=date(2026, 12, 15))
        migrate.save_state(st, p)
        st = migrate.load_state(p, "cand")
    assert len(st.runs) < made
    assert st.looks == made and st.runs[-1].look == made


def test_a_state_from_before_looks_were_counted_is_not_forgiven(tmp_path):
    """An old state file has been looked at once per recorded run. Loading it
    as look zero would restart the error budget on a migration already under way."""
    st = migrate.State(candidate="cand", started="2026-11-01")
    for _ in range(4):
        st, _, _ = migrate.step(st, rows=_rows(), prove=_prover(), today=date(2026, 11, 1))
    old = json.loads(st.to_json())
    del old["looks"]
    for r in old["runs"]:
        del r["look"], r["z"]
    p = tmp_path / "m.json"
    p.write_text(json.dumps(old))

    back = migrate.load_state(p, "cand")
    assert back.looks == 4
    back, run, _ = migrate.step(back, rows=_rows(), prove=_prover(), today=date(2026, 12, 15))
    assert run.look == 5


def test_a_pass_that_proved_nothing_did_not_look():
    st = migrate.State(candidate="cand", started="2026-12-15")

    def broken(doc):
        raise ValueError("no candidate replies were collected")

    with pytest.raises(ValueError):
        migrate.step(st, rows=_rows(), prove=broken)
    assert st.looks == 0 and st.runs == []


def test_the_render_says_which_look_and_what_it_cost():
    st = migrate.State(candidate="cand", started="2026-12-15")
    st, run, decision = migrate.step(st, rows=_rows(), prove=_prover(), today=date(2026, 12, 15))
    text = migrate.render(st, run, decision)
    assert "Look 1 of this migration" in text and f"z={run.z:.2f}" in text
    assert "Rollback is not held to it" in text


def test_thirty_looks_at_a_candidate_on_the_bar_stay_under_five_percent():
    """The claim itself, measured rather than asserted.

    A candidate sitting exactly *at* a 90% bar has not cleared it. Looked at
    thirty times on a fresh 200 items, the ordinary interval says it has in
    roughly four migrations out of ten; spent across looks, it stays under the
    5% it advertises. Seeded, so this is one fixed experiment and not a flake.

    Both halves are asserted. Without the first, the test would still pass if
    the simulation stopped being able to produce a false advance at all.
    """
    import random

    from onpar.prove.stats import Z_95, look_z, wilson

    rng = random.Random(20261215)
    bar, n, looks, trials = 0.90, 200, 30, 400
    zs = [look_z(k) for k in range(1, looks + 1)]
    naive = corrected = 0
    for _ in range(trials):
        hit_naive = hit_corrected = False
        for z in zs:
            passed = sum(rng.random() < bar for _ in range(n))
            hit_naive |= wilson(passed, n, Z_95).low > bar
            hit_corrected |= wilson(passed, n, z).low > bar
        naive += hit_naive
        corrected += hit_corrected
    assert naive / trials > 0.25, f"the uncorrected loop should fail often, got {naive / trials}"
    assert corrected / trials < 0.05, f"corrected false-advance rate {corrected / trials}"


# --- reading the gateway (ADR-0030) --------------------------------------------


def _phase(name: str = "canary", percent: int = 25) -> dict:
    return {
        "routes": [
            {
                "cluster": "other",
                "phase": {"phase": "off"},
                "candidate_percent": 0,
                "transitional": False,
            },
            {
                "cluster": None,
                "phase": {"phase": name},
                "candidate_percent": percent,
                "transitional": True,
            },
        ]
    }


def _health(*, errors: int = 0, p95: int | None = 210) -> dict:
    return {
        "since": 1,
        "source": "served",
        "candidate": {"requests": 100, "errors": errors, "p95_ms": p95, "shed": 0},
        "incumbent": {"requests": 300, "errors": 0, "p95_ms": 200},
        "auto_rollback": True,
        "thresholds": {},
    }


@pytest.fixture
def gateway():
    """A stub on an ephemeral port. Set `bodies[path]` to a dict or raw bytes."""
    bodies: dict[str, object] = {"/control/phase": _phase(), "/control/health": _health()}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = bodies[self.path]
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", bodies
    server.shutdown()
    server.server_close()


def _migrate(monkeypatch, tmp_path, *extra: str) -> tuple[int, Path]:
    from onpar import cli, core

    log, key = tmp_path / "captures.log", tmp_path / "capture.key"
    log.write_bytes(b"x")
    key.write_bytes(b"x")
    monkeypatch.setattr(core, "available", lambda: True)
    monkeypatch.setattr(core, "read_captures", lambda *a, **k: _rows())
    monkeypatch.setattr(
        cli,
        "_collect_replies",
        lambda items, args: ([replace(i, candidate=i.baseline) for i in items], []),
    )
    state = tmp_path / "migration.json"
    argv = ["migrate", "--candidate", "cand", "--capture", str(log), "--key", str(key)]
    argv += ["--state", str(state), "--candidate-endpoint", "http://unused", *extra]
    return cli.main(argv), state


def test_healthy_numbers_let_a_live_stage_advance(monkeypatch, tmp_path, capsys, gateway):
    url, _ = gateway
    code, state = _migrate(monkeypatch, tmp_path, "--gateway", url)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "From the gateway: canary 25%" in out and "automatic rollback on" in out
    assert "no health signal" not in out
    saved = migrate.load_state(state)
    assert (saved.stage_phase, saved.stage_percent) == ("canary", 25)
    assert saved.runs[-1].action == "advance" and saved.runs[-1].proposed == "canary 50%"


@pytest.mark.parametrize(
    "health, why",
    [(_health(errors=9), "failing 9.0%"), (_health(p95=900), "4.5× slower")],
)
def test_unhealthy_numbers_roll_back(monkeypatch, tmp_path, gateway, health, why):
    url, bodies = gateway
    bodies["/control/health"] = health
    code, state = _migrate(monkeypatch, tmp_path, "--gateway", url)
    run = migrate.load_state(state).runs[-1]
    assert code == 0
    assert run.action == "roll_back" and why in run.reason, run.reason


def _bad(path: tuple[str, ...], value: object) -> dict:
    body = _health()
    target = body
    for k in path[:-1]:
        target = target[k]
    target[path[-1]] = value
    return body


@pytest.mark.parametrize(
    "endpoint, body, named",
    [
        ("health", b"{not json", "did not answer with JSON"),
        ("health", b"[]", "field health must be an object"),
        ("health", _bad(("candidate", "errors"), "9"), "health.candidate.errors"),
        ("health", _bad(("candidate", "requests"), True), "health.candidate.requests"),
        ("health", _bad(("candidate", "errors"), 101), "health.candidate.errors"),
        ("health", _bad(("incumbent", "p95_ms"), -1), "health.incumbent.p95_ms"),
        ("health", _bad(("incumbent",), None), "health.incumbent"),
        ("health", _bad(("auto_rollback",), "yes"), "health.auto_rollback"),
        ("health", _bad(("source",), "guessed"), "health.source"),
        ("phase", {"routes": {}}, "phase.routes"),
        ("phase", {"routes": []}, "default route"),
        ("phase", _phase("canary", 250), "candidate_percent"),
        ("phase", _phase("warp", 1), "unknown: 'warp'"),
        ("phase", _phase("split", 100), "in the 'split' phase"),
        ("phase", _phase("off", 0), "in the 'off' phase"),
    ],
)
def test_a_bad_gateway_answer_exits_1_and_names_it(
    monkeypatch, tmp_path, capsys, gateway, endpoint, body, named
):
    url, bodies = gateway
    bodies[f"/control/{endpoint}"] = body
    code, state = _migrate(monkeypatch, tmp_path, "--gateway", url)
    err = capsys.readouterr().err
    assert code == 1 and named in err and "Traceback" not in err, err
    assert not state.exists(), "a refused read must not record a run"


def test_an_unreachable_gateway_exits_1_and_a_bad_url_exits_2(monkeypatch, tmp_path, capsys):
    # Port 0 is never listening, so this needs no port that might be in use.
    code, _ = _migrate(monkeypatch, tmp_path, "--gateway", "http://127.0.0.1:0")
    assert code == 1 and "could not read the gateway" in capsys.readouterr().err
    code, _ = _migrate(monkeypatch, tmp_path, "--gateway", "file:///etc/hosts")
    assert code == 2 and "file:///etc/hosts" in capsys.readouterr().err


def test_without_a_gateway_the_state_file_still_names_the_stage(monkeypatch, tmp_path, capsys):
    migrate.save_state(
        migrate.State(candidate="cand", stage_phase="canary", stage_percent=25),
        tmp_path / "migration.json",
    )
    code, state = _migrate(monkeypatch, tmp_path)
    assert code == 0 and "From the gateway" not in capsys.readouterr().out
    assert "no health signal" in migrate.load_state(state).runs[-1].reason
