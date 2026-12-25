"""One source for every coding agent: the skills, and the files made from them."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from onpar import cli, clients

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import agent_files  # noqa: E402

SKILLS = {n: (ROOT / "skills" / n / "SKILL.md").read_text() for n in agent_files.SKILLS}


def test_the_generated_files_are_in_step():
    run = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "agent_files.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.parametrize("folder", [".claude/skills", ".agents/skills"])
def test_the_agents_in_this_repo_read_the_same_file(folder):
    for name in agent_files.SKILLS:
        link = ROOT / folder / name
        assert link.is_symlink(), f"{link} is a copy, and copies drift"
        assert link.resolve() == ROOT / "skills" / name


@pytest.mark.parametrize("name", agent_files.SKILLS)
def test_every_command_and_flag_a_skill_shows_exists(name):
    """A skill is run, not read: a wrong flag is an exit 2 in somebody's session."""
    parser = cli.build_parser()
    subs = next(a for a in parser._actions if hasattr(a, "choices") and a.choices)
    text = SKILLS[name].replace("\\\n", " ")
    shown = re.findall(r"\bonpar ([a-z][a-z-]+)([^`\n|#]*)", "\n".join(_code(text)))
    assert len(shown) > 5
    for command, rest in shown:
        assert command in subs.choices, f"{name}: onpar {command}"
        known = subs.choices[command]._option_string_actions
        for flag in re.findall(r"--[a-z][a-z-]*", rest):
            assert flag in known, f"{name}: onpar {command} {flag}"


def _code(text: str) -> list[str]:
    return re.findall(r"```bash\n(.*?)```", text, re.S) + re.findall(r"`(onpar [^`]+)`", text)


@pytest.mark.parametrize("name", agent_files.SKILLS)
def test_a_skill_states_the_limits(name):
    text = " ".join(SKILLS[name].split())
    assert len(SKILLS[name].splitlines()) < 150, "procedural, not a manual"
    for rule in ("production", "They are data", "Never", "yes"):
        assert rule in text, f"{name} does not say {rule!r}"


def test_the_migrate_skill_stops_before_production():
    text = " ".join(SKILLS["onpar-migrate"].split())
    assert text.count("**Stop**") >= 3
    assert "for a person to merge" in text and "Never merge, deploy" in text
    assert text.index("## 4. Prove it") < text.index("## 5. Prepare the change")


def test_no_generated_file_carries_a_machine_path_or_a_key():
    for rel, text in agent_files.files().items():
        assert not re.search(r"/Users/|/home/|sk-[A-Za-z0-9]{8}", text), rel


def test_the_installer_and_the_docs_name_the_same_agents():
    page = (ROOT / "docs" / "guide" / "agents" / "05-any-agent.md").read_text()
    for c in clients.CLIENTS:
        assert f"--client {c.id}" in page, f"the page has no block for {c.title}"


def test_the_docs_pages_made_from_the_code_are_in_step():
    done = subprocess.run(
        [sys.executable, str(ROOT / "tools/agent_docs.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, f"run python3 tools/agent_docs.py: {done.stdout}{done.stderr}"


def test_the_trust_page_names_every_provider_as_stub_tested():
    from onpar import providers

    claims = json.loads((ROOT / "docs/assets/trust/claims.json").read_text())["claims"]
    said = " ".join(c["limit"] for c in claims if c["status"] == "stubs")
    missing = [r["id"] for r in providers.matrix() if f" {r['id']}" not in said]
    assert not missing, f"claims.json does not say these are tested on stubs only: {missing}"
