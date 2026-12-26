"""The guided start: what a bare `onpar` asks, says, and never does by itself.

The rule that carries the weight: it asks only when a person can answer. A command
that waits for input in a Dockerfile or a CI step hangs the build. After that, it
starts nothing, opens nothing and contacts nothing that was not picked.
"""

from __future__ import annotations

import builtins
import json
import os
import re
import select
import subprocess
import sys
import time
from pathlib import Path

import pytest

from onpar import app, cli, clients, crew, hardware, launch, start, term
from onpar.hardware import Hardware

GB = 1024**3
MACHINE = Hardware("apple", "M4 Max", 128 * GB, 96 * GB, 546.0, 16)
TINY = Hardware("cpu", "laptop", 2 * GB, GB // 2, 20.0, 4)
SMALL = Hardware("apple", "M2", 8 * GB, 6 * GB, 100.0, 8)


@pytest.fixture
def quiet(monkeypatch, tmp_path):
    """The reference machine, an empty model cache, and no way to act by accident."""
    monkeypatch.setenv("ONPAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "person"))  # its coding agents are not a test's
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "person"))  # home, on Windows
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setattr(hardware, "detect", lambda: MACHINE)
    monkeypatch.setattr(start, "PACE", 0)

    def never(what):
        def explode(*_a, **_k):
            raise AssertionError(f"{what} without being picked")

        return explode

    for name in ("cmd_run", "cmd_ui", "cmd_learn"):
        monkeypatch.setattr(cli, name, never(name))
    monkeypatch.setattr(launch, "hf_exists", never("a request to the Hub"))
    monkeypatch.setattr(app.Session, "_plan", never("a size check"))
    monkeypatch.setattr(subprocess, "Popen", never("a process"))


@pytest.fixture
def answer(quiet, monkeypatch):
    """A terminal on both ends, with the answers scripted. An exception is raised as typed."""

    def scripted(*answers):
        # Here and not above: pytest swaps the streams between set-up and the test.
        monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
        monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
        left = iter(answers)

        def fake(_prompt: str = "") -> str:
            said = next(left, EOFError())
            if isinstance(said, BaseException):
                raise said
            return said

        monkeypatch.setattr(builtins, "input", fake)

    return scripted


# --- no terminal: it never waits ------------------------------------------------------


@pytest.mark.parametrize("argv", [[], ["start"], ["start", "--technical"], ["start", "--json"]])
@pytest.mark.parametrize("ends", [(False, True), (True, False), (False, False)])
def test_it_never_prompts_unless_both_ends_are_a_terminal(quiet, monkeypatch, capsys, argv, ends):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: ends[0])
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: ends[1])

    def explode(*_a, **_k):
        raise AssertionError("it tried to read an answer")

    monkeypatch.setattr(builtins, "input", explode)
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert "M4 Max" in out and "onpar fit" in out


def test_json_is_one_object_even_on_a_terminal(answer, capsys):
    answer()
    assert cli.main(["start", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert set(doc) == {
        *("version", "machine", "total_gb", "usable_gb", "says", "fits", "known"),
        *("choices", "agents", "coding_agents", "next"),
    }
    assert [a["name"] for a in doc["agents"]] == ["Profiler", "Scout", "Tuner", "Critic"]
    assert 4 <= len(doc["choices"]) <= 6
    # Every command it recommends is one this parser accepts.
    import shlex

    for step in doc["next"]:
        if argv := shlex.split(step["command"])[1:]:
            cli.build_parser().parse_args(argv)


def test_a_machine_nothing_fits_exits_1_and_says_where_to_go(quiet, monkeypatch, capsys):
    monkeypatch.setattr(hardware, "detect", lambda: TINY)
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    assert cli.main([]) == 1
    out = capsys.readouterr().out
    assert out.count("0 of the") == 1 and "onpar host " in out


@pytest.mark.parametrize("argv", [["definitely-not-a-command"], ["start", "--nope"], ["--nope"]])
def test_a_wrong_call_is_still_a_usage_error(quiet, capsys, argv):
    with pytest.raises(SystemExit) as e:
        cli.main(argv)
    assert e.value.code == 2 and "usage: onpar" in capsys.readouterr().err


def test_the_two_wordings_cannot_both_be_asked_for(quiet):
    with pytest.raises(SystemExit) as e:
        cli.main(["start", "--plain", "--technical"])
    assert e.value.code == 2


def test_help_opens_with_where_to_start():
    epilog = cli.build_parser().epilog or ""
    assert epilog.splitlines()[0].startswith("new here? run `onpar`")


def test_a_named_command_still_works(quiet, capsys):
    assert cli.main(["fit", "--context", "8k"]) == 0
    assert "M4 Max" in capsys.readouterr().out


# --- the conversation ------------------------------------------------------------------


def test_a_number_runs_the_four_agents_and_ends_in_a_plan(answer, capsys):
    answer("1", "q")
    assert cli.main([]) == 0
    out = re.sub(r"\x1b\[[0-9;]*[mK]", "", capsys.readouterr().out)
    at = [
        out.index(f"{mark} {name}")
        for mark, name in zip("✓✓✓⚠", ("Profiler", "Scout", "Tuner", "Critic"), strict=True)
    ]
    assert at == sorted(at)
    assert "Your plan" in out and "estimate" in out and "Not proven:" in out
    assert "What next?" in out and "Nothing was started" in out
    assert "tok/s" not in out, "the plain wording used a unit nobody outside the trade reads"


def test_the_technical_wording_shows_the_arithmetic_and_the_command(answer, capsys):
    answer("1", "q")
    assert cli.main(["start", "--technical"]) == 0
    out = capsys.readouterr().out
    assert "tok/s" in out and "onpar run " in out and "[assumed]" in out


def test_free_text_reaches_the_profiler(answer, capsys):
    answer("a voice bot for 30 people", "q")
    assert cli.main([]) == 0
    assert "You want a voice assistant" in capsys.readouterr().out


def test_a_wrong_number_or_an_empty_line_is_asked_again(answer, capsys):
    answer("9", "", "0", "1", "x", "99", "q")
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert out.count("or use your own words.") == 2 and out.count("Pick a number from 1 to 6.") >= 1


def test_what_is_typed_cannot_write_to_the_terminal(answer, capsys):
    answer("a chat bot \x1b]0;owned\x07", "q")
    cli.main([])
    assert "\x1b]0;" not in capsys.readouterr().out


@pytest.mark.parametrize("answers", [(), ("1",), ("1", "1")], ids=["ask", "menu", "size"])
@pytest.mark.parametrize("how,code", [(KeyboardInterrupt, 130), (EOFError, 0)])
def test_leaving_at_any_prompt_is_clean(answer, monkeypatch, capsys, answers, how, code):
    monkeypatch.setattr(app.Session, "_plan", _sized())
    answer(*answers, how())
    assert cli.main([]) == code
    out, err = capsys.readouterr()
    assert "Nothing was started" in out and "Traceback" not in err


def test_a_job_too_big_for_the_machine_is_a_plain_no(answer, monkeypatch, capsys):
    monkeypatch.setattr(hardware, "detect", lambda: TINY)
    answer("1")
    assert cli.main([]) == 1
    out = capsys.readouterr().out
    assert "the smallest one onpar knows needs more" in out and "onpar host " in out
    assert "not needed" in out and "What next?" not in out


def test_a_job_too_big_offers_the_smaller_one_that_fits(answer, monkeypatch, capsys):
    monkeypatch.setattr(hardware, "detect", lambda: SMALL)
    answer("a chat assistant for 500 people with 128k context")
    assert cli.main([]) == 1
    out = capsys.readouterr().out
    assert "too big for this computer" in out and "onpar fit --context 8192" in out


# --- nothing without a choice ------------------------------------------------------------


def _sized(tried: tuple[str, ...] = ()):
    """`Session._plan` for a machine where the Hub answered, or had no file for `tried`."""

    def plan(self, choice):
        if choice.model in tried:
            raise app.Conflict("no download", tried=["org/x"], absent=True)
        plan.asked.append(choice.model)
        return None, launch_weights()

    plan.asked = []
    return plan


def launch_weights():
    return app.Weights("org/x", "/nowhere", 10 * GB, 10 * GB, 500 * GB)


@pytest.mark.parametrize("last", ["n", "", "nope"])
def test_the_size_is_stated_and_only_yes_starts(answer, monkeypatch, capsys, last):
    monkeypatch.setattr(app.Session, "_plan", _sized())
    answer("1", "1", last, "q")
    assert cli.main([]) == 0  # `cmd_run` raises if it is reached
    assert "10.0 GB to download" in capsys.readouterr().out


def test_yes_runs_exactly_the_plan_it_showed(answer, monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(app.Session, "_plan", _sized())
    monkeypatch.setattr(cli, "cmd_run", lambda args: ran.append(args) or 0)
    answer("1", "1", "y")
    assert cli.main([]) == 0
    (args,) = ran
    plan = start.play("a chat assistant", MACHINE, lambda _s: None)["body"]
    assert (args.model, args.quant, args.concurrency) == (
        plan["model"],
        plan["quant"],
        plan["concurrency"],
    )
    assert f"$ onpar run {plan['model']}" in capsys.readouterr().out


def test_a_model_with_no_download_falls_through_to_the_next_that_fits(answer, monkeypatch, capsys):
    r = start.play("a chat assistant", MACHINE, lambda _s: None)
    sized = _sized(tried=(r["body"]["model"],))
    monkeypatch.setattr(app.Session, "_plan", sized)
    answer("1", "1", "n", "q")
    assert cli.main([]) == 0
    assert sized.asked == [r["next_best"][0]["body"]["model"]]
    assert "no ready-made download" in capsys.readouterr().out


def test_an_unreachable_hub_is_not_called_a_missing_download(monkeypatch, tmp_path, capsys):
    """It once walked through every model that fits, saying none could be downloaded,
    on a Python with no certificates. The real resolver runs here; only the wire fails."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setenv("ONPAR_HOME", str(tmp_path / "home"))
    asked = []

    def down(repo):
        asked.append(repo)
        raise OSError("certificate verify failed")

    monkeypatch.setattr(launch, "hf_exists", down)
    monkeypatch.setattr(app.Session, "_exists", lambda self, repo: down(repo))
    with pytest.raises(app.Conflict) as e:
        app.Session(MACHINE)._plan(app.Choice(model="qwen4-35b-a3b", quant="q4"))
    assert e.value.extra["tried"] and e.value.extra["absent"] is False
    r = start.play("a chat assistant", MACHINE, lambda _s: None) | {"on_disk": False}
    asked.clear()
    assert start._agreed(r, MACHINE) == ""
    out = capsys.readouterr().out
    assert len(asked) == 1 and "Not started." in out and "no ready-made" not in out


@pytest.mark.parametrize("pick,name", [("2", "cmd_ui"), ("3", "cmd_learn")])
def test_the_app_and_the_lessons_open_only_when_picked(answer, monkeypatch, pick, name):
    opened = []
    monkeypatch.setattr(cli, name, lambda args: opened.append(name) or 0)
    answer("1", pick)
    assert cli.main([]) == 0 and opened == [name]


# --- the crew behind it --------------------------------------------------------------------


@pytest.mark.parametrize("choice", start.CHOICES, ids=lambda c: c[0].value)
def test_every_choice_is_planned_and_its_command_runs_the_same_engine(quiet, choice):
    """The Critic's command used to drop the use case, so an extraction plan made for
    llama.cpp printed a command that started MLX."""
    use_case, label, _, goal = choice
    assert crew._use_case_from_words(goal)[0] is use_case, label
    r = start.play(goal, MACHINE, lambda _s: None)
    assert r["ok"] and f"--use-case {use_case.value}" in r["command"]
    run = crew.conduct(goal, hw=MACHINE, persist=False)
    lines = [c for e in run.events if isinstance(e.value, list) for c in e.value]
    (serve,) = [c for c in lines if c.startswith("onpar run ")]
    assert f"--use-case {use_case.value}" in serve
    cli.build_parser().parse_args(r["command"].split()[1:])


# --- the terminal's colours -----------------------------------------------------------------


def test_every_colour_reads_on_a_black_and_on_a_white_terminal():
    """A terminal does not say what its background is, so each has to work on both."""

    def light(c: str) -> float:
        parts = [int(c[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    for name, colour in term.PALETTE.items():
        assert 1.05 / (light(colour) + 0.05) >= 3 and (light(colour) + 0.05) / 0.05 >= 3, name


# --- a real terminal --------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pty")
def test_a_real_terminal_can_hold_the_conversation(tmp_path):
    """`isatty` and `input` are the parts a fake replaces, so one run uses neither."""
    import pty

    main, side = pty.openpty()
    env = os.environ | {
        "ONPAR_HOME": str(tmp_path / "home"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "HF_HUB_CACHE": str(tmp_path / "hub"),
        "TERM": "xterm-256color",
    }
    run = subprocess.Popen(
        [sys.executable, "-m", "onpar.cli"], stdin=side, stdout=side, stderr=side, env=env
    )
    os.close(side)
    seen, sent, stop = b"", False, time.monotonic() + 60
    while time.monotonic() < stop:
        if not select.select([main], [], [], 1)[0]:
            continue
        try:
            seen += os.read(main, 4096)
        except OSError:  # Linux raises when the other end has closed
            break
        if not sent and seen.rstrip().endswith("›".encode()):
            os.write(main, b"q\n")
            sent = True
        if b"any time." in seen:
            break
    assert run.wait(30) == 0
    os.close(main)
    assert "What do you want to build?" in seen.decode() and "Nothing was started" in seen.decode()


@pytest.mark.parametrize("engine", sorted(launch.OFFLINE_ENV))
def test_the_engine_stays_offline_only_when_the_copy_it_will_open_is_complete(
    tmp_path, monkeypatch, engine
):
    """Both ask the Hub about a cached repo at start; offline, both open `refs/main`."""
    from types import SimpleNamespace

    var = launch.OFFLINE_ENV[engine]
    for name in launch.OFFLINE_ENV.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    gguf = engine == "llama.cpp"
    plan = SimpleNamespace(engine=engine, repo="org/name" + (":Q4_K_M" if gguf else ""))
    repo = tmp_path / "models--org--name"
    old = repo / "snapshots" / "old"
    old.mkdir(parents=True)
    (old / "config.json").write_text("{}")
    (old / ("name-Q4_K_M.gguf" if gguf else "model.safetensors")).write_bytes(b"x" * 64)
    assert app.on_disk(plan.repo) == 64
    assert launch._stay_offline(plan) == {}, "no refs/main: offline would find nothing"

    (repo / "refs").mkdir()
    (repo / "refs" / "main").write_text("old")
    assert launch._stay_offline(plan) == {var: "1"}

    # A newer version was started and not finished. Offline would open that one.
    (repo / "refs" / "main").write_text("new")
    assert launch._stay_offline(plan) == {}

    (repo / "refs" / "main").write_text("old")
    monkeypatch.setenv(var, "0")
    assert launch._stay_offline(plan) == {}, "the person's own setting wins"


@pytest.mark.parametrize("engine", ["vllm", "sglang", "ollama"])
def test_an_engine_nobody_watched_is_not_told_to_stay_offline(monkeypatch, engine):
    from types import SimpleNamespace

    monkeypatch.setattr(app, "on_disk", lambda *_a, **_k: 4096)
    assert launch._stay_offline(SimpleNamespace(engine=engine, repo="org/name")) == {}


# --- a headcount is not a load -----------------------------------------------------------------


def test_twenty_people_become_four_at_once_and_it_says_why(quiet):
    steps = []
    r = start.play("a helpdesk bot for 20 people", MACHINE, steps.append)
    said = next(s for s in steps if s.get("role") == "profiler" and s["state"] == "done")
    for part in ("20 people", "4 of them", "an assumption, 1 in 5", "“20 at once”"):
        assert part in said["plain"], part
    crowd = next(f for f in said["facts"] if f["name"] == "concurrency")
    assert (crowd["value"], crowd["kind"]) == ("4", "assumed"), "a guess was shown as computed"
    assert "4 of your 20 people" in r["assumed"][0]
    # The CLI's `onpar crew` prints the same reason.
    text = crew.conduct("a helpdesk bot for 20 people", hw=MACHINE, persist=False).render()
    assert "4  [assumed]" in text and 'say "20 at once"' in text


def test_the_words_it_offers_do_what_it_says(quiet):
    r = start.play("a helpdesk bot for 20 people, 20 at once", MACHINE, lambda _s: None)
    assert r["body"]["concurrency"] == 20
    assert not any("people" in a for a in r["assumed"])


def test_the_number_can_be_changed_from_the_menu(answer, capsys):
    answer("a helpdesk bot for 20 people", "4", "lots", "0", "12", "q")
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert out.count("A whole number from 1 to") == 2
    assert "planned for 4" in out and "planned for 12" in out and "for 12 people at once" in out


# --- a coding agent as a way in ----------------------------------------------------


@pytest.fixture
def person(quiet, tmp_path, monkeypatch):
    """A home with Cursor and Gemini CLI in it, and nothing of onpar's."""
    home = tmp_path / "person"
    for sign in (".cursor", ".gemini"):
        (home / sign).mkdir(parents=True)
    monkeypatch.chdir(home)
    monkeypatch.setattr(clients.shutil, "which", lambda name, path=None: f"/opt/bin/{name}")
    return home


def _files(home):
    return {p.relative_to(home).as_posix(): p.read_text() for p in home.rglob("*") if p.is_file()}


def test_the_menu_shows_the_change_and_writes_only_after_a_yes(person, answer, capsys):
    # 1: a chat assistant. 4: the agents row. 1: Cursor.
    answer("1", "4", "1", "n", "q")
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert "Use onpar from Cursor, Gemini CLI" in out
    assert str(Path("~/.cursor/mcp.json")) in out and '+    "onpar": {' in out
    assert "Nothing was changed" in out and _files(person) == {}

    answer("1", "4", "1", "y", "q")
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert list(_files(person)) == [".cursor/mcp.json"]
    assert clients.ACTIONS_FLAG not in _files(person)[".cursor/mcp.json"]
    assert f'Ask it: "{clients.SAY}"' in out

    answer("1", "4", "1", "q")
    assert cli.main([]) == 0
    assert "already in Cursor" in capsys.readouterr().out


def test_the_menu_backs_up_and_refuses_as_the_command_does(person, answer, capsys):
    ours = person / ".cursor/mcp.json"
    ours.write_text("{ // mine\n}")
    answer("1", "4", "1", "q")
    assert cli.main([]) == 0
    assert "Not changed" in capsys.readouterr().out and ours.read_text() == "{ // mine\n}"
    ours.write_text('{"keep": 1}')
    answer("1", "4", "1", "y", "q")
    assert cli.main([]) == 0
    assert '{"keep": 1}' in [t for n, t in _files(person).items() if "onpar-backup" in n]


def test_a_script_is_told_the_command_and_nothing_is_written(person, capsys):
    assert cli.main(["start", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    found = doc["coding_agents"]
    assert found["run_by"] is None and [f["state"] for f in found["found"]] == ["absent"] * 2
    assert found["add"] == "onpar mcp install --client cursor"
    assert doc["next"][-1]["command"] == "onpar mcp install"
    assert _files(person) == {}


@pytest.mark.parametrize(("variable", "name"), clients.AGENT_VARIABLES)
def test_an_agent_is_pointed_at_the_tools_and_never_asked(
    person, answer, monkeypatch, capsys, variable, name
):
    monkeypatch.setenv(variable, "1")
    answer()  # a terminal on both ends, and nobody to answer
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert name in out and "SKILL.md" in out and "onpar mcp install --client" in out
    assert "What do you want to build" not in out
    assert cli.main(["start", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["coding_agents"]["run_by"] == name


def test_a_person_in_an_editors_terminal_still_gets_the_conversation(
    person, answer, monkeypatch, capsys
):
    """Claude Code's editor extension sets this variable for the person too."""
    monkeypatch.setenv("CLAUDECODE", "1")
    answer("q")
    assert cli.main([]) == 0
    assert "What do you want to build" in capsys.readouterr().out


def test_an_agent_that_already_has_the_tools_is_told_which_to_call(person, monkeypatch, capsys):
    assert cli.main(["mcp", "install", "--client", "cursor"]) == 0
    monkeypatch.setenv("CURSOR_AGENT", "1")
    capsys.readouterr()
    assert cli.main(["start", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["next"][0]["command"] == "onpar_next"
