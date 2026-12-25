# ADR-0032 — The desktop app is a control room, not a chat product

**Status:** accepted · 2026-12-25

## Context

onpar could already pick a model for a machine, start it, measure it and prove
it. All of that lived in a terminal. `onpar ui` was a page that could only read:
fit, plan and crew. To run the model it had just recommended, a person copied a
command and left.

Invariant 1 said "never build a chat UI". Read strictly, that also forbids the
one thing everybody does after starting a model, which is to send it a prompt
and see whether it answers. The rule was written to keep onpar out of a market
with good incumbents, and that reason still holds.

A page that can start processes and download gigabytes is a different risk from
a page that reads. Any site open in the same browser can send requests to a port
on this computer.

## Decision

**1. onpar ships a desktop app.** Its screens are the five verbs plus proof:
Explore, Download, Deploy, Optimize, Use and Prove. Home, Cost and a bar that
turns a sentence into steps sit around them.

**2. Invariant 1 is amended, not dropped.** There is still no chat product: no
personas, no conversation sync, no plugins, no RAG, no hosted inference. The app
has a **test bench**. It sends a prompt to the model this machine serves and
shows the reply with its measured time to first token and tokens per second.
History stays in memory and is gone on close.

**3. The app is the existing local server plus a native window.** There is no
second implementation of any logic. Every screen calls the functions the CLI
calls, and shows the command that does the same thing in a terminal.

The window starts `onpar ui --app [--port N]`. That prints one JSON line,
`{"url": "http://127.0.0.1:<port>/#token=<token>", "port": <port>}`, and serves
until its stdin closes or it gets SIGTERM. Then it stops every engine it started,
and only those. Without `--app`, `onpar ui` opens the same page in a browser
under the same rules.

**4. Six security rules.**

1. Bind 127.0.0.1 only. Every `/api/*` request carries a random token made at
   launch, as `Authorization: Bearer`, compared in constant time. The token is
   never in a query string. The page gets it in the URL fragment and keeps it in
   memory only.
2. Refuse any `Host` but `127.0.0.1:<port>` and `localhost:<port>`. Refuse a
   state change whose `Origin` is present and not the server's own. State
   changes are POST only and JSON only.
3. Model output, model, repo and file names, and captured prompts are rendered
   as text, never as HTML. A strict content policy, `frame-ancestors 'none'` and
   `nosniff` back that up.
4. Downloads come only from the Hugging Face host the resolver uses, into its
   cache folder, with the path confined. Size and free disk are shown first, and
   nothing starts until the person confirms.
5. Every action is one a person could type, and the exact command is on screen.
   Nothing runs that the CLI would refuse.
6. No telemetry, and no traffic leaves except what the person starts. A panel
   shows the bound address, that a token is required, and a list, kept in memory,
   of outside requests.

**5. No downloader.** Engines download on first start, and a second one would
need its own resume, checksum and cache rules. Download shows what the engine
will fetch, then the engine's real progress, read from the files on disk.

**6. The bar is a fixed table of sentences, not a model.** It returns steps with
commands, and each step waits for a press. A sentence it does not know goes to
the build conversation.

## Consequences

- `onpar ui --host 0.0.0.0` is refused with exit 2. It used to widen the bind.
- A page opened or reloaded without its token cannot do anything, and says so.
  A native window must reload the full address.
- **The model's own address has no key.** `mlx_lm.server` and `llama-server`
  answer any local process and allow any web origin. While a model runs, a web
  page that finds its port can use it. The panel says this. onpar's own server
  is not affected.
- The list of outside requests covers what onpar sends and the downloads it asks
  an engine for. It cannot see what an engine process sends by itself.
- One model runs at a time, because each is sized for the whole machine.
- If the app is killed with SIGKILL it cannot stop its engine.
- The app moves no traffic. Prove reads receipts, migration state and the
  gateway's health; the cutover stays in the CLI, behind shadow mode.
- Engine output is held in memory and not logged to disk, because engines can
  print prompts.

## Verification

- `tests/test_app_security.py` checks the rules against a running server: every
  API path without a token and with a wrong one, foreign hosts and origins, GET
  on every action, non-JSON and oversized bodies, path escapes, and page source
  that could render HTML.
- `tests/test_app_engine.py` runs deploy, measure, try, keep, undo, chat and
  shutdown against a fake engine, including stdin closing while a model loads.
- On an M4 Max on 2026-12-25 the loop ran with curl on Llama 3.1 8B at q4 under
  MLX: refused without the token, sized, started, measured, one prompt, stopped.
  Closing stdin with an engine running ended both, with exit code 0
  ([recording](../guide/_runs/app-2026-12-25.txt)).
- On the same day headless Chrome drove the page at 1100x700, light and dark. An
  unconfirmed download was refused; a confirmed one of 4.9 GB ran through
  llama.cpp with progress on screen; a suggested change was tried, undone, tried
  again and kept.
- **Not verified:** any speed from those runs. The machine was busy and onpar
  refused to call them measurements. Also not verified: the native window,
  Safari and WebKit, a screen reader, Linux and Windows, an interrupted download
  that resumes, a sharded download, and vLLM or SGLang under the app.

## The window

On macOS `onpar desktop` compiles `src/onpar/shell.swift` into the `.app` with
the `swiftc` the Xcode command-line tools install: about a hundred lines that
start `onpar ui --app`, show the loopback address it prints, refuse to navigate
anywhere else, and close the server's stdin on quit. Without `swiftc` the
bundle opens the same page in the browser, as before. Nothing is downloaded and
nothing unsigned is shipped. Checked on 2026-12-25 on an M4 Max: the window
opened, the server started as its child, and quitting stopped both.

Not verified: Intel Macs, a notarised build for people without `swiftc`, and
Windows or Linux, which still get the browser.

## References

- [ADR-0008](0008-build-from-scratch.md), [ADR-0015](0015-in-the-path-only-while-migrating.md), [ADR-0026](0026-an-authenticated-job-api-with-no-open-mode.md)
- `src/onpar/app.py`, `src/onpar/ui.py`, `src/onpar/workbench.html`, `src/onpar/workbench.js`
