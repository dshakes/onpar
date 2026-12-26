"""Exit codes, `--json` hygiene and error messages: the CLI's contract with a script.

`2` means the invocation was wrong (fix it, do not retry); `1` means the call was
well-formed and the world did not cooperate or the answer is no.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from onpar import core
from onpar.cli import main
from onpar.prove.equivalence import CandidateReport, ClusterScore
from onpar.prove.receipt import issue
from onpar.prove.stats import wilson


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    """Never touch the real ~/.onpar."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # home, on Windows
    monkeypatch.setenv("NO_COLOR", "1")


def _run(argv: list[str], capsys) -> tuple[int, str, str]:
    try:
        rc = main(argv)
    except SystemExit as e:  # argparse
        rc = int(e.code or 0)
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def _receipt(tmp_path: Path) -> Path:
    cs = ClusterScore("c", "c", 1.0, wilson(90, 100), 0)
    r = issue(
        CandidateReport("cand", (cs,)), incumbent="inc", issued="2026-07-27", eval_set="a" * 64
    )
    p = tmp_path / "r.json"
    p.write_text(r.to_json())
    return p


# --- D1 ----------------------------------------------------------------------


@pytest.mark.parametrize("argv", [["prove", "x.json"], ["migrate"]])
@pytest.mark.parametrize("bar", ["95", "1.5", "0", "1", "-0.2", "nan", "abc"])
def test_a_bad_bar_is_a_usage_error_before_anything_runs(argv, bar, capsys):
    rc, out, err = _run([*argv, "--bar", bar], capsys)
    assert rc == 2
    assert "--bar" in err and not out


def test_a_percentage_bar_names_the_fraction_meant(capsys):
    _, _, err = _run(["prove", "x.json", "--bar", "95"], capsys)
    assert "did you mean 0.95" in err


# --- D2 ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["fit", "--context", "-5"],
        ["fit", "--context", "0"],
        ["fit", "--concurrency", "0"],
        ["learn", "basics", "99"],
        ["guard", "r.json", "--today", "notadate"],
    ],
)
def test_a_wrong_invocation_exits_2(argv, capsys):
    rc, out, err = _run(argv, capsys)
    assert rc == 2, err
    assert "Traceback" not in err


@pytest.mark.parametrize(
    "argv",
    [
        ["where", "nosuch"],
        ["fit", "--explain", "nosuch"],
        ["run", "nosuch", "--dry-run"],
        ["catalog", "nosuch"],
    ],
)
def test_an_unknown_id_is_an_answer_exit_1_not_a_usage_error(argv, capsys):
    """Well-formed, and the catalogue lacks the id: 1, as the Homebrew formula pins."""
    rc, out, err = _run(argv, capsys)
    assert rc == 1, err
    assert "Traceback" not in err and "error" in err


def test_a_well_formed_call_the_world_refused_still_exits_1(tmp_path, capsys):
    rc, _, err = _run(["receipt", str(tmp_path / "missing.json")], capsys)
    assert rc == 1 and "missing.json" in err


# --- D3 ----------------------------------------------------------------------


def test_every_json_command_offline_puts_only_json_on_stdout(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(core, "available", lambda: False)  # the notice path, any machine
    rcpt = str(_receipt(tmp_path))
    cases = [
        ["version"],
        ["fit"],
        ["where", "llama-3.1-8b"],
        ["catalog"],
        ["catalog", "llama-3.1-8b"],
        ["catalog-sources"],
        ["host", "llama-3.1-8b"],
        ["cache"],
        ["watch"],
        ["discover"],
        ["models"],
        ["distill"],
        ["doctor"],
        ["learn"],
        ["migrate", "--status"],
        ["migrate", "--candidate", "x"],
        ["guard", rcpt],
        ["receipt", rcpt],
        ["receipt", rcpt, "--against", rcpt],
        ["advise"],
    ]
    bad = []
    for argv in cases:
        _run([*argv, "--json"], capsys)  # flush
        rc, out, err = _run([*argv, "--json"], capsys)
        try:
            json.loads(out)
        except ValueError:
            bad.append((argv, rc, out[:120], err[:120]))
    assert not bad, bad


def test_the_extension_notice_goes_to_stderr(monkeypatch, capsys):
    monkeypatch.setattr(core, "available", lambda: False)
    rc, out, err = _run(["distill"], capsys)
    assert rc == 1 and not out and "compiled extension" in err


def test_receipt_against_json_reports_agreement(tmp_path, capsys):
    p = str(_receipt(tmp_path))
    rc, out, _ = _run(["receipt", p, "--against", p, "--json"], capsys)
    assert rc == 0
    got = json.loads(out)
    assert got["verified"] is True and got["digest"] == got["against_digest"]


# --- D5 ----------------------------------------------------------------------


def _evalset(tmp_path: Path) -> str:
    p = tmp_path / "e.json"
    p.write_text(
        json.dumps({"items": [{"item_id": "a", "cluster": "c", "prompt": "p", "baseline": "b"}]})
    )
    return str(p)


def test_an_unwritable_out_is_refused_before_collection(tmp_path, monkeypatch, capsys):
    import onpar.cli as cli

    def boom(*a, **k):
        raise AssertionError("collection started")

    monkeypatch.setattr(cli, "_collect_replies", boom)
    rc, _, err = _run(
        [
            "prove",
            _evalset(tmp_path),
            "--candidate-endpoint",
            "http://127.0.0.1:1/v1",
            "--out",
            str(tmp_path / "nodir" / "r.json"),
        ],
        capsys,
    )
    assert rc == 2 and "--out" in err and "nodir" in err
    # An --out that is itself a directory is caught just as early.
    rc, _, err = _run(
        ["prove", _evalset(tmp_path), "--candidate-endpoint", "http://127.0.0.1:1/v1"]
        + ["--out", str(tmp_path)],
        capsys,
    )
    assert rc == 2 and "not a writable file" in err


def test_a_provider_with_no_fitting_option_is_an_answer_not_a_usage_error(capsys):
    """Well-formed call, and the answer is no: exit 1 by the repo's convention."""
    rc, _, err = _run(["host", "llama-3.1-8b", "--free-only", "--provider", "runpod"], capsys)
    assert rc == 1 and "runpod" in err


@pytest.mark.parametrize("flag", ["--incumbent-cost", "--candidate-cost"])
@pytest.mark.parametrize("value", ["-5", "nan", "inf", "abc"])
def test_a_bad_cost_is_a_usage_error_not_a_post_collection_failure(flag, value, capsys):
    rc, _, err = _run(["prove", "x.json", flag, value], capsys)
    assert rc == 2 and flag in err


def test_replay_sessions_without_an_endpoint_is_refused_before_collection(tmp_path, capsys):
    rc, _, err = _run(["prove", _evalset(tmp_path), "--replay-sessions"], capsys)
    assert rc == 2 and "--candidate-endpoint" in err


# --- D8 ----------------------------------------------------------------------


@pytest.mark.parametrize("cmd", ["prove", "guard", "receipt"])
def test_malformed_json_names_the_file_and_the_position(cmd, tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("{\n  nope")
    rc, _, err = _run([cmd, str(bad)], capsys)
    assert rc == 1
    assert str(bad) in err and "line 2 column 3" in err


def test_a_json_file_that_is_not_a_receipt_names_the_file(tmp_path, capsys):
    p = tmp_path / "obj.json"
    p.write_text("{}")
    _, _, err = _run(["guard", str(p)], capsys)
    assert str(p) in err and "unknown receipt format" in err


def test_malformed_guard_side_files_name_the_file(tmp_path, capsys):
    bad = tmp_path / "traffic.json"
    bad.write_text("[")
    _, _, err = _run(["guard", str(_receipt(tmp_path)), "--traffic", str(bad)], capsys)
    assert str(bad) in err


# --- D6 ----------------------------------------------------------------------


def test_matrix_width_follows_the_tty_not_the_colour(tmp_path, monkeypatch):
    """NO_COLOR turns styling off; a narrow real terminal still gets the narrow form."""
    import io

    class Tty(io.StringIO):
        def isatty(self) -> bool:
            return True

    names = {f"k{i}": f"free text · <=1k context #{i}" for i in range(4)}
    rows = [
        {"item_id": f"{k}-{j}", "cluster": k, "prompt": "p", "baseline": "x", "candidate": "x"}
        for k in names
        for j in range(5)
    ]
    path = tmp_path / "e.json"
    path.write_text(
        json.dumps({"items": rows, "names": names, "shares": dict.fromkeys(names, 0.25)})
    )

    def render(columns: str) -> list[str]:
        monkeypatch.setenv("COLUMNS", columns)
        stream = Tty()
        monkeypatch.setattr("sys.stdout", stream)
        assert main(["prove", str(path)]) in (0, 1)
        return stream.getvalue().splitlines()

    wide = render("200")
    narrow = render("60")
    column_header = "free te…ntext #0"  # only the column-per-cluster form has it
    assert any(column_header in ln for ln in wide)
    assert not any(column_header in ln for ln in narrow), "the narrow terminal got the wide table"


@pytest.mark.parametrize("size", ["infk", "nank", "1e999", "abc"])
def test_a_context_size_that_is_not_a_number_is_a_usage_error_not_a_traceback(size, capsys):
    rc, _, err = _run(["fit", "--context", size], capsys)
    assert rc == 2 and "--context" in err and "Traceback" not in err
