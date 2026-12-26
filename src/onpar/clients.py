"""`onpar mcp install`: register the MCP server with a coding agent, and take it back out.

One table, one row per client: where its documented configuration file is, which key
holds the servers, and what one stdio entry looks like there. Everything else is the same
for all of them, so there is no class per client.

**Printing is the default.** Without a client named, nothing is written: every client
found on this machine gets its file and the exact lines that would change. Naming one
writes it, after a copy of the file has been made beside it.

**A file that cannot be parsed is not touched.** Several clients accept comments in their
JSON. Rewriting such a file would delete the comments, so it is refused, and the block to
paste is printed instead.

**The printed change never shows anything else in the file.** These files hold other
servers' tokens. The diff has no context lines, and an old onpar entry's `env` is masked.

Each row names the page its shape came from and the day it was read.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import shlex
import shutil
import sys
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .atomicio import atomic_write

__all__ = [
    "CLIENTS",
    "SAY",
    "Client",
    "Refused",
    "change",
    "detect",
    "driven_by",
    "server_command",
    "state",
    "write",
]

NAME = "onpar"
#: The day the documentation behind every row below was read.
CHECKED = "2026-12-25"


#: What to say to the agent once onpar is in it. The terminal, the app, the site and the
#: skill all give this one sentence.
SAY = "Use onpar to plan a model for this machine."
#: What the server is started with when it may start and stop a model.
ACTIONS_FLAG = "--allow-local-actions"

#: (variable, agent). An agent sets it for the commands it runs, and not for a person
#: typing in a terminal. CLAUDE_CODE_CHILD_SESSION: https://code.claude.com/docs/en/env-vars.
#: GEMINI_CLI: https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/shell.md.
#: The rest: https://github.com/vercel/vercel/tree/main/packages/detect-agent. All read on
#: `CHECKED`. CURSOR_TRACE_ID is left out: Cursor's own terminal sets it for its person.
AGENT_VARIABLES = (
    ("CLAUDE_CODE_CHILD_SESSION", "Claude Code"),
    ("GEMINI_CLI", "Gemini CLI"),
    ("CURSOR_AGENT", "Cursor"),
    ("CODEX_THREAD_ID", "Codex"),
    ("CODEX_SANDBOX", "Codex"),
    ("CODEX_CI", "Codex"),
    ("OPENCODE", "OpenCode"),
    ("COPILOT_CLI", "GitHub Copilot"),
)


def driven_by(*, terminal: bool) -> str:
    """The agent running this command, or an empty string.

    `terminal` says whether a person could be typing. Claude Code also sets CLAUDECODE in
    an editor's terminal, where one is, so alone it counts only without a terminal.
    """
    for variable, name in AGENT_VARIABLES:
        if os.environ.get(variable):
            return name
    return "Claude Code" if os.environ.get("CLAUDECODE") and not terminal else ""


class Refused(RuntimeError):  # noqa: N818 - a refusal, not a failure
    """The file is not one onpar can edit without risk; the message says what to do."""


@dataclass(frozen=True, slots=True)
class Client:
    """Where one client keeps its MCP servers."""

    id: str
    title: str
    #: Path parts under the home directory, or under the project when `project`.
    path: tuple[str, ...]
    #: The nested keys that lead to the map of servers.
    keys: tuple[str, ...]
    source: str
    #: `list` puts the command and its arguments in one array (OpenCode).
    shape: str = "split"
    extra: tuple[tuple[str, Any], ...] = ()
    toml: bool = False
    project: bool = False
    #: The path on macOS, where the documentation gives a different one.
    mac: tuple[str, ...] = ()
    #: The same for Windows.
    win: tuple[str, ...] = ()
    #: An environment variable naming the directory the file is in.
    moved_by: str = ""
    #: Paths under home whose presence means the client is installed.
    signs: tuple[str, ...] = ()
    #: The client's own command for the same thing, where it documents one.
    cli: str = ""
    note: str = ""

    def file(self, home: Path, cwd: Path) -> Path:
        if self.project:
            return cwd.joinpath(*self.path)
        # Only for the real home. A caller working in another one (every test, and the
        # self-check) must not be led back to this person's files by a variable.
        if self.moved_by and home == Path.home() and (root := os.environ.get(self.moved_by)):
            return Path(root) / self.path[-1]
        other = {"darwin": self.mac, "win32": self.win}.get(sys.platform)
        return home.joinpath(*(other or self.path))

    def entry(self, command: list[str]) -> dict[str, Any]:
        body: dict[str, Any] = dict(self.extra)
        if self.shape == "list":
            return body | {"command": command}
        return body | {"command": command[0], "args": command[1:]}


_STDIO = (("type", "stdio"),)

CLIENTS: tuple[Client, ...] = (
    Client(
        "claude-code",
        "Claude Code",
        (".claude.json",),
        ("mcpServers",),
        "https://code.claude.com/docs/en/mcp",
        extra=_STDIO,
        signs=(".claude", ".claude.json"),
        cli="claude mcp add --scope user onpar -- {command}",
        note="Claude Code rewrites this file while it runs; close it first, or use its command.",
    ),
    Client(
        "claude-desktop",
        "Claude Desktop",
        (".config", "Claude", "claude_desktop_config.json"),
        ("mcpServers",),
        "https://modelcontextprotocol.io/docs/develop/connect-local-servers",
        mac=("Library", "Application Support", "Claude", "claude_desktop_config.json"),
        win=("AppData", "Roaming", "Claude", "claude_desktop_config.json"),
        signs=("Library/Application Support/Claude", ".config/Claude", "AppData/Roaming/Claude"),
        note="Restart Claude Desktop afterwards.",
    ),
    Client(
        "cursor",
        "Cursor",
        (".cursor", "mcp.json"),
        ("mcpServers",),
        "https://docs.grok.com/build/agents-window/mcp",
        extra=_STDIO,
        signs=(".cursor",),
    ),
    Client(
        "vscode",
        "VS Code (this project)",
        (".vscode", "mcp.json"),
        ("servers",),
        "https://code.visualstudio.com/docs/copilot/reference/mcp-configuration",
        extra=_STDIO,
        project=True,
        signs=(".vscode",),
        cli="code --add-mcp {json}",
    ),
    Client(
        "copilot",
        "GitHub Copilot",
        (".copilot", "mcp-config.json"),
        ("mcpServers",),
        "https://code.visualstudio.com/docs/copilot/reference/mcp-configuration",
        extra=(*_STDIO, ("tools", ["*"])),
        moved_by="COPILOT_HOME",
        signs=(".copilot",),
    ),
    Client(
        "codex",
        "Codex",
        (".codex", "config.toml"),
        ("mcp_servers",),
        "https://learn.chatgpt.com/docs/extend/mcp?surface=cli",
        toml=True,
        moved_by="CODEX_HOME",
        signs=(".codex",),
        cli="codex mcp add onpar -- {command}",
    ),
    Client(
        "gemini",
        "Gemini CLI",
        (".gemini", "settings.json"),
        ("mcpServers",),
        "https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md",
        signs=(".gemini",),
        cli="gemini mcp add -s user onpar {command}",
    ),
    Client(
        "windsurf",
        "Windsurf (now Devin Desktop)",
        (".config", "devin", "mcp_config.json"),
        ("mcpServers",),
        "https://docs.devin.ai/cli/extensibility/mcp/configuration.md",
        signs=(".config/devin", ".codeium/windsurf"),
        cli="devin mcp add -s user onpar -- {command}",
        note="Versions before v3000.3 read ~/.config/devin/config.json instead.",
    ),
    Client(
        "zed",
        "Zed",
        (".config", "zed", "settings.json"),
        ("context_servers",),
        "https://zed.dev/docs/ai/mcp",
        signs=(".config/zed",),
        note="Zed's settings usually hold comments. onpar then prints the block to paste.",
    ),
    Client(
        "cline",
        "Cline",
        (".cline", "data", "settings", "cline_mcp_settings.json"),
        ("mcpServers",),
        "https://docs.cline.bot/mcp/configuring-mcp-servers",
        signs=(".cline",),
        cli="cline mcp add onpar --yes -- {command}",
        note="This is the file Cline's command line reads. In the editor, open Cline's MCP "
        "settings and paste the same entry.",
    ),
    Client(
        "continue",
        "Continue (this project)",
        (".continue", "mcpServers", "onpar.json"),
        ("mcpServers",),
        "https://docs.continue.dev/customize/deep-dives/mcp",
        project=True,
        signs=(".continue",),
    ),
    Client(
        "opencode",
        "OpenCode",
        (".config", "opencode", "opencode.json"),
        ("mcp", "servers"),
        "https://opencode.ai/docs/mcp-servers/",
        shape="list",
        extra=(("type", "local"),),
        signs=(".config/opencode",),
        cli="opencode mcp add onpar -- {command}",
        note="Version 2 of OpenCode. Version 1 put the entry directly under `mcp`.",
    ),
)

#: Asked for and not in the table, with the reason. A silent "unknown client" would send
#: someone looking for a typo.
NOT_SUPPORTED = {
    "aider": "Aider documents no MCP support. It reads instructions instead: "
    "aider --read skills/onpar/SKILL.md",
    "antigravity": "Antigravity's stdio entry is not in the documentation onpar checked, so "
    "there is nothing confirmed to write.",
}


def client(name: str) -> Client:
    """The row for `name`.

    Raises:
        ValueError: not a client in the table, with why when it is a known one.
    """
    for c in CLIENTS:
        if c.id == name:
            return c
    if name in NOT_SUPPORTED:
        raise ValueError(NOT_SUPPORTED[name])
    raise ValueError(f"unknown client {name!r}; known: {', '.join(c.id for c in CLIENTS)}")


def server_command(*, local_actions: bool = False) -> list[str]:
    """What the client should start.

    An absolute path when there is one: an app opened from the desktop does not have the
    terminal's PATH. Otherwise `uvx`, which needs nothing installed first. That includes
    onpar itself being run by `uvx`: its copy is in uv's cache, which uv empties.
    """
    found = shutil.which("onpar-mcp")
    if found and any(part.startswith("archive-v") for part in Path(found).resolve().parts):
        found = None
    command = [found] if found else ["uvx", "--from", "onpar", "onpar-mcp"]
    return command + ([ACTIONS_FLAG] if local_actions else [])


def detect(home: Path, cwd: Path) -> list[Client]:
    """The clients that have left something on this machine. Looks at names, opens nothing."""
    return [
        c
        for c in CLIENTS
        if any((cwd if c.project else home).joinpath(s).exists() for s in c.signs)
        or c.file(home, cwd).exists()
    ]


# --------------------------------------------------------------------------- #
# Working out a change
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class Change:
    """One file, before and after."""

    client: Client
    path: Path
    before: str | None
    after: str
    diff: str

    @property
    def needed(self) -> bool:
        return (self.before or "") != self.after


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    if len(out) != len(pairs):
        # Python keeps the last of two equal keys. Writing back would delete the first.
        raise ValueError("the same key appears twice in one object")
    return out


def _parse(text: str, c: Client, path: Path) -> dict[str, Any]:
    if not text.strip():
        return {}
    try:
        doc = tomllib.loads(text) if c.toml else json.loads(text, object_pairs_hook=_unique)
    except ValueError as e:
        raise Refused(
            f"{path} is not plain {'TOML' if c.toml else 'JSON'} ({e}), so onpar will not "
            f"rewrite it. Comments are the usual reason. Nothing was changed"
        ) from e
    if not isinstance(doc, dict):
        raise Refused(f"{path} does not hold an object at the top; nothing was changed")
    return doc


def _servers(doc: dict[str, Any], c: Client, path: Path, *, make: bool) -> dict[str, Any]:
    """The map of servers inside `doc`, created on the way down when `make`."""
    at: Any = doc
    for key in c.keys:
        if key not in at:
            if not make:
                return {}
            at[key] = {}
        at = at[key]
        if not isinstance(at, dict):
            raise Refused(f"{path}: `{key}` is not an object; nothing was changed")
    return at


def _prune(doc: dict[str, Any], keys: tuple[str, ...]) -> None:
    """Drop the containers that removing our entry left empty."""
    for depth in range(len(keys) - 1, -1, -1):
        parent = doc
        for key in keys[:depth]:
            parent = parent.get(key, {})
        if parent.get(keys[depth]) == {}:
            del parent[keys[depth]]


def _copy(v: Any) -> Any:
    """A deep copy of parsed JSON or TOML."""
    if isinstance(v, dict):
        return {k: _copy(x) for k, x in v.items()}
    return [_copy(x) for x in v] if isinstance(v, list) else v


def _with(doc: dict[str, Any], c: Client, path: Path, entry: Any) -> dict[str, Any]:
    """`doc` with our entry set, or removed when `entry` is None."""
    out = _copy(doc)
    servers = _servers(out, c, path, make=True)
    if entry is None:
        servers.pop(NAME, None)
        _prune(out, c.keys)
    else:
        servers[NAME] = entry
    return out


def _indent(text: str) -> int | str:
    m = re.search(r"\n([ \t]+)\S", text)
    return 2 if not m else "\t" if "\t" in m[1] else len(m[1])


#: Our own tables in a TOML file: a header of ours, to the next header of any kind.
_TOML_OURS = re.compile(
    rf"^\[mcp_servers\.{NAME}(?:\.[^\]\n]+)?\][^\n]*\n(?:(?![ \t]*\[)[^\n]*\n)*", re.M
)


def _toml_block(entry: dict[str, Any]) -> str:
    # A JSON string, or an array of them, is also a TOML one.
    lines = [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in entry.items()]
    return "\n".join([f"[mcp_servers.{NAME}]", *lines]) + "\n"


def _edit_toml(text: str, entry: Any, path: Path) -> str:
    """Replace, add or remove our table, leaving every other byte alone."""
    if text and not text.endswith("\n"):
        text += "\n"
    rest = _TOML_OURS.sub("", text)
    if entry is None:
        return rest.rstrip("\n") + "\n" if rest.strip() else ""
    if any(isinstance(v, dict) for v in entry.values()):
        # They gave our entry an `env` table. Merging into it means writing TOML that
        # onpar did not write, which is a parser this file does not need.
        raise Refused(
            f"{path} already has an onpar entry with settings of yours; nothing was changed. "
            "Edit its command by hand, or uninstall it first"
        )
    return (rest.rstrip("\n") + "\n\n" if rest.strip() else "") + _toml_block(entry)


def _masked(entry: Any) -> Any:
    """An entry safe to print: the values of its environment are somebody's secrets."""
    if not isinstance(entry, dict):
        return entry
    return {
        k: dict.fromkeys(v, "(hidden)")
        if k in ("env", "environment", "headers") and isinstance(v, dict)
        else v
        for k, v in entry.items()
    }


def _nested(c: Client, entry: Any) -> str:
    """One entry as it sits in the file."""
    if c.toml:
        return _toml_block(entry).rstrip()
    doc: Any = {NAME: entry}
    for key in reversed(c.keys):
        doc = {key: doc}
    return json.dumps(doc, indent=2, ensure_ascii=False)


def block(c: Client, command: list[str]) -> str:
    """The entry to paste, for a file onpar will not edit."""
    return _nested(c, c.entry(command))


def _diff(c: Client, old: Any, new: Any) -> str:
    """Our entry before and after. Nothing else in the file is shown."""
    a, b = (_nested(c, _masked(x)).splitlines() if x is not None else [] for x in (old, new))
    lines = list(difflib.unified_diff(a, b, lineterm="", n=0))[2:]
    return "\n".join(line for line in lines if not line.startswith("@@"))


def _check_link(c: Client, path: Path, home: Path, cwd: Path) -> None:
    """Refuse a link that leads writes out of the home directory (or the project).

    A dotfiles repo under home is the ordinary case and is followed. A cloned
    project can carry a link too, and it could point anywhere.
    """
    allowed = [home, cwd] if c.project else [home]
    # Only links below where onpar built the path from: home itself may be one.
    anchor = next((a for a in allowed if path.is_relative_to(a)), path.parent)
    link = next((p for p in (path, *path.parents) if p != anchor and p.is_symlink()), None)
    if link is None or not link.is_relative_to(anchor):
        return
    target = path.resolve()
    if not any(target.is_relative_to(a.resolve()) for a in allowed):
        where = "your home directory or this project" if c.project else "your home directory"
        raise Refused(
            f"{link} is a link to {link.resolve()}, outside {where}, so nothing was changed"
        )


def change(c: Client, home: Path, cwd: Path, command: list[str] | None) -> Change:
    """What installing (`command`) or removing (`None`) would do to `c`'s file.

    Raises:
        Refused: the file exists and cannot be parsed or is not the documented shape.
    """
    path = c.file(home, cwd)
    _check_link(c, path, home, cwd)
    # A variable can put the file anywhere. Installing writes a command an agent will run,
    # so only under home or the project (never a "project" that is the whole disk).
    if command and c.moved_by:
        roots = [a.resolve() for a in (home, cwd) if a.resolve() != a.resolve().parent]
        if not any(path.resolve().is_relative_to(a) for a in roots):
            raise Refused(
                f"{c.moved_by} puts {path} outside your home directory and this project, "
                "so nothing was changed"
            )
    try:
        before = path.read_text(encoding="utf-8") if path.exists() else None
    except (OSError, UnicodeDecodeError) as e:
        raise Refused(f"{path} could not be read ({e}); nothing was changed") from e
    text = before or ""
    doc = _parse(text, c, path)
    old = _servers(doc, c, path, make=False).get(NAME)
    new = c.entry(command) if command else None
    if new is not None and isinstance(old, dict):
        # What the person added to our entry (an eval root, a timeout) is theirs.
        new = old | new
    if old == new:
        return Change(c, path, before, text, "")

    done = _with(doc, c, path, new)
    if c.toml:
        after = _edit_toml(text, new, path)
        if tomllib.loads(after) != done:
            raise Refused(
                f"{path} writes its onpar entry in a form onpar cannot edit safely; "
                "nothing was changed"
            )
    elif not done and new is None:
        after = ""
    else:
        after = json.dumps(done, indent=_indent(text), ensure_ascii=False) + "\n"
    return Change(c, path, before, after, _diff(c, old, new))


def write(ch: Change) -> Path | None:
    """Back the file up, then replace it. Returns the backup, or None for a new file.

    Raises:
        Refused: the file changed between reading it and writing it.
    """
    path = ch.path.resolve()  # a dotfiles repo links these: write the file, not the link
    if ch.before is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, ch.after)
        path.chmod(0o600)
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup, n = path.with_name(f"{path.name}.onpar-backup-{stamp}"), 1
    while backup.exists():
        backup, n = path.with_name(f"{path.name}.onpar-backup-{stamp}-{n}"), n + 1
    if path.read_text(encoding="utf-8") != ch.before:
        raise Refused(f"{path} changed while onpar was working, so nothing was changed")
    shutil.copy2(path, backup)
    mode = path.stat().st_mode & 0o777
    if ch.after:
        atomic_write(path, ch.after)
        path.chmod(mode)
    else:
        path.unlink()
    return backup


def state(c: Client, home: Path, cwd: Path) -> dict[str, Any]:
    """Whether onpar is in `c`'s file, and whether what it starts is still there.

    `state` is `absent`, `added`, `broken` (the program it names is gone) or `unreadable`.
    Changes nothing, and returns nothing else from the file.
    """
    path = c.file(home, cwd)
    out: dict[str, Any] = {
        "client": c.id,
        "name": c.title,
        "file": tidy(path, home),
        "state": "absent",
        "command": "",
        "local_actions": False,
        "why": "",
    }
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        entry = _servers(_parse(text, c, path), c, path, make=False).get(NAME)
    except (Refused, OSError, UnicodeDecodeError) as e:
        return out | {"state": "unreadable", "why": tidy(e, home)}
    if entry is None:
        return out
    entry = entry if isinstance(entry, dict) else {}
    command, args = entry.get("command"), entry.get("args")
    argv = (
        command if isinstance(command, list) else [command, *(args if type(args) is list else [])]
    )
    if not argv or not all(isinstance(a, str) and a for a in argv):
        return out | {"state": "broken", "why": "its onpar entry names no command"}
    out |= {"command": argv[0], "local_actions": ACTIONS_FLAG in argv}
    # An app opened from the desktop has a short PATH, so look where installers put things.
    usual = [home / ".local/bin", home / ".cargo/bin", "/opt/homebrew/bin", "/usr/local/bin"]
    near = os.pathsep.join([os.environ.get("PATH", os.defpath), *map(str, usual)])
    if shutil.which(argv[0], path=near) is None:
        return out | {"state": "broken", "why": f"{tidy(argv[0], home)} is not on this machine"}
    return out | {"state": "added"}


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #


def tidy(value: object, home: Path) -> str:
    """`value` with the home directory shortened to `~`."""
    return str(value).replace(str(home), "~")


def own_command(c: Client, command: list[str]) -> str:
    """The client's own way to add it, or an empty string."""
    entry = json.dumps({"name": NAME} | c.entry(command))
    return c.cli.replace("{command}", shlex.join(command)).replace("{json}", shlex.quote(entry))


def run(
    action: str,
    name: str | None,
    *,
    print_only: bool = False,
    local_actions: bool = False,
    home: Path | None = None,
    cwd: Path | None = None,
    say: Callable[[str], None] = print,
) -> int:
    """`onpar mcp install|uninstall`. Returns 0, or 1 when a file was refused or none found.

    Raises:
        ValueError: `name` is not a client this knows.
    """
    home, cwd = home or Path.home(), cwd or Path.cwd()
    command = server_command(local_actions=local_actions) if action == "install" else None
    chosen = [client(name)] if name else detect(home, cwd)
    writing = bool(name) and not print_only

    say("")
    if not chosen:
        say("  No coding agent onpar knows was found here. Name one with --client:")
        say(f"  {', '.join(c.id for c in CLIENTS)}\n")
        return 1
    code = 0
    for c in chosen:
        say(f"  {c.title}  (--client {c.id})")
        try:
            ch = change(c, home, cwd, command)
            if not ch.needed:
                state = "already installed" if command else "not installed"
                say(f"    {tidy(ch.path, home)}\n    {state}; nothing to do\n")
                continue
            say(f"    {tidy(ch.path, home)}{'' if ch.before is not None else '  (new file)'}")
            for line in ch.diff.splitlines():
                say(f"      {line}")  # exact: a "~" in one of these files is not expanded
            if writing:
                backup = write(ch)
                say(f"    written{f'; the old file is {tidy(backup, home)}' if backup else ''}")
        except Refused as e:
            say(f"    not changed: {tidy(e, home)}.")
            if command:
                say("    To do it yourself, add this:\n")
                for line in block(c, command).splitlines():
                    say(f"      {line}")
            say("")
            code = 1
            continue
        if command and c.cli:
            say(f"    its own command: {own_command(c, command)}")
        if c.note:
            say(f"    note: {c.note}")
        if command and writing:
            say(f'    now ask it: "{SAY}"')
        say("")
    if not writing:
        verb = "add" if command else "remove"
        say(f"  Nothing was written. To {verb} it: onpar mcp {action} --client NAME\n")
    return code


def demo() -> None:
    """Install, install again, remove: the file ends as it began. Uses a temporary home."""
    import tempfile

    assert len({c.id for c in CLIENTS}) == len(CLIENTS)
    command = ["/opt/onpar mcp/onpar-mcp"]
    for c in CLIENTS:
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            path = c.file(home, home)
            assert home in path.parents, f"{c.id} left the temporary home: {path}"
            path.parent.mkdir(parents=True, exist_ok=True)
            theirs = (
                '# mine\nmodel = "x"\n\n[mcp_servers.other]\ncommand = "y"\n'
                if c.toml
                else json.dumps({"keep": [1, "é"]}, indent=2, ensure_ascii=False) + "\n"
            )
            path.write_text(theirs, encoding="utf-8")
            first = change(c, home, home, command)
            assert state(c, home, home)["state"] == "absent"
            assert first.needed and write(first), c.id
            assert state(c, home, home)["state"] == "broken", "that program is not here"
            assert not change(c, home, home, command).needed, f"{c.id}: not idempotent"
            write(change(c, home, home, None))
            assert path.read_text(encoding="utf-8") == theirs, c.id

            path.write_text("[broken" if c.toml else "{// a comment\n}", encoding="utf-8")
            try:
                change(c, home, home, command)
                raise AssertionError(f"{c.id}: edited a file it could not parse")
            except Refused as e:
                assert "nothing was changed" in str(e).lower()
    print(f"clients: {len(CLIENTS)} clients, each installed, repeated and removed")
    print("ok")


if __name__ == "__main__":
    demo()
