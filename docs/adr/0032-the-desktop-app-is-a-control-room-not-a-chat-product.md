# ADR-0032 — The desktop app is a control room, not a chat product

**Status:** accepted · 2026-12-25. [ADR-0035](0035-the-app-may-add-onpar-to-a-coding-agent-on-one-press.md) adds one
thing the page may write: a coding agent's settings, on one press.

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
5. Every action is one a person could type, and the exact command is on screen, or one press away in plain words.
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
- If the app is killed with SIGKILL, a watcher process stops its engine (POSIX). Not if the
  watcher is killed with it, as when a whole process tree or cgroup is.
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
  refused to call them measurements. Also not verified: a person
  using a screen reader, Safari itself, Linux and Windows, an interrupted download
  that resumes, a sharded download, and vLLM or SGLang under the app.

## How it looks and behaves

The page is plain HTML, CSS and one script, under the same policy as before.

- **The bar proposes, the person presses.** A goal becomes a list of steps beside
  the screen. Each shows its state, its command and what came of it, and one
  button runs the next. Cmd+K or Ctrl+K goes to the bar. A download still asks
  for a yes of its own.
- **Every figure says what kind it is:** estimate, measured, rated or unknown.
  A timing onpar refuses to vouch for is labelled "not a measurement" on every
  screen that shows it.
- **Colours are tokens** in `workbench.css`, each with its light and dark value
  side by side. The switch in the corner is kept in memory only.
- **A model that needs more than this machine has stays in the list**, with what
  it is short by. "Fits with a change" means it fits at 8k tokens and one request.
- **Home asks what you want to build, and the agents answer** (amended 2026-12-25).
  A choice or a sentence goes to `POST /api/agents`, which streams the four agents of
  ADR-0024 as each starts and ends. It has the rules `/api/chat` has: token, Host,
  Origin, JSON, size limit. It plans; it starts nothing. The page plays the lines
  slower than they arrived and says so, with the true time. Free text no longer opens
  the one-question conversation in the page; `/api/build` stays for programs.
- **Show the working** is a button beside the plan (amended 2026-12-25). It adds each
  agent's own figures and the arithmetic under the plain words. It replaces a Plain /
  Technical switch in the corner of every screen, which changed no words at all on six of
  the eight. The choice is kept in `~/.onpar/app/settings.json` by `POST /api/wording`,
  and is the one preference on disk. The command behind a button is folded, one press away.
- **A colour has one meaning**: green is open, fits or measured; violet is the closed,
  paid model; amber is an estimate or not proven; red is refused. The computer's
  own light or dark setting applies until the switch in the corner is pressed.
- `/api/explain` takes the precision and engine too, and returns the memory parts
  as fields, so the page never explains q8 beside a q4 start.

`tests/test_app_design.py` checks the icons, labels, theme tokens and contrast by
reading the shipped files. On 2026-12-25 headless Chrome drove every screen, light
and dark, at 1100x700, 1440x900 and 1600x1000 with no sideways scroll. At 1100 and
1600 wide it also found no text under 4.5:1 and no target under 32 px. On an M4 Max a plan ran end to end on Llama 3.1 8B
at q4 under MLX: started, measured at 90.0 tokens a second against 86.6 predicted,
and answered one prompt ([pictures](../assets/app/)).

A WebKit view (WKWebView on macOS, a small test host rather than the `onpar desktop`
window) drew Home, a plan, Explore with its sheet, Deploy and the theme switch. It
showed that WebKit ignores the height of a native select, so the page draws its own.

Later the same day the page ran inside the built `onpar desktop` window: a plan, a
model started from it, and both themes. Scripts also drove it in WebKit, Firefox and
Chromium ([results](../browser-accessibility.md)). Not verified: a person using a
screen reader, Windows and Linux. The colours use `light-dark()` (Safari 17.5,
Chrome 123, Firefox 120); an older browser gets them from a short script.

## The window

On macOS `onpar desktop` compiles `src/onpar/shell.swift` into the `.app` with
the `swiftc` the Xcode command-line tools install: about a hundred lines that
start `onpar ui --app`, show the loopback address it prints, refuse to navigate
anywhere else, and close the server's stdin on quit. Without `swiftc` the
bundle opens the same page in the browser, as before. Nothing is downloaded and
nothing unsigned is shipped. Checked on 2026-12-25 on an M4 Max: the window
opened, the server started as its child, and quitting stopped both. With a 30 B model
running, ending the window's process stopped the server and the engine within a second.

Not verified: Intel Macs, a notarised build for people without `swiftc`, and
Windows or Linux, which still get the browser.

## References

- [ADR-0008](0008-build-from-scratch.md), [ADR-0015](0015-in-the-path-only-while-migrating.md), [ADR-0026](0026-an-authenticated-job-api-with-no-open-mode.md)
- `src/onpar/app.py`, `src/onpar/ui.py`, `src/onpar/workbench.html`, `src/onpar/workbench.js`
