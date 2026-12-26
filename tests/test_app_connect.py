"""The app writing another program's settings file (ADR-0035), over a socket."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from onpar import clients, ui
from test_app_security import client  # noqa: F401  (a fixture)

READ, ADD = "/api/coding-agents", "/api/coding-agents/add"
#: As onpar shows it, with this system's separator.
CURSOR = str(Path("~/.cursor/mcp.json"))


@pytest.fixture
def person(tmp_path, monkeypatch):
    home = tmp_path / "person"
    for sign in (".cursor", ".codex", ".continue"):
        (home / sign).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # home, on Windows
    for v in ("CODEX_HOME", "COPILOT_HOME"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.chdir(home)
    monkeypatch.setattr(clients.shutil, "which", lambda name, path=None: f"/opt/bin/{name}")
    return home


def _files(home):
    return {p.relative_to(home).as_posix(): p.read_text() for p in home.rglob("*") if p.is_file()}


def _shown(client, name="cursor"):  # noqa: F811
    doc = json.loads(client("GET", READ)[2])
    row = next(a for a in doc["agents"] if a["client"] == name)
    return row, {"client": name, "file": row["file"], "diff": row["diff"]}


def test_it_writes_what_was_shown_and_nothing_before_that(client, person):  # noqa: F811
    row, press = _shown(client)
    assert row["state"] == "absent" and row["file"] == CURSOR and row["new_file"]
    assert _files(person) == {}, "looking wrote something"
    status, _, raw = client.post(ADD, press)
    assert status == 200 and json.loads(raw) == {"added": True, "file": row["file"], "backup": None}
    assert list(_files(person)) == [".cursor/mcp.json"]
    entry = json.loads(_files(person)[".cursor/mcp.json"])["mcpServers"]["onpar"]
    assert entry["command"] == "/opt/bin/onpar-mcp" and entry["args"] == []
    assert _shown(client)[0]["state"] == "added"
    assert json.loads(client.post(ADD, press)[2])["added"] is False


def test_it_is_the_same_file_the_command_writes(client, person, capsys):  # noqa: F811
    from onpar import cli

    client.post(ADD, _shown(client, "codex")[1])
    ours = _files(person)
    (person / ".codex/config.toml").unlink()
    assert cli.main(["mcp", "install", "--client", "codex"]) == 0
    assert _files(person) == ours


def test_the_old_file_is_kept_and_other_servers_are_never_sent(client, person):  # noqa: F811
    path = person / ".cursor/mcp.json"
    before = json.dumps({"mcpServers": {"other": {"command": "x", "env": {"T": "s3cret"}}}})
    path.write_text(before)
    raw = client("GET", READ)[2].decode()
    assert "s3cret" not in raw and str(person) not in raw
    answer = json.loads(client.post(ADD, _shown(client)[1])[2])
    assert answer["backup"].startswith(f"{CURSOR}.onpar-backup-")
    assert before in _files(person).values()
    assert "other" in json.loads(path.read_text())["mcpServers"]


def test_a_change_that_was_not_shown_is_refused(client, person):  # noqa: F811
    _, press = _shown(client)
    for other in (
        {"diff": ""},
        {"file": "~/.zshrc"},
        {"diff": None},
        {"diff": press["diff"] + " "},
    ):
        status, _, raw = client.post(ADD, press | other)
        assert status == 409 and "nothing was changed" in json.loads(raw)["error"]
    # The file gained an old entry of ours since: the change is another one now.
    path = person / ".cursor/mcp.json"
    path.write_text('{"mcpServers": {"onpar": {"command": "old"}}}')
    assert client.post(ADD, press)[0] == 409
    assert "old" in path.read_text() and len(_files(person)) == 1


@pytest.mark.parametrize(
    "name", [None, 7, "", "nope", "aider", "../../.zshrc", "vscode", "continue", ["cursor"]]
)
def test_only_the_known_files_can_be_named(client, person, name):  # noqa: F811
    status, _, raw = client.post(ADD, {"client": name, "file": "~/.zshrc", "diff": ""})
    assert status == 400 and json.loads(raw)["error"]
    assert _files(person) == {}


def test_nothing_sent_can_allow_local_actions(client, person):  # noqa: F811
    press = _shown(client)[1] | {"local_actions": True, "allow_local_actions": True, "args": ["x"]}
    assert client.post(ADD, press)[0] == 200
    assert clients.ACTIONS_FLAG not in "".join(_files(person).values())


def test_a_file_it_cannot_edit_is_left_alone_with_the_lines_to_paste(
    client,  # noqa: F811
    person,
    tmp_path,
):
    path = person / ".cursor/mcp.json"
    path.write_text("{ // mine\n}")
    row, press = _shown(client)
    assert row["state"] == "unreadable" and row["refused"] and '"onpar"' in row["paste"]
    status, _, raw = client.post(ADD, press)
    assert status == 409 and "--print" in json.loads(raw)["next_step"]
    assert path.read_text() == "{ // mine\n}"

    path.unlink()
    outside = tmp_path / "elsewhere.json"
    outside.write_text("{}")
    path.symlink_to(outside)
    assert client.post(ADD, press)[0] == 409
    assert outside.read_text() == "{}"


def test_the_new_paths_keep_every_rule(client, person):  # noqa: F811
    _, press = _shown(client)
    assert client("GET", READ, token=None)[0] == 401
    assert client("GET", READ, Host="evil.example")[0] == 403
    assert client.post(ADD, press, token=None)[0] == 401
    assert client.post(ADD, press, token="wrong")[0] == 401
    assert client.post(ADD, press, Host="evil.example")[0] == 403
    assert client.post(ADD, press, Origin="https://evil.example")[0] == 403
    assert client.post(ADD, press, Origin="null")[0] == 403
    assert client.post(ADD, press, Content_Type="text/plain")[0] == 415
    assert client("GET", ADD)[0] == 405
    assert client.post(READ, press)[0] == 405
    assert _files(person) == {}


def test_the_page_shows_the_file_and_the_change_before_the_button():
    js = (Path(ui.__file__).parent / "workbench.js").read_text()
    sheet = re.search(r"function connectSheet\(.*?\n}\n", js, re.S)[0]
    assert sheet.index("a.file") < sheet.index("change(a.diff)") < sheet.index("'Add it'")
    assert js.count("'/api/coding-agents/add'") == 1, "written from one button only"
