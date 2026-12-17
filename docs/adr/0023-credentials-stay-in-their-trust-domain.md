# ADR-0023 — Credentials stay in their trust domain, and the control surface has no open mode

**Status:** accepted · 2026-12-16

## Context

A security audit of the gateway on 2026-12-16 (main @ 03c6d6d) found two
problems with the same root. The gateway sat between parties it treated as one.

**The client's key went to the candidate.** `send` forwarded the client's
`Authorization` header to every backend it called: the mirror in shadow and
canary, the candidate when it served, and the fallback. In the default shadow
phase, every production request carried the customer's OpenAI key to
`--candidate`. That can be a colleague's box, a hosted open-weight provider, or
a plain `http://` URL that sends the key across the network in cleartext.
Nothing warned about this and there was no opt-out. The audit proved it with a
fake key and a recording upstream.

The same function also forwarded *only* `Authorization`, so `/v1/messages`
dropped `x-api-key` and `anthropic-version`. Those two headers are how the
Anthropic Messages API authenticates, so every request through it to the real
Anthropic API got a 401.

**Anyone who could reach the port could move traffic.** With
`ONPAR_ADMIN_TOKEN` unset, `POST /control/phase` was open. The module said so
and relied on the loopback bind. Loopback stops remote hosts. It does not stop
other local processes, and it does not stop a browser: a page the operator
visits can rebind its hostname to 127.0.0.1. After that the page is same-origin
with the gateway, and `{"phase":{"phase":"cut"},"confirmed":true}` moves 100%
of production traffic to the candidate with no shadow evidence. Invariant 8
says nothing authorises a cutover except shadow mode, and `confirmed` is a bool
the caller sets. The audit sent that body with `Host: attacker.example` and
`Origin: http://attacker.example` and got a 200.

## Decision

**Each backend gets only its own credential. Every state-changing control
request needs a token, and every request must name this gateway.**

### Credentials (H2)

- The client's `Authorization`, `x-api-key` and `anthropic-version` go to the
  **incumbent only**. That is the trust domain the client chose when it was
  issued that key. The fallback is always the incumbent (`Router::decide`), so
  it gets them too.
- The candidate gets a credential only from its own source:
  `ONPAR_CANDIDATE_API_KEY`, read once at startup and sent as
  `Authorization: Bearer …`. The header value is marked sensitive. If the
  variable is unset, the candidate gets no credential.
- Neither key is logged.

`send` takes a `Credential` that is either `Client(&HeaderMap)` or `Candidate`,
so a candidate call has no access to the client's headers. Whether the served
backend is the incumbent is decided under the same router read lock as the
routing decision, so a concurrent phase change cannot split the two.

We did not add a per-backend opt-in to forward the client's key. Nothing in the
repository needs one. If it is ever needed, it should be explicit per backend,
and it should refuse `http://` to a non-loopback host.

### Control surface (H3)

One middleware (`control::guard`) runs in front of every route:

1. **Host.** The `Host` header must be `127.0.0.1`, `localhost` or `[::1]` on
   the port the process actually bound. Anything else gets a 421. A rebound
   page sends its own hostname, so it never reaches a handler. This covers
   `/metrics/*` and the console as well as `/control`.
2. **Origin.** A state-changing `/control` request with an `Origin` header that
   is not `http://<that same host>` gets a 403. The console page is served by
   the gateway, so its own origin passes. Requests with no `Origin` (curl,
   scripts) are judged by the token alone.
3. **Token.** Every state-changing `/control` request needs
   `Authorization: Bearer <admin token>`, compared in constant time. There is
   no open mode. If `ONPAR_ADMIN_TOKEN` is unset, the binary generates 32
   random bytes on each start and writes them as hex to
   `<capture log>.admin-token`, or to `./onpar-gateway.admin-token` with
   `--no-capture`. The file is created with `create_new` at mode 0600, so it
   is never readable by anyone else, even briefly. A stale file is removed
   first. The binary prints the path and never the token. An `AppState` with
   no token refuses every such request.

Reads (`GET /control/phase`, `/control/history`) need no token. They move
nothing, and the Host check keeps them away from other origins.

The console only reads. It never posts to `/control`, so it needs no token and
the token never reaches a page.

## Consequences

- **A candidate that relied on the client's key now gets a 401.** Set
  `ONPAR_CANDIDATE_API_KEY` to the candidate's own key. A local vLLM with no
  auth is unaffected.
- **Scripts that POST to `/control` need the token.** Read it from
  `ONPAR_ADMIN_TOKEN` or from the file the banner names. The token changes on
  every restart unless `ONPAR_ADMIN_TOKEN` is set. No caller in this repository
  posts to `/control`: `onpar migrate` stops at the gate and never calls the
  gateway, so nothing here had to change.
- **Clients must address the gateway by a loopback name.** `0.0.0.0:8787`,
  a LAN hostname, or a reverse proxy that rewrites `Host` now gets a 421. The
  bind address is still hard-coded to 127.0.0.1, so no supported setup reached
  it any other way.
- **Two `--no-capture` gateways in the same directory share a token path.**
  The second start rotates the first one's token. Give each gateway a capture
  path, or set `ONPAR_ADMIN_TOKEN`.
- **Anthropic traffic through `/v1/messages` now authenticates upstream**, so
  it is captured for the first time.

## Verification

What is verified, over real TCP: `onpar-gateway/tests/backends.rs` records
the headers each upstream receives. With shadow, cut and failover, the
incumbent gets the client's three headers on both routes and the candidate gets
none of them, only its own key when one is set.
`onpar-gateway/tests/control.rs` covers four cases:

- a foreign `Host` gets 421 on control, metrics and the proxy route, even with
  the token;
- a cross-origin POST gets 403, even with the token;
- a missing or wrong token gets 401, including on a gateway with no token
  configured;
- loopback names on the bound port pass.

`tests/startup.rs` runs the binary and checks three things: the token file is
0600, the banner names its path, and the token appears nowhere in the output.
The audit's proofs were re-run against the fixed binary. The candidate saw
`authorization=None`, the foreign-Host escalation got a 421, and a tokenless
POST got a 401.

**UNVERIFIED: the browser DNS-rebinding chain.** Neither the audit nor this
change ran a real rebinding attack. That needs an attacker-controlled DNS
server and a browser. The Host check is verified against the header such a
page would send. Whether a given browser sends anything else is not verified.

## References

- Security audit report, 2026-12-16, findings H2 and H3.
- [ADR-0015](0015-in-the-path-only-while-migrating.md), the gateway is in the
  path only while migrating.
- Invariant 8 in `CLAUDE.md`: nothing authorises a cutover except shadow mode.
