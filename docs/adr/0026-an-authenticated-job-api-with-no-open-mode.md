# ADR-0026 — An authenticated job API with no open mode

**Status:** accepted · 2026-12-23

## Context

A host platform with its own tenants wants to run the crew for them. It is
written in another language, so its choices were to spawn the CLI or to speak
MCP over stdio. Neither gives it a job it can start and come back to, a stream
it can resume, or a record of who asked for what. ADR-0024 left tenant identity
and an audit log undecided.

An HTTP surface closes that gap and opens another. `onpar ui` is also HTTP, and
it is safe to leave without a login because it binds loopback, writes nothing
and belongs to one person. A job API writes state, serves several tenants and
is meant to be called by another machine's software. That is a new trust
boundary.

## Decision

**`onpar api` serves crew runs over HTTP. It does not start without a token
file, a token names exactly one tenant and one role, and no route moves
traffic.**

### Who may call

- **Tokens, stored as digests.** `--tokens FILE` is a JSON list of
  `{token_sha256, tenant, role, name}`. `onpar api token` prints a new 256-bit
  token once, with the entry that holds its digest. onpar writes neither.
- **No open mode**, the rule ADR-0023 set for the control surface. A file that
  is missing, malformed, empty, or open to group or others is exit code 2. On a
  platform without POSIX modes that last check is skipped and the server says so.
- **Two roles.** `viewer` may GET. `operator` may also POST. A method a role
  does not list is refused.

### Whose data

- **The tenant comes from the token.** No path, query or body field names one.
  State lives in `<root>/<tenant>/`, passed to the crew as `home`.
- **Two checks on every path.** Tenant names and run ids must match a strict
  pattern before the filesystem is touched. Then the resolved path must equal
  the path that was built, which refuses any symlink on the way, including one
  that stays inside the tenant. Request paths are never percent-decoded.
- **Another tenant's run is a 404**, byte for byte the answer for an id that
  does not exist.

### The order of refusal

Host, token, route, method, role, body. A connection carries one request, so an
unread body is never parsed as the next one.

### Runs

A run is `crew.conduct` on a background thread. Its log on disk is the only
record, so a restart loses nothing that was finished. The stream replays that
log and follows it. A run that ended with no verdict is `incomplete`.

`onpar.crew/v1` events gain a field, `run`, holding the run id. ADR-0024 makes
an added field compatible. Logs written before it replay without it.

### The audit log

`<root>/audit.jsonl`, mode 0600, gets one line per authenticated request and
one per failed authentication: time, token name, tenant, role, method, path,
status, run id and remote address. It never holds a goal, a body, a query
string, an `Authorization` header or a digest. The path is recorded as sent, so
a caller that puts a secret in a path has logged it. If the line cannot be written, the caller gets a
500 instead of the answer. For a POST the run may already have started. A run
writes only a plan, inside its own tenant's directory.

## Threat model

| Threat | What stops it |
|---|---|
| A caller with no token | 401 on every route but `/healthz`, which returns only `{"ok": true}`. No open mode exists to be left on |
| A viewer token that tries to start a run | The role check runs before the body is read. 403 |
| One tenant reading another's run | The tenant is taken from the token. The answer is a 404 that matches an unknown id |
| Path traversal | Strict patterns first, no percent-decoding, then a resolved-path check that refuses symlinks |
| DNS rebinding from a browser | `Host` must be a loopback name or the bound address, on the bound port, or a name given with `--allow-host`. Else 421. No CORS header is ever sent |
| Slow clients | One deadline for the whole request, not an idle timeout. A ceiling on connections, then 503 |
| Forged audit lines, through a token name or a path | Names match a strict pattern. Every line is JSON with non-ASCII and control characters escaped, and the path is cut at 200 characters |
| SSRF | No field names a URL. A body with any field but `goal` is refused, not ignored |

## What this does not do

- **No TLS.** It speaks plain HTTP and binds loopback. Another address needs
  `--host` and prints a warning. Terminate TLS in front.
- **No SSO, OIDC or SAML.** The standard library cannot verify an RS256
  signature, and onpar takes no runtime dependency. The host platform or an
  identity-aware proxy authenticates the person, then calls onpar with that
  tenant's service token. There is no mode that trusts an identity header: any
  process that reaches the port could set it.
- **No brain endpoint.** The CLI lets the person at the keyboard name a model
  server. Here the caller would name it and the server would call it, from
  inside the host's network. That is SSRF by design.
- **No signed audit log.** Whoever can write the file can change it, and nothing
  will show that. Ship the lines elsewhere if you need evidence.
- **No rate limit beyond the caps** on headers, body, goal, runs and
  connections. A caller with no token can fill the connection ceiling. Failed
  attempts get five audit lines a second with 32 characters of path; the rest
  are counted and the count is written as `dropped` on the next line kept. A
  proxy that limits by client belongs in front of any address the public can
  reach.
- **No fair queue.** Eight runs are in flight at most, two per tenant, so four
  busy tenants make a fifth wait with a 429.
- **No quota or retention.** Finished runs stay until you delete them.
- **No cancel, and no reload.** Runs last about a second. Revoking a token means
  editing the file and restarting.
- **No isolation between tenants beyond this process.** They share its memory,
  its CPU and its OS user. A fault in it is a fault for all of them.

## Consequences

- A host platform can start a run, stream it, resume the stream and list what a
  tenant has run, in any language that speaks HTTP.
- A health check that sends a pod's address as `Host` gets a 421 when the server
  binds a wildcard. Configure the probe to send `localhost` and the port, or add
  the name with `--allow-host`.
- Behind a proxy the audit log records the proxy's address. Forwarded-for
  headers are ignored, because any caller can write one.
- The route table is pinned by a test. A new route has to change that test, and
  one that writes anything else needs an ADR.

## Verification

`tests/test_api.py` drives a real server over a loopback socket and covers each
row of the table.

An independent review on 2026-12-24 tried to break the first version on a
loopback server. It found no authentication bypass, cross-tenant read, path
traversal or route that moves traffic. It did find three ways to stop the
server, all now closed and tested: a 2000-character goal that held the
interpreter for 8 seconds inside a pattern in `intent.py`; 735 MB of headers
accepted before the token check; and 2 MB a second of audit lines from a
caller with no token, which on a full disk turns every answer into a 500.

**UNVERIFIED:** an actually full disk, a real browser rebinding attack (for the
reason ADR-0023 gives), and any run behind a real proxy or on Windows.

## References

- [ADR-0023](0023-credentials-stay-in-their-trust-domain.md), no open mode and
  the `Host` check.
- [ADR-0024](0024-agents-propose-the-solver-disposes.md), the crew and its
  event schema.
- Invariants 5, 7 and 8 in `CLAUDE.md`.
