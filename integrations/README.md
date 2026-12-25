<!-- Made by tools/agent_files.py. -->

# onpar in your coding agent

Two skills, one source. `onpar` answers what runs here and whether it is good enough.
`onpar-migrate` takes a codebase off a closed model, with proof, and stops at a diff.

## Agents that load skills

Copy both folders in `skills/` to the place your agent looks.

| Agent | Put them in | |
|---|---|---|
| Claude Code | `.claude/skills/` | [documentation](https://code.claude.com/docs/en/skills) |
| Codex | `.agents/skills/` | [documentation](https://learn.chatgpt.com/docs/build-skills) |
| Gemini CLI | `.agents/skills/` | [documentation](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/skills.md) |
| Zed | `.agents/skills/` | [documentation](https://zed.dev/docs/ai/skills) |
| Cursor | `.cursor/skills/` | [documentation](https://docs.grok.com/build/agents-window/skills) |
| GitHub Copilot, VS Code | `.github/skills/` | [documentation](https://docs.github.com/en/copilot/concepts/customizations/agent-skills) |
| Windsurf (Devin) | `.agents/skills/` | [documentation](https://docs.devin.ai/cli/extensibility/skills/overview.md) |
| Cline | `.cline/skills/` | [documentation](https://docs.cline.bot/customization/skills) |
| OpenCode | `.agents/skills/` | [documentation](https://opencode.ai/docs/skills) |

## Agents that take rule files

Same text, with the front matter that agent reads. Use one or the other, not both.

| Agent | Copy | To |
|---|---|---|
| Cursor | `integrations/cursor/*.mdc` | `.cursor/rules/` |
| GitHub Copilot | `integrations/copilot/*.instructions.md` | `.github/instructions/` |
| Windsurf (Devin) | `integrations/windsurf/*.md` | `.devin/rules/` |
| Cline | `integrations/cline/*.md` | `.clinerules/` |
| Continue | `integrations/continue/*.md` | `.continue/rules/` |

Aider has neither: see `integrations/aider/aider.conf.yml`. Any agent that reads
`AGENTS.md` can take `integrations/agents-md/AGENTS.md`.

## The tools

The skills say what to do; the MCP server does it. `onpar mcp` lists the agents it can
set up, and `onpar mcp install --client NAME --print` shows the change first.

File locations were read from each project's documentation on 2026-12-25. None of them
has been tried inside the agent itself.
