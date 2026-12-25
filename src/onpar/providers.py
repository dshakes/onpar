"""Every provider onpar can call, behind one shape: the OpenAI chat body.

The rest of onpar builds one kind of request and reads one kind of reply. This module
turns that request into what a named provider documents, and its reply back. Six request
shapes cover all of them; a provider that copies OpenAI's is a row in ``providers.json``
and no code.

It sends nothing. :mod:`onpar.prove.collect` is still the one file captured prompts leave
from: it asks a :class:`Connection` what to send and hands back what came.

**Keys (ADR-0033).** A provider is used only when a command names it. Its key is then read
from the environment variable that provider documents, or from the operating system's
keychain under the service ``onpar``, at that moment. The key lives in a :class:`Secret`,
which prints as ``(hidden)``. It is removed from everything a server sends back before
anything else sees it, so an error page that quotes it cannot carry it into a report. It
is never sent over plain ``http://`` to another machine.

**What a shape cannot carry is refused, not dropped.** An image address for a provider
that takes only bytes fails that one item, with the reason. A setting that changes
nothing about the question (a temperature the model will not accept) is left out and
listed in :attr:`Connection.notes`, which the report prints.

Shapes were written from the page in each row's ``docs``. They are tested against local
stand-in servers, never against a paid API.
"""

from __future__ import annotations

import base64
import binascii
import functools
import hashlib
import hmac
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import urllib.parse
import zlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

__all__ = [
    "Connection",
    "Secret",
    "Unsendable",
    "compare",
    "connect",
    "price",
    "prices",
    "provider",
    "providers",
    "stream_events",
]

TABLE = Path(__file__).parent / "providers.json"

ANTHROPIC_VERSION = "2026-10-21"
#: Anthropic requires an output limit. Enough for an answer with its thinking.
ANTHROPIC_MAX_TOKENS = 16000

HIDDEN = "(hidden)"


class Unsendable(ValueError):  # noqa: N818 - a statement about one item
    """This item cannot be put to this provider, or its reply is not an answer."""


class MissingKey(ValueError):  # noqa: N818
    """A provider was named and what it needs is not set."""


class Secret:
    """A credential that does not print."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return HIDDEN

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return HIDDEN

    def __reduce__(self) -> Any:
        raise TypeError("a Secret is not written anywhere")


# --------------------------------------------------------------------------- #
# The table
# --------------------------------------------------------------------------- #


@functools.lru_cache(maxsize=1)
def _table() -> dict[str, Any]:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def providers() -> list[dict[str, Any]]:
    """Every row, in the table's order."""
    return _table()["providers"]


def provider(name: str) -> dict[str, Any]:
    """One row.

    Raises:
        ValueError: no such provider.
    """
    for row in providers():
        if row["id"] == name:
            return row
    raise ValueError(f"unknown provider {name!r}; known: {', '.join(r['id'] for r in providers())}")


def prices(override: str | Path | None = None) -> list[dict[str, Any]]:
    """Every price row, yours first.

    `override` (or ``ONPAR_PRICES``) is a JSON file holding a list of rows with
    ``provider``, ``model``, ``input`` and ``output``. A row of yours is marked as yours:
    onpar has not checked it.

    Raises:
        ValueError: a row in the file is not a price.
    """
    path = override or os.environ.get("ONPAR_PRICES")
    mine = []
    if path:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise ValueError(f"{path}: expected a list of price rows")
        for n, row in enumerate(rows):
            if not isinstance(row, dict) or not all(
                isinstance(row.get(k), str) for k in ("provider", "model")
            ):
                raise ValueError(f"{path}: row {n} needs a provider and a model")
            for k in ("input", "output"):
                v = row.get(k)
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 1e6:
                    raise ValueError(f"{path}: row {n} has {k} = {v!r}, not dollars per million")
            mine.append(
                {"cached": None, "long": None, "note": "", "verified": None}
                | row
                | {"source": str(row.get("source") or f"your file, {Path(path).name}")}
                | {"yours": True}
            )
    return mine + _table()["prices"]


def price(name: str, model: str, override: str | Path | None = None) -> dict[str, Any] | None:
    """The price row for one model, or None. Exact ids only: a near match is a guess."""
    source = provider(name).get("prices_from", name)
    for row in prices(override):
        if row["provider"] in (name, source) and row["model"] == model:
            return row
    return None


# --------------------------------------------------------------------------- #
# Keys
# --------------------------------------------------------------------------- #


def _keychain(name: str) -> str:
    """The key stored under service ``onpar``, account `name`, or an empty string.

    Only that one service is asked for, so no other program's key can be found.
    """
    if sys.platform == "darwin":
        argv = ["/usr/bin/security", "find-generic-password", "-s", "onpar", "-a", name, "-w"]
    elif tool := shutil.which("secret-tool"):
        argv = [tool, "lookup", "service", "onpar", "account", name]
    else:
        return ""
    try:
        got = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return ""
    return got.stdout.strip() if got.returncode == 0 else ""


def key_source(row: dict[str, Any]) -> str:
    """The variable that is set for this provider, or an empty string. Reads no value out."""
    return next((v for v in row["key_env"] if os.environ.get(v)), "")


def _secret(value: str, what: str) -> Secret:
    if any(c in value for c in "\r\n\0") or not value.isascii():
        # http.client quotes a bad header value in its exception. Refused first.
        raise MissingKey(f"{what} holds a line break or a character no key has")
    return Secret(value)


def _loopback(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1")


# --------------------------------------------------------------------------- #
# A connection
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class Connection:
    """One provider, one model, one destination, and the key for it."""

    row: dict[str, Any]
    base: str
    model: str
    secrets: dict[str, Secret] = field(default_factory=dict)
    region: str = ""
    #: What was left out of a request or could not be asked for. For the report.
    notes: set[str] = field(default_factory=set)
    #: Set once the model has refused a temperature.
    no_temperature: bool = False

    @property
    def name(self) -> str:
        return self.row["name"]

    @property
    def dialect(self) -> str:
        return self.row["dialect"]

    def scrub(self, text: str) -> str:
        """`text` with every credential of this connection taken out."""
        for s in self.secrets.values():
            raw = s.reveal()
            # Both as sent and as JSON may spell it: a slash can arrive escaped.
            for form in {raw, raw.replace("/", "\\/"), urllib.parse.quote(raw, safe="")}:
                text = text.replace(form, HIDDEN)
        return text

    def request(
        self, body: dict[str, Any], *, stream: bool = False, now: datetime | None = None
    ) -> tuple[str, bytes, dict[str, str]]:
        """(url, payload, headers) for one chat body. Signed now, so build it per attempt.

        Raises:
            Unsendable: the item holds something this provider's shape cannot carry.
        """
        body = {k: v for k, v in body.items() if k != "stream"}
        if self.no_temperature:
            body.pop("temperature", None)
        path, out = _BUILD[self.dialect](self, body, stream)
        payload = json.dumps(out).encode()
        url = self.base + path
        headers = {"Content-Type": "application/json"}
        return url, payload, headers | self._auth(url, payload, now)

    def _auth(self, url: str, payload: bytes, now: datetime | None) -> dict[str, str]:
        kind = self.row.get("auth") or {
            "anthropic": "x-api-key",
            "gemini": "x-goog-api-key",
        }.get(self.dialect, "bearer")
        extra = {"anthropic-version": ANTHROPIC_VERSION} if self.dialect == "anthropic" else {}
        if kind == "sigv4" and "secret" in self.secrets:
            token = self.secrets.get("session")
            return sign(
                url,
                payload,
                access=self.secrets["access"].reveal(),
                secret=self.secrets["secret"].reveal(),
                session=token.reveal() if token else "",
                region=self.region,
                service="bedrock",
                now=now or datetime.now(UTC),
                headers={"Content-Type": "application/json"},
            )
        key = self.secrets.get("key")
        if key is None:
            return extra
        if kind in ("bearer", "sigv4"):
            return extra | {"Authorization": f"Bearer {key.reveal()}"}
        return extra | {kind: key.reveal()}

    def reply(self, body: dict[str, Any]) -> dict[str, Any]:
        """The provider's reply as an OpenAI chat completion.

        Raises:
            Unsendable: the provider declined, or the body is not the documented shape.
        """
        if isinstance(err := body.get("error"), (dict, str)) and err:
            said = err.get("message") if isinstance(err, dict) else err
            raise Unsendable(f"the provider answered with an error: {str(said)[:200]}")
        try:
            return _READ[self.dialect](self, body)
        except (KeyError, TypeError, AttributeError, IndexError) as e:
            raise Unsendable(
                f"the reply is not {self.name}'s documented shape: {json.dumps(body)[:200]}"
            ) from e

    def refuses_temperature(self, reason: str) -> bool:
        """Whether a 400 was about the temperature. True once: the caller then resends."""
        if self.no_temperature or "temperature" not in reason.lower():
            return False
        self.no_temperature = True
        self.notes.add("the model refused a temperature, so answers are at its own sampling")
        return True


def connect(name: str, model: str, endpoint: str = "") -> Connection:
    """A connection to one named provider. Reads its key now; contacts nothing.

    Raises:
        MissingKey: the key, the region or the address it needs is not set.
        ValueError: an unknown provider, or an address a key must not be sent to.
    """
    row = provider(name)
    if not model.strip():
        raise MissingKey(f"{row['name']} needs a model name")
    env = os.environ.get
    missing = [v for v in row.get("settings", ()) if not env(v)]
    region = env("AWS_REGION") or env("AWS_DEFAULT_REGION") or ""
    if region and "AWS_REGION" in missing:
        missing.remove("AWS_REGION")
    if missing and not endpoint:
        raise MissingKey(f"{row['name']} needs {' and '.join(missing)} set")
    if row["dialect"] == "bedrock" and not re.fullmatch(r"[a-z0-9-]+", region):
        raise MissingKey(f"{row['name']} needs AWS_REGION set to a region")

    base = endpoint.strip().rstrip("/")
    if not base:
        if row["dialect"] == "bedrock":
            base = f"https://bedrock-runtime.{region}.amazonaws.com"
        elif name == "vertex":
            project, place = env("GOOGLE_CLOUD_PROJECT", ""), env("GOOGLE_CLOUD_LOCATION", "")
            if not all(re.fullmatch(r"[A-Za-z0-9:._-]+", x) for x in (project, place)):
                raise MissingKey("GOOGLE_CLOUD_PROJECT or GOOGLE_CLOUD_LOCATION is not a name")
            host = "aiplatform.googleapis.com"
            if place in ("us", "eu"):
                host = f"aiplatform.{place}.rep.googleapis.com"
            elif place != "global":
                host = f"{place}-{host}"
            base = f"https://{host}/v1/projects/{project}/locations/{place}/publishers/google"
        else:
            base = row["base"]
    if not base:
        raise MissingKey(f"{row['name']} needs an endpoint, like {row['needs_endpoint']}")
    parts = urllib.parse.urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"endpoint must be an http(s) URL, got {base!r}")
    if parts.username or parts.password or parts.query:
        raise ValueError("an endpoint must not carry a user, a password or a query")

    secrets: dict[str, Secret] = {}
    if row.get("auth") == "sigv4":
        if token := env("AWS_BEARER_TOKEN_BEDROCK"):
            secrets["key"] = _secret(token, "AWS_BEARER_TOKEN_BEDROCK")
        elif env("AWS_ACCESS_KEY_ID") and env("AWS_SECRET_ACCESS_KEY"):
            secrets["access"] = _secret(env("AWS_ACCESS_KEY_ID", ""), "AWS_ACCESS_KEY_ID")
            secrets["secret"] = _secret(env("AWS_SECRET_ACCESS_KEY", ""), "AWS_SECRET_ACCESS_KEY")
            if token := env("AWS_SESSION_TOKEN"):
                secrets["session"] = _secret(token, "AWS_SESSION_TOKEN")
    elif var := key_source(row):
        secrets["key"] = _secret(env(var, ""), var)
    if not secrets and (found := _keychain(name)):
        secrets["key"] = _secret(found, "the keychain entry")
    if not secrets and not row.get("key_optional"):
        raise MissingKey(
            f"no key for {row['name']}: set {' or '.join(row['key_env'])}, or store one in "
            f"the keychain under service onpar, account {name}"
        )
    if secrets and parts.scheme == "http" and not _loopback(parts.hostname):
        raise ValueError(f"refusing to send a key over plain http to {parts.hostname}")
    home = urllib.parse.urlsplit(row.get("base") or "").hostname
    if secrets and home and parts.hostname != home and not _loopback(parts.hostname):
        # A gateway is a fair reason to do this; a pasted command is not. Say where the key goes.
        print(
            f"note: sending the {row['name']} key to {parts.hostname}, not {home}",
            file=sys.stderr,
        )
    return Connection(row, base, model, secrets, region)


# --------------------------------------------------------------------------- #
# Reading a chat body
# --------------------------------------------------------------------------- #


def _parts(message: dict[str, Any]) -> list[tuple[str, Any]]:
    """A message's content as ("text", str) and ("image", url) pairs."""
    content = message.get("content")
    if content is None:
        return []
    if isinstance(content, str):
        return [("text", content)] if content else []
    out: list[tuple[str, Any]] = []
    for p in content if isinstance(content, list) else [content]:
        kind = p.get("type") if isinstance(p, dict) else None
        if kind == "text":
            if p.get("text"):
                out.append(("text", str(p["text"])))
        elif kind == "image_url":
            url = p.get("image_url")
            out.append(("image", str(url.get("url") if isinstance(url, dict) else url)))
        else:
            raise Unsendable(f"a message part of type {kind!r} cannot be sent to this provider")
    return out


def _text(message: dict[str, Any]) -> str:
    return "\n".join(v for k, v in _parts(message) if k == "text")


def _image_bytes(url: str) -> tuple[str, str]:
    """(media type, base64) of a data URL."""
    m = re.fullmatch(r"data:([\w.+-]+/[\w.+-]+);base64,(.*)", url, re.S)
    if not m:
        raise Unsendable("an image given as a web address cannot be sent: this shape takes bytes")
    try:
        base64.b64decode(m[2], validate=True)
    except binascii.Error as e:
        raise Unsendable("an image in the item is not valid base64") from e
    return m[1], m[2]


def _calls(message: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """An assistant turn's tool calls as (id, name, arguments)."""
    out = []
    for c in message.get("tool_calls") or ():
        fn = c.get("function") or {}
        raw = fn.get("arguments") or "{}"
        try:
            args = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError as e:
            raise Unsendable("a recorded tool call's arguments are not JSON") from e
        if not isinstance(args, dict):
            raise Unsendable("a recorded tool call's arguments are not an object")
        out.append((str(c.get("id") or ""), str(fn.get("name") or ""), args))
    return out


def _split_system(body: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """The system text, and the turns."""
    system, turns = [], []
    for m in body.get("messages") or ():
        if m.get("role") in ("system", "developer"):
            system.append(_text(m))
        else:
            turns.append(m)
    return "\n\n".join(filter(None, system)), turns


def _tools(body: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for t in body.get("tools") or ():
        fn = t.get("function")
        if not isinstance(fn, dict) or not fn.get("name"):
            raise Unsendable(f"a tool of type {t.get('type')!r} cannot be sent to this provider")
        out.append(fn)
    return out


def _schema(conn: Connection, body: dict[str, Any]) -> tuple[bool, dict[str, Any] | None, str]:
    """(JSON wanted, its schema or None, the schema's name)."""
    fmt = body.get("response_format")
    if not isinstance(fmt, dict) or fmt.get("type") not in ("json_object", "json_schema"):
        return False, None, ""
    js = fmt.get("json_schema") or {}
    schema, name = js.get("schema"), str(js.get("name") or "answer")
    # collect.JSON_OBJECT_FORMAT: "any object", spelled as a schema for local engines.
    if not isinstance(schema, dict) or schema == {"type": "object"}:
        return True, None, name
    return True, schema, name


_NO_JSON_MODE = (
    "the request asked for any JSON object, and this provider only enforces a full schema, "
    "so nothing enforced it"
)


def _temperature(conn: Connection, body: dict[str, Any]) -> dict[str, Any]:
    t = body.get("temperature")
    return {} if t is None else {"temperature": t}


# --------------------------------------------------------------------------- #
# Six shapes, out
# --------------------------------------------------------------------------- #


def _build_chat(conn: Connection, body: dict[str, Any], stream: bool) -> tuple[str, Any]:
    row, out = conn.row, dict(body)
    if "max_tokens" in out:
        out[row["max_field"]] = out.pop("max_tokens")
    if row.get("drop_name"):
        out["messages"] = [{k: v for k, v in m.items() if k != "name"} for m in out["messages"]]
    wanted, schema, _ = _schema(conn, body)
    if wanted and schema is None:
        out["response_format"] = {"type": "json_object"}
    out["stream"] = stream
    if stream and row["include_usage"]:
        out["stream_options"] = {"include_usage": True}
    return "/chat/completions", out


def _build_responses(conn: Connection, body: dict[str, Any], stream: bool) -> tuple[str, Any]:
    system, turns = _split_system(body)
    items: list[dict[str, Any]] = []
    for m in turns:
        if m["role"] == "tool":
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": str(m.get("tool_call_id") or ""),
                    "output": _text(m),
                }
            )
            continue
        spoke = m["role"] == "assistant"
        content = [
            {"type": "output_text" if spoke else "input_text", "text": v}
            if k == "text"
            else {"type": "input_image", "image_url": v}
            for k, v in _parts(m)
        ]
        if content:
            items.append({"role": m["role"], "content": content})
        for id_, name, args in _calls(m):
            items.append(
                {
                    "type": "function_call",
                    "call_id": id_,
                    "name": name,
                    "arguments": json.dumps(args),
                }
            )
    out = {"model": body["model"], "input": items, "store": False, "stream": stream}
    out |= _temperature(conn, body)
    if system:
        out["instructions"] = system
    if "max_tokens" in body:
        out["max_output_tokens"] = body["max_tokens"]
    if tools := _tools(body):
        out["tools"] = [
            {"type": "function", "strict": False}
            | {k: fn[k] for k in ("name", "description", "parameters", "strict") if k in fn}
            for fn in tools
        ]
    wanted, schema, name = _schema(conn, body)
    if wanted:
        out["text"] = {
            "format": {"type": "json_schema", "name": name, "schema": schema}
            if schema
            else {"type": "json_object"}
        }
    return "/responses", out


def _build_anthropic(conn: Connection, body: dict[str, Any], stream: bool) -> tuple[str, Any]:
    system, turns = _split_system(body)
    messages: list[dict[str, Any]] = []

    def add(role: str, blocks: list[dict[str, Any]]) -> None:
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += blocks  # tool results must share one turn
        elif blocks:
            messages.append({"role": role, "content": blocks})

    for m in turns:
        if m["role"] == "tool":
            add(
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": str(m.get("tool_call_id") or ""),
                        "content": _text(m),
                    }
                ],
            )
            continue
        blocks: list[dict[str, Any]] = []
        for k, v in _parts(m):
            if k == "text":
                blocks.append({"type": "text", "text": v})
            elif v.startswith("data:"):
                kind, data = _image_bytes(v)
                source = {"type": "base64", "media_type": kind, "data": data}
                blocks.append({"type": "image", "source": source})
            else:
                blocks.append({"type": "image", "source": {"type": "url", "url": v}})
        blocks += [{"type": "tool_use", "id": i, "name": n, "input": a} for i, n, a in _calls(m)]
        add("assistant" if m["role"] == "assistant" else "user", blocks)

    out: dict[str, Any] = {
        "model": body["model"],
        "max_tokens": body.get("max_tokens") or ANTHROPIC_MAX_TOKENS,
        "messages": messages,
        "stream": stream,
    }
    if system:
        out["system"] = system
    if "temperature" in body:
        conn.notes.add("Anthropic accepts no temperature, so answers are at its own sampling")
    if tools := _tools(body):
        out["tools"] = [
            {
                "name": fn["name"],
                **({"description": fn["description"]} if fn.get("description") else {}),
                "input_schema": fn.get("parameters") or {"type": "object"},
            }
            for fn in tools
        ]
    wanted, schema, _ = _schema(conn, body)
    if schema:
        out["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
    elif wanted:
        conn.notes.add(_NO_JSON_MODE)
    return "/messages", out


def _build_gemini(conn: Connection, body: dict[str, Any], stream: bool) -> tuple[str, Any]:
    system, turns = _split_system(body)
    contents: list[dict[str, Any]] = []
    names: dict[str, str] = {}

    def add(role: str, parts: list[dict[str, Any]]) -> None:
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"] += parts
        elif parts:
            contents.append({"role": role, "parts": parts})

    for m in turns:
        if m["role"] == "tool":
            id_ = str(m.get("tool_call_id") or "")
            if id_ not in names:
                raise Unsendable("a tool result in the item answers no recorded call")
            answer = {"name": names[id_], "id": id_, "response": {"result": _text(m)}}
            add("user", [{"functionResponse": answer}])
            continue
        parts: list[dict[str, Any]] = []
        for k, v in _parts(m):
            if k == "text":
                parts.append({"text": v})
            else:
                kind, data = _image_bytes(v)
                parts.append({"inlineData": {"mimeType": kind, "data": data}})
        for id_, name, args in _calls(m):
            names[id_] = name
            parts.append({"functionCall": {"id": id_, "name": name, "args": args}})
            conn.notes.add(
                "recorded tool calls carry no Gemini thought signature; a Gemini 3 or later "
                "model may refuse those items"
            )
        add("model" if m["role"] == "assistant" else "user", parts)

    config = _temperature(conn, body)
    if "max_tokens" in body:
        config["maxOutputTokens"] = body["max_tokens"]
    wanted, schema, _ = _schema(conn, body)
    if wanted:
        config["responseMimeType"] = "application/json"
        if schema:
            config["responseJsonSchema"] = schema
    out: dict[str, Any] = {"contents": contents, "generationConfig": config}
    if system:
        out["systemInstruction"] = {"parts": [{"text": system}]}
    if tools := _tools(body):
        out["tools"] = [
            {
                "functionDeclarations": [
                    {"name": fn["name"], "description": fn.get("description") or ""}
                    | ({"parametersJsonSchema": fn["parameters"]} if fn.get("parameters") else {})
                    for fn in tools
                ]
            }
        ]
    model = urllib.parse.quote(body["model"].removeprefix("models/"), safe="-._~")
    verb = "streamGenerateContent?alt=sse" if stream else "generateContent"
    return f"/models/{model}:{verb}", out


def _build_bedrock(conn: Connection, body: dict[str, Any], stream: bool) -> tuple[str, Any]:
    system, turns = _split_system(body)
    messages: list[dict[str, Any]] = []

    def add(role: str, blocks: list[dict[str, Any]]) -> None:
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += blocks
        elif blocks:
            messages.append({"role": role, "content": blocks})

    for m in turns:
        if m["role"] == "tool":
            result = {
                "toolUseId": str(m.get("tool_call_id") or ""),
                "content": [{"text": _text(m)}],
            }
            add("user", [{"toolResult": result}])
            continue
        blocks: list[dict[str, Any]] = []
        for k, v in _parts(m):
            if k == "text":
                blocks.append({"text": v})
            else:
                kind, data = _image_bytes(v)
                fmt = kind.partition("/")[2]
                if fmt not in ("png", "jpeg", "gif", "webp"):
                    raise Unsendable(f"Bedrock takes no {kind} image")
                blocks.append({"image": {"format": fmt, "source": {"bytes": data}}})
        blocks += [{"toolUse": {"toolUseId": i, "name": n, "input": a}} for i, n, a in _calls(m)]
        add("assistant" if m["role"] == "assistant" else "user", blocks)

    config = _temperature(conn, body)
    if "max_tokens" in body:
        config["maxTokens"] = body["max_tokens"]
    out: dict[str, Any] = {"messages": messages, "inferenceConfig": config}
    if system:
        out["system"] = [{"text": system}]
    if tools := _tools(body):
        out["toolConfig"] = {
            "tools": [
                {
                    "toolSpec": {
                        "name": fn["name"],
                        **({"description": fn["description"]} if fn.get("description") else {}),
                        "inputSchema": {"json": fn.get("parameters") or {"type": "object"}},
                    }
                }
                for fn in tools
            ]
        }
    wanted, schema, name = _schema(conn, body)
    if schema:
        spec = {"name": name, "schema": json.dumps(schema)}
        out["outputConfig"] = {
            "textFormat": {"type": "json_schema", "structure": {"jsonSchema": spec}}
        }
    elif wanted:
        conn.notes.add(_NO_JSON_MODE)
    model = urllib.parse.quote(body["model"], safe="-._~")
    return f"/model/{model}/converse{'-stream' if stream else ''}", out


def _build_cohere(conn: Connection, body: dict[str, Any], stream: bool) -> tuple[str, Any]:
    keep = ("model", "messages", "tools", "temperature", "max_tokens")
    out = {k: body[k] for k in keep if k in body}
    wanted, schema, _ = _schema(conn, body)
    if wanted:
        out["response_format"] = {"type": "json_object"} | (
            {"json_schema": schema} if schema else {}
        )
    return "/chat", out | {"stream": stream}


_BUILD: dict[str, Callable[[Connection, dict[str, Any], bool], tuple[str, Any]]] = {
    "chat": _build_chat,
    "responses": _build_responses,
    "anthropic": _build_anthropic,
    "gemini": _build_gemini,
    "bedrock": _build_bedrock,
    "cohere": _build_cohere,
}


# --------------------------------------------------------------------------- #
# Six shapes, back
# --------------------------------------------------------------------------- #


def _sum(*values: Any) -> int | None:
    """The total of the counts that were reported, or None when none was."""
    known = [v for v in values if isinstance(v, int) and not isinstance(v, bool)]
    return sum(known) if known else None


def usage_of(dialect: str, u: Any, row: dict[str, Any] | None = None) -> dict[str, Any]:
    """Any provider's usage as OpenAI counts it: cache reads inside the prompt total,
    reasoning inside the completion total. A count nobody reported stays absent."""
    u = u if isinstance(u, dict) else {}
    if dialect == "anthropic":
        cached = u.get("cache_read_input_tokens")
        prompt = _sum(u.get("input_tokens"), cached, u.get("cache_creation_input_tokens"))
        done = u.get("output_tokens")
        thought = (u.get("output_tokens_details") or {}).get("thinking_tokens")
    elif dialect == "bedrock":
        cached = u.get("cacheReadInputTokens")
        prompt = _sum(u.get("inputTokens"), cached, u.get("cacheWriteInputTokens"))
        done, thought = u.get("outputTokens"), None
    elif dialect == "gemini":
        cached = u.get("cachedContentTokenCount")
        prompt = _sum(u.get("promptTokenCount"), u.get("toolUsePromptTokenCount"))
        thought = u.get("thoughtsTokenCount")
        done = _sum(u.get("candidatesTokenCount"), thought)
    elif dialect == "cohere":
        cached, thought = u.get("cached_tokens"), None
        t = u.get("tokens") or u.get("billed_units") or {}
        prompt, done = _sum(t.get("input_tokens")), _sum(t.get("output_tokens"))
    elif dialect == "responses":
        prompt, done = u.get("input_tokens"), u.get("output_tokens")
        cached = (u.get("input_tokens_details") or {}).get("cached_tokens")
        thought = (u.get("output_tokens_details") or {}).get("reasoning_tokens")
    else:
        prompt, done = u.get("prompt_tokens"), u.get("completion_tokens")
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        cached = u.get("cached_tokens") if cached is None else cached
        thought = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
        if row and row.get("reasoning_outside"):
            done = _sum(done, thought)
    out: dict[str, Any] = {}
    if prompt is not None:
        out["prompt_tokens"] = prompt
    if done is not None:
        out["completion_tokens"] = done
    if cached is not None:
        out["prompt_tokens_details"] = {"cached_tokens": cached}
    if thought is not None:
        out["completion_tokens_details"] = {"reasoning_tokens": thought}
    return out


def _completion(
    model: Any, text: list[str], thought: list[str], calls: list[tuple[str, str, Any]], usage: Any
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": "".join(text)}
    if not text:
        message["content"] = None
    if any(thought):
        message["reasoning"] = "".join(thought)
    if calls:
        message["tool_calls"] = [
            {
                "id": i,
                "type": "function",
                "function": {
                    "name": n,
                    "arguments": a if isinstance(a, str) else json.dumps(a),
                },
            }
            for i, n, a in calls
        ]
    return {"model": model or "", "choices": [{"message": message}], "usage": usage}


def _read_chat(conn: Connection, body: dict[str, Any]) -> dict[str, Any]:
    return body | {"usage": usage_of("chat", body.get("usage"), conn.row)}


def _read_responses(conn: Connection, body: dict[str, Any]) -> dict[str, Any]:
    text, thought, calls = [], [], []
    for item in body["output"]:
        if item["type"] == "message":
            for part in item["content"]:
                if part["type"] == "output_text":
                    text.append(part["text"])
                elif part["type"] == "refusal":
                    raise Unsendable(f"the provider declined: {part.get('refusal', '')[:120]}")
        elif item["type"] == "function_call":
            calls.append((item.get("call_id", ""), item["name"], item["arguments"]))
        elif item["type"] == "reasoning":
            thought += [str(s.get("text") or "") for s in item.get("summary") or ()]
    if not text and not calls and body.get("status") == "incomplete":
        why = (body.get("incomplete_details") or {}).get("reason") or "no reason given"
        raise Unsendable(f"the reply stopped before an answer: {why}")
    return _completion(
        body.get("model"), text, thought, calls, usage_of("responses", body.get("usage"))
    )


def _read_anthropic(conn: Connection, body: dict[str, Any]) -> dict[str, Any]:
    stop = body.get("stop_reason")
    if stop in ("refusal", "schema_enforcement_failed"):
        kind = (body.get("stop_details") or {}).get("category")
        raise Unsendable(f"the provider declined: {stop}{f' ({kind})' if kind else ''}")
    text, thought, calls = [], [], []
    for b in body["content"]:
        if b["type"] == "text":
            text.append(b["text"])
        elif b["type"] == "tool_use":
            calls.append((b["id"], b["name"], b["input"]))
        elif b["type"] in ("thinking", "redacted_thinking"):
            # The text is empty by default. That it thought is still a fact.
            thought.append(b.get("thinking") or "(not shown)")
    return _completion(
        body.get("model"), text, thought, calls, usage_of("anthropic", body.get("usage"))
    )


def _read_gemini(conn: Connection, body: dict[str, Any]) -> dict[str, Any]:
    if not body.get("candidates"):
        why = (body.get("promptFeedback") or {}).get("blockReason") or "no candidates"
        raise Unsendable(f"the provider declined: {why}")
    first = body["candidates"][0]
    text, thought, calls = [], [], []
    for p in (first.get("content") or {}).get("parts") or ():
        if "functionCall" in p:
            c = p["functionCall"]
            calls.append((c.get("id") or "", c["name"], c.get("args") or {}))
        elif "text" in p:
            (thought if p.get("thought") else text).append(p["text"])
    usage = usage_of("gemini", body.get("usageMetadata"))
    if not text and not calls:
        why = first.get("finishReason") or "no reason given"
        if why != "MAX_TOKENS":
            raise Unsendable(f"the reply holds no answer: {why}")
        thought.append("(not shown)")
    return _completion(body.get("modelVersion"), text, thought, calls, usage)


def _read_bedrock(conn: Connection, body: dict[str, Any]) -> dict[str, Any]:
    stop = body.get("stopReason")
    if stop in ("guardrail_intervened", "content_filtered"):
        raise Unsendable(f"the provider declined: {stop}")
    text, thought, calls = [], [], []
    for b in body["output"]["message"]["content"]:
        if "text" in b:
            text.append(b["text"])
        elif "toolUse" in b:
            c = b["toolUse"]
            calls.append((c["toolUseId"], c["name"], c["input"]))
        elif "reasoningContent" in b:
            said = (b["reasoningContent"].get("reasoningText") or {}).get("text")
            thought.append(said or "(not shown)")
    # Converse does not echo a model id, and onpar does not claim one it was not told.
    return _completion("", text, thought, calls, usage_of("bedrock", body.get("usage")))


def _read_cohere(conn: Connection, body: dict[str, Any]) -> dict[str, Any]:
    m = body["message"]
    text, thought = [], []
    for p in m.get("content") or ():
        if p["type"] == "text":
            text.append(p["text"])
        elif p["type"] == "thinking":
            thought.append(p["thinking"])
    calls = [
        (c.get("id") or "", c["function"]["name"], c["function"]["arguments"])
        for c in m.get("tool_calls") or ()
    ]
    return _completion("", text, thought, calls, usage_of("cohere", body.get("usage")))


_READ: dict[str, Callable[[Connection, dict[str, Any]], dict[str, Any]]] = {
    "chat": _read_chat,
    "responses": _read_responses,
    "anthropic": _read_anthropic,
    "gemini": _read_gemini,
    "bedrock": _read_bedrock,
    "cohere": _read_cohere,
}


# --------------------------------------------------------------------------- #
# Streams
# --------------------------------------------------------------------------- #


def _sse(lines: Iterable[bytes]) -> Iterator[dict[str, Any]]:
    """The JSON objects of a server-sent event stream, up to ``[DONE]`` or its end."""
    data: list[str] = []
    for raw in lines:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line and data:
            joined, data = "\n".join(data), []
            if joined.strip() == "[DONE]":
                return
            yield json.loads(joined)
    if data and (joined := "\n".join(data)).strip() != "[DONE]":
        yield json.loads(joined)


#: No Bedrock event is near this. A length field past it is a broken frame, not a buffer
#: to allocate.
_MAX_FRAME = 16 * 1024 * 1024


def _aws_frames(read: Callable[[int], bytes]) -> Iterator[tuple[dict[str, str], bytes]]:
    """The (headers, payload) messages of an ``application/vnd.amazon.eventstream`` body."""

    def exactly(n: int) -> bytes:
        got = b""
        while len(got) < n:
            more = read(n - len(got))
            if not more:
                raise Unsendable("the stream ended inside a message")
            got += more
        return got

    while first := read(1):
        prelude = first + exactly(11)
        total, header_len, crc = struct.unpack(">III", prelude)
        if zlib.crc32(prelude[:8]) != crc or not 16 + header_len <= total <= _MAX_FRAME:
            raise Unsendable("the stream is corrupt: a message's prelude does not check out")
        rest = exactly(total - 12)
        if zlib.crc32(prelude + rest[:-4]) != struct.unpack(">I", rest[-4:])[0]:
            raise Unsendable("the stream is corrupt: a message's checksum does not match")
        yield _aws_headers(rest[:header_len]), rest[header_len:-4]


def _aws_headers(raw: bytes) -> dict[str, str]:
    """The string headers of one message. Every other type is skipped by its length."""
    out: dict[str, str] = {}
    fixed = {0: 0, 1: 0, 2: 1, 3: 2, 4: 4, 5: 8, 8: 8, 9: 16}
    i = 0
    try:
        while i < len(raw):
            n = raw[i]
            name = raw[i + 1 : i + 1 + n].decode()
            kind = raw[i + 1 + n]
            i += 2 + n
            if kind in fixed:
                i += fixed[kind]
                continue
            size = struct.unpack(">H", raw[i : i + 2])[0]
            if kind == 7:
                out[name] = raw[i + 2 : i + 2 + size].decode()
            i += 2 + size
    except (IndexError, struct.error, UnicodeDecodeError) as e:
        raise Unsendable("the stream is corrupt: a message's headers do not parse") from e
    return out


def stream_events(conn: Connection, resp: Any) -> Iterator[tuple[str, Any]]:
    """("text", str) for each piece of the answer, then ("usage", dict) once if it came.

    `resp` is the open response: iterable by line, with ``read(n)``.

    Raises:
        Unsendable: the provider reported an error inside the stream, or it is corrupt.
    """
    try:
        yield from _stream(conn, resp)
    except (KeyError, TypeError, AttributeError, IndexError, json.JSONDecodeError) as e:
        raise Unsendable(f"the stream is not {conn.name}'s documented shape") from e


def _stream(conn: Connection, resp: Any) -> Iterator[tuple[str, Any]]:
    d = conn.dialect
    usage: dict[str, Any] = {}
    if d == "bedrock":
        for headers, payload in _aws_frames(resp.read):
            kind = headers.get(":event-type", "")
            if headers.get(":message-type") != "event":
                what = headers.get(":exception-type") or headers.get(":error-code") or "error"
                raise Unsendable(f"the stream failed: {what}")
            e = json.loads(payload or b"{}")
            if kind == "contentBlockDelta" and (t := e["delta"].get("text")):
                yield "text", t
            elif kind == "metadata":
                usage = e.get("usage") or {}
    else:
        for e in _sse(resp):
            if (err := e.get("error")) or e.get("type") in ("error", "response.failed"):
                err = err or (e.get("response") or {}).get("error") or e
                said = err.get("message") if isinstance(err, dict) else err
                raise Unsendable(f"the stream failed: {str(said)[:200]}")
            kind = e.get("type")
            text = ""
            if d == "chat":
                usage = e.get("usage") or usage
                for c in (e.get("choices") or [])[:1]:
                    text = (c.get("delta") or {}).get("content") or ""
            elif d == "responses":
                if kind == "response.output_text.delta":
                    text = e["delta"]
                elif kind in ("response.completed", "response.incomplete"):
                    usage = e["response"].get("usage") or {}
            elif d == "anthropic":
                if kind == "message_start":
                    usage = dict(e["message"].get("usage") or {})
                elif kind == "message_delta":
                    usage |= {k: v for k, v in (e.get("usage") or {}).items() if v is not None}
                elif kind == "content_block_delta" and e["delta"]["type"] == "text_delta":
                    text = e["delta"]["text"]
            elif d == "gemini":
                usage = e.get("usageMetadata") or usage
                for c in (e.get("candidates") or [])[:1]:
                    for p in (c.get("content") or {}).get("parts") or ():
                        text += "" if p.get("thought") else p.get("text") or ""
            elif d == "cohere":
                if kind == "content-delta":
                    text = e["delta"]["message"]["content"].get("text") or ""
                elif kind == "message-end":
                    usage = e["delta"].get("usage") or {}
            if text:
                yield "text", text
    if usage:
        yield "usage", usage_of(d, usage, conn.row)


# --------------------------------------------------------------------------- #
# AWS signature, version 4
# --------------------------------------------------------------------------- #


def sign(
    url: str,
    payload: bytes,
    *,
    access: str,
    secret: str,
    region: str,
    service: str,
    now: datetime,
    session: str = "",
    method: str = "POST",
    headers: dict[str, str] | None = None,
) -> dict[str, str]:
    """The headers that authenticate one request to AWS.

    https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_sigv-create-signed-request.md
    The path is encoded a second time for the signature, which every service but S3 wants:
    a model id's ``%3A`` is signed as ``%253A``.
    """
    parts = urllib.parse.urlsplit(url)
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    day = stamp[:8]
    signed = {"host": parts.netloc, "x-amz-date": stamp}
    signed |= {k.lower(): " ".join(v.split()) for k, v in (headers or {}).items()}
    if session:
        signed["x-amz-security-token"] = session
    names = ";".join(sorted(signed))
    canonical = "\n".join(
        [
            method,
            urllib.parse.quote(parts.path or "/", safe="/~"),
            parts.query,
            *(f"{k}:{signed[k]}" for k in sorted(signed)),
            "",
            names,
            hashlib.sha256(payload).hexdigest(),
        ]
    )
    scope = f"{day}/{region}/{service}/aws4_request"
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    key = f"AWS4{secret}".encode()
    for step in (day, region, service, "aws4_request"):
        key = hmac.new(key, step.encode(), hashlib.sha256).digest()
    to_sign = f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{digest}"
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    out = {
        "X-Amz-Date": stamp,
        "Authorization": (
            f"AWS4-HMAC-SHA256 Credential={access}/{scope}, SignedHeaders={names}, "
            f"Signature={signature}"
        ),
    }
    return out | ({"X-Amz-Security-Token": session} if session else {})


# --------------------------------------------------------------------------- #
# The matrix
# --------------------------------------------------------------------------- #


def matrix(override: str | Path | None = None) -> list[dict[str, Any]]:
    """What `onpar providers` and the docs page both show. One row per provider."""
    known = prices(override)
    out = []
    for r in providers():
        source = r.get("prices_from", r["id"])
        rows = [p for p in known if p["provider"] in (r["id"], source)]
        out.append(
            {
                "id": r["id"],
                "name": r["name"],
                "chat": True,
                "streaming": True,
                "tools": r["tools"],
                "vision": r["vision"],
                "stream_usage": r["include_usage"] or r["id"] == "openrouter" or None,
                "capture_format": r["capture"],
                "key_env": r["key_env"],
                "settings": r.get("settings", []),
                "endpoint": r["base"] or r.get("needs_endpoint", "") or "worked out from settings",
                "prices": len(rows),
                "prices_verified": sum(1 for p in rows if p["verified"]),
                "status": "tested on stubs only",
                "unconfirmed": r["unconfirmed"],
                "notes": r["notes"],
                "docs": r["docs"],
            }
        )
    return out


def compare(
    q: dict[str, Any], hw: Any, *, name: str, model: str, override: str | Path | None = None
) -> dict[str, Any]:
    """A month at a provider beside the same month on rented and owned machines.

    `q` is what :func:`onpar.app.cost` takes, with ``mtok_in`` and ``mtok_out`` for
    ``mtok``. An unconfirmed price is an unknown month, never a guess.
    """
    from . import app

    try:
        read, written = float(q.get("mtok_in") or 0), float(q["mtok_out"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError("say how many million tokens a month: mtok_in and mtok_out") from e
    if not 0 <= read < 1e9 or not 0 < written < 1e9:
        raise ValueError("million tokens a month must be positive")
    out = app.cost(q | {"mtok": written, "closed": 0}, hw)
    for row in [*out["rented"], *([out["owned"]] if out["owned"] else [])]:
        # Per million *output* tokens, beside a price with two sides, reads as neither.
        row.pop("usd_per_mtok", None)
        row.pop("busy_usd_per_mtok", None)
    row = price(name, model, override)
    title = provider(name)["name"]
    closed: dict[str, Any] = {"provider": name, "name": title, "model": model, "month_usd": None}
    if row is None or row["input"] is None or row["output"] is None:
        closed["missing"] = (row or {}).get("note") or f"onpar has no price for {model} at {title}."
        closed["fix"] = "Give the price you pay in a file, with --prices."
    else:
        month = read * row["input"] + written * row["output"]
        closed |= {
            "month_usd": month,
            "arithmetic": (
                f"{read:g}M input x ${row['input']:g} + {written:g}M output x "
                f"${row['output']:g} = ${month:,.2f}/month"
            ),
            "source": row["source"],
            "verified": row["verified"],
            "yours": bool(row.get("yours")),
            "note": row["note"],
        }
        if long := row.get("long"):
            closed["long"] = (
                f"Requests over {long['over']:,} input tokens cost ${long['input']:g} and "
                f"${long['output']:g} per million, and are not counted here."
            )
    if "missing" in (out["owned"] or {}) and not q.get("paid"):
        out["owned"]["missing"] = (
            "To see this one, give what the machine cost (paid), its power while busy in watts, "
            "and your price for a kWh."
        )
    out["closed"] = closed
    out["basis"] += " Time spent reading prompts is not counted for the machines."
    return out


def demo() -> None:
    """The table holds together, AWS's own signing example matches, a key never prints."""
    ids = [r["id"] for r in providers()]
    assert len(set(ids)) == len(ids)
    for r in providers():
        assert r["dialect"] in _BUILD and r["docs"].startswith("https://"), r["id"]
        assert r["base"] or r.get("settings") or r.get("needs_endpoint"), r["id"]
    for p in prices():
        assert p["provider"] in ids, p
        assert (p["verified"] is None) == (p["input"] is None), p

    # aws-c-auth, tests/aws-signing-test-suite/v4/get-vanilla
    got = sign(
        "https://example.amazonaws.com/",
        b"",
        access="AKIDEXAMPLE",
        secret="wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY",
        region="us-east-1",
        service="service",
        now=datetime(2015, 8, 30, 12, 36, tzinfo=UTC),
        method="GET",
    )
    assert got["Authorization"].endswith(
        "5fa00fa31553b73ebf1942676e86291e8372ff2a2260956d9b8aae1d763fbf31"
    ), got

    conn = Connection(provider("anthropic"), "https://h/v1", "m", {"key": Secret("k-1/2")})
    assert "k-1/2" not in f"{conn} {conn!r} {conn.secrets}"
    assert conn.scrub(r"bad key k-1/2 or k-1\/2") == "bad key (hidden) or (hidden)"
    turn = {"role": "user", "content": "hi"}
    url, payload, headers = conn.request({"model": "m", "messages": [turn], "temperature": 0})
    assert url == "https://h/v1/messages" and headers["x-api-key"] == "k-1/2"
    assert "temperature" not in json.loads(payload) and conn.notes
    assert json.loads(payload)["max_tokens"] == 16000  # Anthropic requires one; ours is said aloud
    print(f"providers: {len(ids)} providers, {len(_table()['prices'])} price rows")
    print("ok")


if __name__ == "__main__":
    demo()
