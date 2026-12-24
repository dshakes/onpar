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

Only the latest release, currently 1.5.7. There are no maintenance branches and
no promised response time.

## What does the code enforce?

| Property | Enforced in | Limit |
|---|---|---|
| Captures are redacted before they are written. Text that cannot be scanned in full drops the capture | [`onpar-gateway/src/capture/store.rs`](onpar-gateway/src/capture/store.rs), [`redact.rs`](onpar-gateway/src/capture/redact.rs) | Pattern matching for email, card number, US social security number, phone, API key, JWT, IP address and private key. Names, postal addresses and free-form secrets can pass |
| Captures are encrypted, and the key file is owner-only | [`store.rs`](onpar-gateway/src/capture/store.rs) | The key sits beside the log, so anyone who reads both reads the captures |
| Trace import redacts with the same rules, and refuses without them | [`src/onpar/distill/importers.py`](src/onpar/distill/importers.py) | `distill --unredacted` turns it off |
| No telemetry. Event logging is off by default and writes to stderr or a local file | [`src/onpar/events.py`](src/onpar/events.py) | Commands that need the network use it: `observe` forwards to your provider, `run` and `catalog update` query huggingface.co, and endpoint flags send data to the server you name |
| The gateway binds loopback only, and its control endpoints need an admin token | [`onpar-gateway/src/main.rs`](onpar-gateway/src/main.rs), [`control.rs`](onpar-gateway/src/control.rs) | Other local processes can reach the port |
| `onpar ui` and `onpar run` bind loopback by default | [`src/onpar/ui.py`](src/onpar/ui.py), [`src/onpar/cli.py`](src/onpar/cli.py) | `--host` widens it, and `onpar ui` has no login. A generated compose file publishes its port with no host address ([`src/onpar/box.py`](src/onpar/box.py)), so restrict it yourself |
| Captured text is handled as data in judge and MCP prompts | [`src/onpar/prove/judge.py`](src/onpar/prove/judge.py), [`src/onpar/mcp.py`](src/onpar/mcp.py) | Markers reduce prompt injection. They do not rule it out |
| MCP agents can read files only inside the eval and capture roots | [`src/onpar/mcp.py`](src/onpar/mcp.py) | The CLI is not confined |
| No agent tool moves traffic | [`src/onpar/mcp.py`](src/onpar/mcp.py), [`tests/test_agent_surfaces.py`](tests/test_agent_surfaces.py) | An agent with shell access can run the CLI |

## What is not provided?

- No authentication for users, SSO or RBAC.
- No audit log.
- No tenant isolation beyond a separate `ONPAR_HOME` per tenant. See
  [embedding](docs/guide/agents/30-embed.md).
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
