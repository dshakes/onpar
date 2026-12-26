# Start with `onpar`

```bash
uvx --from onpar onpar
```

That is the whole first step. It needs Python 3.11 or newer and nothing else. The
`--from onpar` is not optional: the package and the command share a name, and
`uvx` needs to be told which is which.

onpar says what your computer is, asks what you want to build, and four agents
plan it while you watch:

1. **Profiler** works out what your sentence asks for.
2. **Scout** checks every model against this computer.
3. **Tuner** chooses how to run it.
4. **Critic** looks for what is not proven.

This is a real run. The person said 20 people, then typed `5` to plan for all of
them at once:

<!-- run: start-people -->

The agents are arithmetic and tables. No language model is asked and nothing you
type leaves your computer. If you pick "start" and the model is not here yet, onpar
asks huggingface.co how big it is, tells you, and waits for a yes. Until you pick
something, nothing starts, opens or downloads.

You know the trade? `onpar start --technical` gives the same plan in tokens a
second, with the settings and the arithmetic.

In a script or a CI step it never waits for an answer. It prints this and exits 0,
or 1 when no model fits the machine at all. `onpar start --json` is the same as one
object:

<!-- run: start -->

## Put it on your PATH

```bash
uv tool install onpar          # or: pipx install onpar, pip install onpar
brew install dshakes/tap/onpar # macOS, from the shared tap
npx onpar-cli fit              # the npm shim execs uvx --from onpar underneath
```

## Which systems

On every change, CI builds the package, installs it into a clean environment on
Linux, macOS and Windows, and runs `onpar`, `fit`, `doctor`, `mcp list`, the MCP
server and the app's server with no window ([smoke.py](../../../tools/smoke.py)).
The Python tests run on all three. The runners have no GPU and no model is started.

| | Linux | macOS | Windows |
|---|---|---|---|
| Size, plan and connect an agent | checked by CI | checked by CI | checked by CI |
| Start a model from onpar | never tried on a real engine by CI | run by hand on Apple silicon | refused: onpar cannot yet |
| The app's page, used by a person | not checked | one Mac | not checked |
| `onpar-gateway` and `onpar-core` (capture and proof) | built | built | not built |

On Windows, `onpar run` and the app's Start button say so and stop. Running onpar
inside WSL, or starting the engine yourself and giving onpar its URL, are the ways
round it. Neither has been tried on Windows.

## Compiled packages

`fit` is one package. Capturing and scoring your own traffic needs two more,
the capture gateway and the compiled extension that reads captures back:

```bash
pip install onpar onpar-gateway onpar-core
```

## Ask the machine what it is ready for

`onpar doctor` checks the pieces in the order the loop needs them and ends with
the one command to run next. This is a real run:

<!-- run: doctor -->

Every stage after this one refuses to start without the piece it needs, and
says which. You will not find out at the end that something was missing.

## Or use the app

```bash
onpar ui          # opens in your browser
onpar desktop     # macOS: builds onpar.app with its own window
```

You type what you want, it shows the steps and the command behind each, and it runs
one when you press it. It answers only on your machine. The window is compiled on
your Mac by `swiftc`, from the Xcode command-line tools; without them the app opens
your browser. It has not been checked on Windows or Linux.

## Pin a build

The commands above fetch the newest release. When a build has to stay put:

```bash
uvx --from onpar==1.7.0 onpar fit
npx onpar-cli@1.7.0 fit
```

`onpar version` prints the installed version from its metadata, and
`onpar upgrade` prints the upgrade command for the way you installed it.

Next: [ten seconds to a fit](20-ten-seconds.md), or straight to
[the walkthrough](30-walkthrough.md).
