# ADR-0033 — One provider layer, and a key only when a provider is named

**Status:** accepted · 2026-12-25

## Context

onpar exists to answer "can an open model replace the one you pay for". Until now
the one you pay for had to answer OpenAI's Chat Completions at a URL you typed.
Someone on Anthropic, Gemini, Bedrock or Cohere had to run a proxy first, or skip
collecting a baseline.

The code that asked for a reply (`prove/collect.py`) sent no credential for the
incumbent by itself. That was safe because it was limited. Reaching sixteen
providers means finding sixteen kinds of key, and a tool that finds keys can leak
them: into a ledger, a receipt, an error that quotes the server's reply, a
traceback.

## Decision

**1. One layer.** `src/onpar/providers.py` builds the request, signs it, reads the
reply, a stream or an error, and counts tokens, for six request shapes. The
providers are rows in `providers.json`. A provider that speaks Chat Completions is a
row, not code. Everything else in onpar keeps one shape, a chat completion, and the
layer converts at the edge.

**2. Standard library only.** `urllib` for HTTP, `hmac` for AWS signatures. The
official SDKs would be a dozen dependencies in a tool that must start under `uvx`.
The cost is ours: when a provider changes its API, we find out from a user.

**3. A key is read only when a command names the provider.** `--incumbent-provider`,
`--judge-provider`, `--candidate-provider`, `--name-provider`, or `providers check`.
The bare `--incumbent-endpoint URL` looks for no key, as before. A key comes from
the provider's documented environment variable, or on macOS from a keychain item
filed under the service `onpar`. Nothing opens `.env`, `~/.aws` or any other
credentials file. This keeps ADR-0023: a credential stays where its owner put it.

**4. A key is an object that will not print.** `Secret` shows `(hidden)` in `str`,
`repr`, a format string and a traceback with locals, and refuses to be pickled. Every
byte a server sends back is searched for the key, as sent, URL-quoted and with JSON
escapes, before it is shortened, parsed or shown.

**5. A key goes only to the address it is for.** Redirects are refused. Plain `http`
is refused except to this machine.

**6. A price without a source is not a price.** Each row has the page it was read
from and the date. A row nobody could confirm has null in it, shows as `?`, and gives
an unknown month. `--prices FILE` puts your own first, marked as yours.

**7. Nothing here is called "working" yet.** Tests replay the replies printed in
each provider's documentation from a local server. That proves we read the page
correctly. It does not prove the page is right. The status in `onpar providers`, the
docs and the trust page is "tested on stubs only".

## What it does not do

- The capture gateway (`onpar-gateway`) is unchanged. It records OpenAI Chat
  Completions, OpenAI Responses and Anthropic Messages. Gemini, Bedrock and Cohere
  traffic in its own format is imported from logs instead.
- The crew's optional brain still takes an OpenAI-compatible address. It is one
  short question, and a local model can answer it.
- No retries across providers, no fallback, no routing. That is a gateway product,
  which invariant 1 rules out.

## Consequences

- `onpar prove --incumbent-provider NAME` sends the eval set to that provider and is
  billed. That is the point of the command, it is never a default, and the help says so.
- Some models refuse a temperature. The first refusal turns it off for the run, and
  the report says that answers were sampled the provider's way.
- The price table goes out of date by itself. The date on every row is there so a
  reader can see how far.
