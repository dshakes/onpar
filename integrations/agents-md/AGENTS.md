<!-- Made by tools/agent_files.py. Paste into your repository's AGENTS.md. -->

## Local models

Use `onpar` for any question about which open model runs on a machine, what it
costs beside a paid API, or whether it can replace one. Do not answer from memory.

- `onpar crew "GOAL"` plans from plain words; `onpar fit` lists what runs here.
- `onpar scan .` finds the calls to paid model APIs in this repository.
- Exit 1 means the answer is no or something outside failed. Exit 2 means the
  command was wrong: fix it, do not repeat it.
- Speeds are estimates and `?` is unknown. Say so.
- Never move production traffic, start a download, or call a paid API unasked.

The full procedures are in `.agents/skills/onpar/SKILL.md` and
`.agents/skills/onpar-migrate/SKILL.md`, if they are in this repository.
