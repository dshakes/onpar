# Security policy

onpar handles captured production prompts. Reports about how it treats them are
the ones that matter most.

## How do you report a vulnerability?

Use GitHub's private vulnerability reporting: open the repository's **Security**
tab and choose **Report a vulnerability**. Do not open a public issue for it.
If that button is missing, private reporting is not switched on for the
repository yet; open an issue that says only that you have a report to make.

Include the version (`onpar --version`), what you did, what happened and what you
expected. Do not attach real captured traffic, keys or tokens.

## Which versions get fixes?

Only the latest release, currently 1.10.1. There are no maintenance branches and
no promised response time.

## What does the code enforce?

| Property | Enforced in | Limit |
|---|---|---|
| Captures are redacted before they are written. Text that cannot be scanned in full drops the capture | [`onpar-gateway/src/capture/store.rs`](onpar-gateway/src/capture/store.rs), [`redact.rs`](onpar-gateway/src/capture/redact.rs) | Pattern matching for email, card number, US social security number, phone, API key, JWT, IP address and private key. Names, postal addresses and free-form secrets can pass |
| Captures are encrypted, and the key file is owner-only | [`store.rs`](onpar-gateway/src/capture/store.rs) | The key sits beside the log, so anyone who reads both reads the captures |
| Trace import redacts with the same rules, and refuses without them | [`src/onpar/distill/importers.py`](src/onpar/distill/importers.py) | `distill --unredacted` turns it off |
| No telemetry. Event logging is off by default and writes to stderr or a local file | [`src/onpar/events.py`](src/onpar/events.py) | Commands that need the network use it: `observe` forwards to your provider, `run` and `catalog update` query huggingface.co, and endpoint flags send data to the server you name |
| The gateway binds loopback only, and its control endpoints need an admin token | [`onpar-gateway/src/main.rs`](onpar-gateway/src/main.rs), [`control.rs`](onpar-gateway/src/control.rs) | Other local processes can reach the port |
| `onpar ui` binds loopback only. Every API request needs a random token made at launch, and a wrong `Host` or a foreign `Origin` is refused | [`src/onpar/ui.py`](src/onpar/ui.py), [ADR-0032](docs/adr/0032-the-desktop-app-is-a-control-room-not-a-chat-product.md) | The token is for one person on one machine, not a login. The model server it starts has no key: any local process, and a web page that finds its port, can use it |
| `onpar run` binds loopback by default | [`src/onpar/cli.py`](src/onpar/cli.py) | `--host` widens it, and the engine has no login. A generated compose file also publishes on `127.0.0.1` only ([`src/onpar/box.py`](src/onpar/box.py)); a generated Kubernetes Service is reachable by every pod in the cluster |
| `onpar api` does not start without a token file. A token has one tenant and one role, and each request is logged | [`src/onpar/api.py`](src/onpar/api.py), [ADR-0026](docs/adr/0026-an-authenticated-job-api-with-no-open-mode.md) | It speaks plain HTTP, so terminate TLS in front. Tenants share one process and one OS user. The log is not signed or tamper-evident |
| Captured text is handled as data in judge and MCP prompts | [`src/onpar/prove/judge.py`](src/onpar/prove/judge.py), [`src/onpar/mcp.py`](src/onpar/mcp.py) | Markers reduce prompt injection. They do not rule it out |
| MCP agents can read files only inside the eval and capture roots | [`src/onpar/mcp.py`](src/onpar/mcp.py) | The CLI is not confined |
| No agent tool moves traffic | [`src/onpar/mcp.py`](src/onpar/mcp.py), [`tests/test_agent_surfaces.py`](tests/test_agent_surfaces.py) | An agent with shell access can run the CLI |

## What is not provided?

- No user accounts and no SSO. `onpar api` has service tokens with two roles,
  `viewer` and `operator`. Your platform authenticates people and holds a token
  per tenant. `onpar ui` has one random token per launch, and no other surface
  has a login.
- No audit log outside `onpar api`, and no signed one anywhere. Whoever can write
  the API's log can change it without a trace.
- No tenant isolation outside `onpar api` beyond a separate `ONPAR_HOME` per
  tenant. See [embedding](docs/guide/agents/30-embed.md).
- No rate limiting. `onpar api` caps body size, runs in flight and connections. A
  caller with no token can still use up the connections.
- No SBOM and no detached signatures on release files.
- No proof yet against live traffic: `observe` has not been demonstrated against
  a real provider with real prompts. See [GA readiness](docs/95-ga-readiness.md).

## What can you verify about a release?

[`release.yml`](.github/workflows/release.yml) publishes `onpar`, `onpar-core`
and `onpar-gateway` to PyPI with PEP 740 attestations. It publishes the npm
package with `--provenance`. The Homebrew formula pins a sha256 of the source
tarball. The wheel and source archive attached to a GitHub release carry no
signature file.

Attestations tie a package to the workflow that built it. They do not say the
code is safe.
