"""Installing into other programs' config files. Every path here is inside tmp_path."""

from __future__ import annotations

import json
import tomllib

import pytest

from onpar import cli, clients

IDS = [c.id for c in clients.CLIENTS]


@pytest.fixture
def box(tmp_path, monkeypatch):
    home, cwd = tmp_path / "home", tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()
    monkeypatch.setattr(clients.Path, "home", lambda: home)
    for v in ("CODEX_HOME", "COPILOT_HOME", "XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(clients.shutil, "which", lambda name, path=None: "/opt/bin/onpar-mcp")
    return home, cwd


def everything(tmp_path):
    return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


@pytest.mark.parametrize("name", IDS)
def test_install_is_idempotent_and_uninstall_reverses_it(box, tmp_path, name, capsys):
    home, cwd = box
    path = clients.client(name).file(home, cwd)
    assert path.is_relative_to(tmp_path)
    assert cli.main(["mcp", "install", "--client", name, "--print"]) == 0
    assert everything(tmp_path) == {}, "--print wrote something"
    assert "/opt/bin/onpar-mcp" in capsys.readouterr().out

    assert cli.main(["mcp", "install", "--client", name]) == 0
    first = everything(tmp_path)
    assert path in first and b"onpar-mcp" in first[path]
    assert cli.main(["mcp", "install", "--client", name]) == 0
    assert everything(tmp_path) == first, "a second install changed something"

    assert cli.main(["mcp", "uninstall", "--client", name]) == 0
    assert not path.exists() or b"onpar" not in path.read_bytes()


@pytest.mark.parametrize("name", IDS)
def test_other_settings_survive_and_the_file_is_backed_up(box, name):
    home, cwd = box
    c = clients.client(name)
    path = c.file(home, cwd)
    path.parent.mkdir(parents=True, exist_ok=True)
    if c.toml:
        before = '# mine\nmodel = "x"\n\n[mcp_servers.other]\ncommand = "keep"  # note\n'
    else:
        doc = other = {}
        for key in c.keys:
            other[key] = {}
            other = other[key]
        other["other"] = {"command": "keep", "env": {"TOKEN": "s3cret"}}
        before = json.dumps(doc | {"zeta": 1, "alpha": "é"}, indent=4, ensure_ascii=False) + "\n"
    path.write_text(before)
    assert cli.main(["mcp", "install", "--client", name]) == 0
    after = path.read_text()
    parsed = tomllib.loads(after) if c.toml else json.loads(after)
    assert "keep" in after and ("# note" in after or not c.toml)
    assert parsed != (tomllib.loads(before) if c.toml else json.loads(before))
    backups = list(path.parent.glob("*onpar-backup*"))
    assert [b.read_text() for b in backups] == [before]
    assert cli.main(["mcp", "uninstall", "--client", name]) == 0
    assert path.read_text() == before


def test_a_file_it_cannot_parse_is_left_alone(box, capsys):
    home, cwd = box
    path = clients.client("cursor").file(home, cwd)
    path.parent.mkdir(parents=True)
    path.write_text('{ // a comment\n "mcpServers": {} }')
    assert cli.main(["mcp", "install", "--client", "cursor"]) == 1
    assert path.read_text().startswith("{ // a comment")
    assert not list(path.parent.glob("*backup*"))
    assert "Nothing was changed" in capsys.readouterr().out


def test_someone_elses_token_is_not_shown(box, capsys):
    home, cwd = box
    path = clients.client("cursor").file(home, cwd)
    path.parent.mkdir(parents=True)
    servers = {
        "other": {"command": "x", "env": {"T": "s3cret-a"}},
        "onpar": {"command": "old", "env": {"ONPAR_EVAL_ROOT": "s3cret-b"}},
    }
    path.write_text(json.dumps({"mcpServers": servers}, indent=2))
    cli.main(["mcp", "install", "--client", "cursor"])
    assert "s3cret" not in "".join(capsys.readouterr())
    ours = json.loads(path.read_text())["mcpServers"]["onpar"]
    assert ours["env"] == {"ONPAR_EVAL_ROOT": "s3cret-b"}, "their setting was dropped"


def test_nothing_is_written_without_a_client(box, tmp_path, capsys):
    home, _ = box
    (home / ".cursor").mkdir()
    assert cli.main(["mcp", "install"]) == 0
    assert everything(tmp_path) == {}
    assert "cursor" in capsys.readouterr().out
    assert cli.main(["mcp"]) == 0
    assert everything(tmp_path) == {}


def test_local_actions_are_asked_for_by_name(box):
    home, cwd = box
    cli.main(["mcp", "install", "--client", "cursor"])
    path = clients.client("cursor").file(home, cwd)
    assert "allow-local-actions" not in path.read_text()
    cli.main(["mcp", "install", "--client", "cursor", "--allow-local-actions"])
    assert "--allow-local-actions" in path.read_text()


def test_unknown_clients_are_exit_2(box, capsys):
    assert cli.main(["mcp", "install", "--client", "nope"]) == 2
    assert cli.main(["mcp", "install", "--client", "aider"]) == 2
    assert "aider" in capsys.readouterr().err.lower()
    assert cli.main(["mcp", "list", "--client", "cursor"]) == 2


@pytest.mark.parametrize("name", ["cursor", "vscode"])
def test_a_link_is_followed_inside_home_and_refused_outside_it(box, tmp_path, name, capsys):
    home, cwd = box
    path = clients.client(name).file(home, cwd)
    path.parent.mkdir(parents=True)
    outside = tmp_path / "elsewhere.json"
    outside.write_text("{}")
    path.symlink_to(outside)
    assert cli.main(["mcp", "install", "--client", name]) == 1
    out = capsys.readouterr().out
    assert "outside your home directory" in out and "elsewhere.json" in out
    assert outside.read_text() == "{}" and not list(tmp_path.rglob("*onpar-backup*"))

    dotfiles = home / "dotfiles.json"
    dotfiles.write_text("{}")
    path.unlink()
    path.symlink_to(dotfiles)
    assert cli.main(["mcp", "install", "--client", name]) == 0
    assert path.is_symlink() and "onpar" in dotfiles.read_text()


def test_the_copy_uvx_runs_is_not_written_down(monkeypatch):
    """uv empties its cache; a path into it would work today and be gone next month."""
    for found, first in (
        ("/x/.cache/uv/archive-v0/abc/bin/onpar-mcp", "uvx"),
        ("/opt/bin/onpar-mcp", "/opt/bin/onpar-mcp"),
    ):
        monkeypatch.setattr(clients.shutil, "which", lambda name, found=found: found)
        assert clients.server_command()[0] == first


@pytest.mark.parametrize("entry", ["x", {}, {"command": 7}, {"command": "a", "args": 3}, []])
def test_an_entry_of_any_shape_has_a_state(box, entry):
    home, cwd = box
    path = clients.client("cursor").file(home, cwd)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"mcpServers": {"onpar": entry, "other": {"env": {"T": "s3cret"}}}}))
    got = clients.state(clients.client("cursor"), home, cwd)
    assert got["state"] in ("added", "broken") and "s3cret" not in json.dumps(got)


@pytest.mark.parametrize("name", ["codex", "copilot"])
def test_a_variable_cannot_move_an_install_outside_home_and_the_project(
    box, tmp_path, monkeypatch, capsys, name
):
    home, cwd = box
    c = clients.client(name)
    for inside in (home / "moved", cwd / "moved"):
        monkeypatch.setenv(c.moved_by, str(inside))
        assert cli.main(["mcp", "install", "--client", name]) == 0
    monkeypatch.setenv(c.moved_by, str(tmp_path / "elsewhere"))
    capsys.readouterr()
    assert cli.main(["mcp", "install", "--client", name]) == 1
    out = capsys.readouterr()
    assert str(tmp_path / "elsewhere" / c.path[-1]) in out.out and "Traceback" not in out.err
    assert not (tmp_path / "elsewhere").exists()
