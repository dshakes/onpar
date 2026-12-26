# Use onpar from your coding agent

<!-- Made by tools/agent_docs.py from the code. Edit that, not this. -->

Any coding agent can drive onpar, whichever company made it. There are two parts, and
either works alone. The **tools** let the agent size, plan, scan and prove. The
**skills** tell it when to, and what never to do.

## Add the tools

See which agents are on this machine, look at the change, then make it:

```bash
onpar mcp                                        # the agents onpar knows
onpar mcp install --client cursor --print        # show the change, write nothing
onpar mcp install --client cursor                # make it
onpar mcp uninstall --client cursor              # take it out again
```

Without `--client` nothing is written. The file is backed up beside itself first, your
other servers are left alone, and a file onpar cannot parse is not touched. Running it
twice changes nothing.

The app shows the same change with a button, on its Home page. `onpar` offers it after a
plan ([recording](../_runs/start-agent.txt)). `onpar doctor` says which agents have onpar
and whether it still works ([recording](../_runs/doctor-agents.txt)).

Then tell your agent: *“Use onpar to plan a model for this machine.”* It calls
`onpar_next`, which gives it one step at a time: a plan, the size, a start if you allow
it, a measured speed, the cost, and how to prove it on your own requests. Here are
[three real runs](../_runs/agent-onboarding.txt). In a client that lists MCP prompts, pick
`get-started`.

## What the agent can and cannot do

By default every tool reads or plans. Add `--allow-local-actions` to the install
command if you want the agent to be able to start and stop a model on this machine.
Even then, each start has to repeat the exact model and download size, which the agent
gets by looking it up and is told to show you first.

No tool moves production traffic, with or without that flag.

What a tool returns goes to your agent, and so to the company that runs its model. That
includes prompts from an eval set or a capture log. If those may not leave, use the
command line, or an agent running on a local model.

Set `ONPAR_EVAL_ROOT` to a folder that holds only eval sets and receipts. It is the
folder the agent's tools may read from, and without it that is wherever the server was
started, which can be a whole project or your home directory.

## Agent by agent

`uvx` runs onpar without installing it. If `onpar-mcp` is on your PATH, `onpar mcp
install` writes its full path instead. File locations were read from each project's
documentation on 2026-12-25. The writer is tested in temporary folders. The
server was driven by the MCP Inspector ([transcript](../_runs/mcp-inspector.txt)) and by a
script that calls every tool ([transcript](../_runs/mcp-session.txt)). Six of the agents
below have called it from the inside, once each: Claude Code, Gemini CLI, Codex, OpenCode,
Copilot CLI and Continue ([recording](../_runs/agents-live.txt)). The desktop apps have not. Claude Code lists the entry onpar wrote, and stopped there at its own
question about trusting the folder.

### Claude Code

```bash
onpar mcp install --client claude-code
```

Or with its own command:

```bash
claude mcp add --scope user onpar -- uvx --from onpar onpar-mcp
```

Or by hand, in `~/.claude.json`:

```json
{
  "mcpServers": {
    "onpar": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

Claude Code rewrites this file while it runs; close it first, or use its command.

From [its documentation](https://code.claude.com/docs/en/mcp).

### Claude Desktop

```bash
onpar mcp install --client claude-desktop
```

Or by hand, in `~/.config/Claude/claude_desktop_config.json` (on a Mac, `~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "onpar": {
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

Restart Claude Desktop afterwards.

From [its documentation](https://modelcontextprotocol.io/docs/develop/connect-local-servers).

### Cursor

```bash
onpar mcp install --client cursor
```

Or by hand, in `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "onpar": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

From [its documentation](https://docs.grok.com/build/agents-window/mcp).

### VS Code (this project)

```bash
onpar mcp install --client vscode
```

Or with its own command:

```bash
code --add-mcp '{"name": "onpar", "type": "stdio", "command": "uvx", "args": ["--from", "onpar", "onpar-mcp"]}'
```

Or by hand, in `./.vscode/mcp.json`:

```json
{
  "servers": {
    "onpar": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

From [its documentation](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration).

### GitHub Copilot

```bash
onpar mcp install --client copilot
```

Or by hand, in `~/.copilot/mcp-config.json`:

```json
{
  "mcpServers": {
    "onpar": {
      "type": "stdio",
      "tools": [
        "*"
      ],
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

From [its documentation](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration).

### Codex

```bash
onpar mcp install --client codex
```

Or with its own command:

```bash
codex mcp add onpar -- uvx --from onpar onpar-mcp
```

Or by hand, in `~/.codex/config.toml`:

```toml
[mcp_servers.onpar]
command = "uvx"
args = ["--from", "onpar", "onpar-mcp"]
```

From [its documentation](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).

### Gemini CLI

```bash
onpar mcp install --client gemini
```

Or with its own command:

```bash
gemini mcp add -s user onpar uvx --from onpar onpar-mcp
```

Or by hand, in `~/.gemini/settings.json`:

```json
{
  "mcpServers": {
    "onpar": {
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

From [its documentation](https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md).

### Windsurf (now Devin Desktop)

```bash
onpar mcp install --client windsurf
```

Or with its own command:

```bash
devin mcp add -s user onpar -- uvx --from onpar onpar-mcp
```

Or by hand, in `~/.config/devin/mcp_config.json`:

```json
{
  "mcpServers": {
    "onpar": {
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

Versions before v3000.3 read ~/.config/devin/config.json instead.

From [its documentation](https://docs.devin.ai/cli/extensibility/mcp/configuration.md).

### Zed

```bash
onpar mcp install --client zed
```

Or by hand, in `~/.config/zed/settings.json`:

```json
{
  "context_servers": {
    "onpar": {
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

Zed's settings usually hold comments. onpar then prints the block to paste.

From [its documentation](https://zed.dev/docs/ai/mcp).

### Cline

```bash
onpar mcp install --client cline
```

Or with its own command:

```bash
cline mcp add onpar --yes -- uvx --from onpar onpar-mcp
```

Or by hand, in `~/.cline/data/settings/cline_mcp_settings.json`:

```json
{
  "mcpServers": {
    "onpar": {
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

This is the file Cline's command line reads. In the editor, open Cline's MCP settings and paste the same entry.

From [its documentation](https://docs.cline.bot/mcp/configuring-mcp-servers).

### Continue (this project)

```bash
onpar mcp install --client continue
```

Or by hand, in `./.continue/mcpServers/onpar.json`:

```json
{
  "mcpServers": {
    "onpar": {
      "command": "uvx",
      "args": [
        "--from",
        "onpar",
        "onpar-mcp"
      ]
    }
  }
}
```

From [its documentation](https://docs.continue.dev/customize/deep-dives/mcp).

### OpenCode

```bash
onpar mcp install --client opencode
```

Or with its own command:

```bash
opencode mcp add onpar -- uvx --from onpar onpar-mcp
```

Or by hand, in `~/.config/opencode/opencode.json`:

```json
{
  "mcp": {
    "servers": {
      "onpar": {
        "type": "local",
        "command": [
          "uvx",
          "--from",
          "onpar",
          "onpar-mcp"
        ]
      }
    }
  }
}
```

Version 2 of OpenCode. Version 1 put the entry directly under `mcp`.

From [its documentation](https://opencode.ai/docs/mcp-servers/).

### Not set up by onpar

- Aider documents no MCP support. It reads instructions instead: aider --read skills/onpar/SKILL.md
- Antigravity's stdio entry is not in the documentation onpar checked, so there is nothing confirmed to write.

## Add the skills

`skills/onpar` says how to answer "what can I run" and "is it good enough".
`skills/onpar-migrate` takes a codebase off a closed model: find the calls, prove a
replacement, prepare a diff, stop. Copy both folders from
[the repository](https://github.com/dshakes/onpar/tree/main/skills) to where your agent
looks:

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

Some agents take rule files instead. These hold the same text:

| Agent | Copy | To |
|---|---|---|
| Cursor | `integrations/cursor/` | `.cursor/rules/` |
| GitHub Copilot | `integrations/copilot/` | `.github/instructions/` |
| Windsurf (Devin) | `integrations/windsurf/` | `.devin/rules/` |
| Cline | `integrations/cline/` | `.clinerules/` |
| Continue | `integrations/continue/` | `.continue/rules/` |

For an agent that reads `AGENTS.md`, paste in `integrations/agents-md/AGENTS.md`.

## Try it

Ask your agent:

- "What can this machine run for a support chatbot with 20 people?"
- "Find every call to a paid model in this repository."
- "Does receipt.json still hold?"

The second question runs `onpar scan`. Here it is on a small test project:

<!-- run: scan -->

An agent that reads the web can start from
[llms.txt](https://dshakes.github.io/onpar/llms.txt), or take every page at once from
[llms-full.txt](https://dshakes.github.io/onpar/llms-full.txt).

Next: [what an agent may call](10-mcp.md), written for the agent itself.
