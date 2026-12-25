#!/usr/bin/env python3
"""Write the files other coding agents read, from the two skills.

`skills/*/SKILL.md` is the only place the text is written. Agents that load skills get
those folders as they are (`.claude/skills` and `.agents/skills` here are links to them).
Agents that only take rule files get the same text under their own front matter, in
`integrations/`. `tests/test_agent_files.py` fails when the two are out of step.

    python3 tools/agent_files.py            # write
    python3 tools/agent_files.py --check    # exit 1 if anything would change
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("onpar", "onpar-migrate")
CHECKED = "2026-12-25"

#: Agents that load a skill folder: (agent, where it goes in a repo, documentation).
FOLDERS = (
    ("Claude Code", ".claude/skills/", "https://code.claude.com/docs/en/skills"),
    ("Codex", ".agents/skills/", "https://learn.chatgpt.com/docs/build-skills"),
    (
        "Gemini CLI",
        ".agents/skills/",
        "https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/skills.md",
    ),
    ("Zed", ".agents/skills/", "https://zed.dev/docs/ai/skills"),
    ("Cursor", ".cursor/skills/", "https://docs.grok.com/build/agents-window/skills"),
    (
        "GitHub Copilot, VS Code",
        ".github/skills/",
        "https://docs.github.com/en/copilot/concepts/customizations/agent-skills",
    ),
    (
        "Windsurf (Devin)",
        ".agents/skills/",
        "https://docs.devin.ai/cli/extensibility/skills/overview.md",
    ),
    ("Cline", ".cline/skills/", "https://docs.cline.bot/customization/skills"),
    ("OpenCode", ".agents/skills/", "https://opencode.ai/docs/skills"),
)

#: Agents that take a rule file: (folder here, agent, where it goes, file suffix, front matter).
RULES = (
    ("cursor", "Cursor", ".cursor/rules/", ".mdc", {"description": True, "alwaysApply": False}),
    (
        "copilot",
        "GitHub Copilot",
        ".github/instructions/",
        ".instructions.md",
        {"applyTo": "**"},
    ),
    (
        "windsurf",
        "Windsurf (Devin)",
        ".devin/rules/",
        ".md",
        {"trigger": "model_decision", "description": True},
    ),
    ("cline", "Cline", ".clinerules/", ".md", {}),
    (
        "continue",
        "Continue",
        ".continue/rules/",
        ".md",
        {"name": "NAME", "description": True, "alwaysApply": False},
    ),
)
MADE = "Made from skills/{name}/SKILL.md by tools/agent_files.py. Edit that file, not this one."


def parse(name: str) -> tuple[str, str]:
    """(description on one line, body) of one skill."""
    text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    m = re.fullmatch(r"---\nname: (\S+)\ndescription: >-\n((?:  .*\n)+)---\n\n(.*)", text, re.S)
    if not m or m[1] != name:
        raise SystemExit(f"skills/{name}/SKILL.md: front matter is not name, then description")
    description = " ".join(m[2].split())
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or not 0 < len(description) <= 1024:
        raise SystemExit(f"skills/{name}: outside the limits at agentskills.io/specification")
    return description, m[3]


def files() -> dict[str, str]:
    """Path under the repository -> contents, for everything this writes."""
    out: dict[str, str] = {}
    for name in SKILLS:
        description, body = parse(name)
        for folder, _, _, suffix, front in RULES:
            rows = [
                f"{k}: {json.dumps(description if v is True else name if v == 'NAME' else v)}"
                for k, v in front.items()
            ]
            head = "---\n" + "\n".join(rows) + "\n---\n\n" if rows else ""
            made = f"<!-- {MADE.format(name=name)} -->\n\n"
            out[f"integrations/{folder}/{name}{suffix}"] = head + made + body
    out["integrations/aider/aider.conf.yml"] = (
        "# Made by tools/agent_files.py. Add this to .aider.conf.yml in your repository, with\n"
        "# the skills folder copied to .agents/skills/.\n"
        "read:\n" + "".join(f"  - .agents/skills/{n}/SKILL.md\n" for n in SKILLS)
    )
    out["integrations/agents-md/AGENTS.md"] = _agents_md()
    out["integrations/README.md"] = _readme()
    return out


def _agents_md() -> str:
    return (
        "<!-- Made by tools/agent_files.py. Paste into your repository's AGENTS.md. -->\n\n"
        "## Local models\n\n"
        "Use `onpar` for any question about which open model runs on a machine, what it\n"
        "costs beside a paid API, or whether it can replace one. Do not answer from memory.\n\n"
        '- `onpar crew "GOAL"` plans from plain words; `onpar fit` lists what runs here.\n'
        "- `onpar scan .` finds the calls to paid model APIs in this repository.\n"
        "- Exit 1 means the answer is no or something outside failed. Exit 2 means the\n"
        "  command was wrong: fix it, do not repeat it.\n"
        "- Speeds are estimates and `?` is unknown. Say so.\n"
        "- Never move production traffic, start a download, or call a paid API unasked.\n\n"
        "The full procedures are in `.agents/skills/onpar/SKILL.md` and\n"
        "`.agents/skills/onpar-migrate/SKILL.md`, if they are in this repository.\n"
    )


def _readme() -> str:
    rows = "".join(f"| {a} | `{at}` | [documentation]({doc}) |\n" for a, at, doc in FOLDERS)
    rules = "".join(
        f"| {agent} | `integrations/{folder}/*{suffix}` | `{at}` |\n"
        for folder, agent, at, suffix, _ in RULES
    )
    return (
        "<!-- Made by tools/agent_files.py. -->\n\n"
        "# onpar in your coding agent\n\n"
        "Two skills, one source. `onpar` answers what runs here and whether it is good enough.\n"
        "`onpar-migrate` takes a codebase off a closed model, with proof, and stops at a diff.\n\n"
        "## Agents that load skills\n\n"
        "Copy both folders in `skills/` to the place your agent looks.\n\n"
        "| Agent | Put them in | |\n|---|---|---|\n" + rows + "\n"
        "## Agents that take rule files\n\n"
        "Same text, with the front matter that agent reads. Use one or the other, not both.\n\n"
        "| Agent | Copy | To |\n|---|---|---|\n" + rules + "\n"
        "Aider has neither: see `integrations/aider/aider.conf.yml`. Any agent that reads\n"
        "`AGENTS.md` can take `integrations/agents-md/AGENTS.md`.\n\n"
        "## The tools\n\n"
        "The skills say what to do; the MCP server does it. `onpar mcp` lists the agents it can\n"
        "set up, and `onpar mcp install --client NAME --print` shows the change first.\n\n"
        f"File locations were read from each project's documentation on {CHECKED}. None of them\n"
        "has been tried inside the agent itself.\n"
    )


def main(argv: list[str]) -> int:
    stale = []
    want = files()
    for rel, text in want.items():
        path = ROOT / rel
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            continue
        stale.append(rel)
        if "--check" not in argv:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    here = {
        p.relative_to(ROOT).as_posix() for p in (ROOT / "integrations").rglob("*") if p.is_file()
    }
    extra = sorted(here - set(want))
    if extra:
        print("not made by this script: " + ", ".join(extra))
    if "--check" in argv:
        print("\n".join(f"out of step: {s}" for s in stale) or "agent files are in step")
        return 1 if stale or extra else 0
    print(f"{len(want)} files, {len(stale)} written")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
