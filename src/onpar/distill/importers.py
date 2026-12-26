"""Import LLM traces from external observability platforms as onpar capture rows.

All functions are pure (no I/O except :func:`load`). Each record importer
returns a row dict in the shape :func:`~onpar.distill.shape.from_capture_row`
reads, or ``None`` to skip the record, with a reason counted in skip_counts.

Format auto-detection is from the **record shape alone**, never from filename
or file extension.

Verified schemas
----------------
**OpenAI chat completions** (``openai_pair`` format):
    ``{"request": {...chat.completions request...}, "response": {...}}``
    This is the portable escape hatch — produce it from any platform not
    natively supported.
    Source: https://platform.openai.com/docs/api-reference/chat/create

**Anthropic Messages API normalisation**:
    ``system`` / content blocks with ``tool_use`` / ``tool_result`` are
    normalised to the chat shape, mirroring the rules in
    ``onpar-gateway/src/capture/normalize.rs``.
    Source: https://docs.anthropic.com/en/api/messages

**Every provider's own request and reply** (``{"request": ..., "response": ...}``):
    OpenAI Chat Completions and Responses, Anthropic Messages, Gemini and Vertex,
    Bedrock Converse and Cohere v2. Which one is told from the two bodies. Gemini
    and Bedrock name the model in the address, so the record needs a ``model`` too.
    Source: the ``docs`` column of ``onpar/providers.json``.

Logs and exports
----------------
Written from each page on 2026-12-25. None of the pages for Langfuse, Helicone
or LiteLLM shows a whole sample record, so those three are built from their
field lists.

* **OpenAI Batch** — https://developers.openai.com/api/docs/guides/batch
  **Anthropic Message Batches** —
  https://platform.claude.com/docs/en/build-with-claude/batch-processing
  The requests and the results are two files joined by ``custom_id``: put both in one.
* **Bedrock model invocation log** —
  https://docs.aws.amazon.com/bedrock/latest/userguide/model-invocation-logging.html
* **OpenTelemetry GenAI spans** (OTLP JSON) —
  https://github.com/open-telemetry/semantic-conventions-genai
* **LangSmith** ``llm`` runs — https://docs.langchain.com/langsmith/run-data-format
* **Langfuse** generations, both spellings —
  https://langfuse.com/docs/api-and-data-platform/features/export-to-blob-storage
  Where tool schemas are kept is not documented; three places are tried.
* **Helicone** — https://docs.helicone.ai/rest/request/post-v1requestquery-clickhouse
* **LiteLLM** standard logging — https://docs.litellm.ai/docs/proxy/logging_spec

A record that failed at the provider is skipped and counted: it holds no answer.

**Kitaru session export**: NOT IMPLEMENTED.
    The on-disk schema could not be verified from public documentation at
    implementation time (github.com/zenml-io/kitaru, docs.zenml.io/kitaru).
    Use the ``openai_pair`` format as an alternative.

Redaction
---------
Every text field is passed through :func:`onpar.core.redact` before becoming
a row (invariant 4 — redaction happens before persistence, fails closed).

When the compiled extension is absent, :func:`load` raises ``RuntimeError``
naming ``pip install onpar-core`` — unless *unredacted=True* is passed, in
which case it prints a one-line warning and skips redaction.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from ..providers import Connection, Unsendable, providers

__all__ = ["load", "demo"]

# ponytail: plain dict for skip counts — no dataclass for a 2-field counter
SkipCounts = dict[str, int]


def _bump(counts: SkipCounts, reason: str) -> None:
    counts[reason] = counts.get(reason, 0) + 1


# ── Anthropic normalisation ────────────────────────────────────────────────────
# Pure Python mirror of onpar-gateway/src/capture/normalize.rs:
#   messages_request_fields / messages_body_text / messages_body_tool_calls


def _anthropic_system_text(sys_val: Any) -> str:
    if isinstance(sys_val, str):
        return sys_val
    if isinstance(sys_val, list):
        return "\n".join(
            str(b.get("text") or "")
            for b in sys_val
            if isinstance(b, dict) and b.get("type") == "text" and b.get("text")
        )
    return ""


def _tool_result_text(block: dict[str, Any]) -> str:
    content = block.get("content")
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(p.get("text") or "")
            for p in content
            if isinstance(p, dict) and p.get("type") == "text"
        )
    return ""


def _tool_use_to_call(block: dict[str, Any]) -> dict[str, Any]:
    inp = block.get("input") or {}
    return {
        "id": str(block.get("id") or ""),
        "type": "function",
        "function": {
            "name": str(block.get("name") or ""),
            "arguments": json.dumps(inp) if isinstance(inp, dict) else str(inp),
        },
    }


def _anthropic_content_to_messages(role: str, content: Any) -> list[dict[str, Any]]:
    """One Anthropic message's content → zero or more OpenAI-shape messages."""
    if content is None:
        return [{"role": role, "content": ""}]
    if isinstance(content, str):
        return [{"role": role, "content": content}]
    if not isinstance(content, list):
        return []

    has_tool_use = any(isinstance(b, dict) and b.get("type") == "tool_use" for b in content)
    has_tool_result = any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)

    if has_tool_result:
        return [
            {
                "role": "tool",
                "tool_call_id": str(b.get("tool_use_id") or ""),
                "content": _tool_result_text(b),
            }
            for b in content
            if isinstance(b, dict) and b.get("type") == "tool_result"
        ]

    if has_tool_use:
        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and b.get("text"):
                text_parts.append(str(b["text"]))
            elif b.get("type") == "tool_use":
                tool_calls.append(_tool_use_to_call(b))
        m: dict[str, Any] = {"role": "assistant", "tool_calls": tool_calls}
        if text_parts:
            m["content"] = "\n".join(text_parts)
        return [m]

    # plain text blocks
    text = "\n".join(
        str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text"
    )
    return [{"role": role, "content": text}]


def _anthropic_tools_to_openai(tools: list[Any]) -> list[dict[str, Any]]:
    out = []
    for t in tools:
        if not isinstance(t, dict):
            continue
        f: dict[str, Any] = {}
        for key in ("name", "description"):
            if key in t:
                f[key] = t[key]
        if "input_schema" in t:
            f["parameters"] = t["input_schema"]
        out.append({"type": "function", "function": f})
    return out


def _normalize_anthropic_body(
    body: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Anthropic Messages request body → (messages, tools)."""
    msgs: list[dict[str, Any]] = []
    sys_val = body.get("system")
    if sys_val is not None:
        text = _anthropic_system_text(sys_val)
        if text:
            msgs.append({"role": "system", "content": text})
    for msg in body.get("messages") or []:
        if isinstance(msg, dict):
            msgs.extend(
                _anthropic_content_to_messages(str(msg.get("role") or "user"), msg.get("content"))
            )
    raw_tools = body.get("tools")
    tools = _anthropic_tools_to_openai(raw_tools) if isinstance(raw_tools, list) else []
    return msgs, tools


def _anthropic_response_to_parts(
    output: Any,
) -> tuple[str, list[dict[str, Any]]]:
    """Anthropic response body → (text, [{name, arguments}...])."""
    if isinstance(output, str):
        return output, []
    if not isinstance(output, dict):
        return "", []
    content = output.get("content") or []
    if isinstance(content, str):
        return content, []
    if not isinstance(content, list):
        return "", []
    text_parts: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            text_parts.append(str(b.get("text") or ""))
        elif b.get("type") == "tool_use":
            inp = b.get("input") or {}
            tool_calls.append(
                {
                    "name": str(b.get("name") or ""),
                    "arguments": json.dumps(inp) if isinstance(inp, dict) else str(inp),
                }
            )
    return "\n".join(filter(None, text_parts)), tool_calls


# ── Redaction helper ───────────────────────────────────────────────────────────


def _redact_row(row: dict[str, Any]) -> dict[str, Any]:
    """Apply core.redact() to every string anywhere in a row, keys included.

    One recursive walk, like ``store.rs::walk``: content-part arrays, history
    tool calls, tool schemas and the response are all just strings somewhere in
    the tree, so none can be missed by a field list going stale. JSON-encoded
    ``arguments`` are strings and so are redacted as text. Object keys are
    redacted too: a tool-schema property name or a metadata key is free text
    from the trace, and structural keys never match a redaction pattern.

    Raises:
        ValueError: a string could not be scanned in full; :func:`load` drops the row.
    """
    from onpar import core  # lazy — keeps importers importable without the extension

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return core.redact(v)[0] if v else v
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {walk(k): walk(x) for k, x in v.items()}
        return v

    return walk(row)


# ── Format detection ───────────────────────────────────────────────────────────


def _detect_format(rec: dict[str, Any]) -> str | None:
    """Record shape → format name, or None if unrecognised.

    Never inspects the filename — format is entirely determined by record shape.
    """
    if not isinstance(rec, dict):
        return None
    if rec.get("type") == "GENERATION":
        return "langfuse"
    if rec.get("schemaType") == "ModelInvocationLog":
        return "bedrock_log"
    if rec.get("run_type") == "llm" and "inputs" in rec:
        return "langsmith"
    if "request_body" in rec and "response_body" in rec:
        return "helicone"
    if "request" in rec and "response" in rec:
        return "openai_pair" if _pair_dialect(rec) == "chat" else "native_pair"
    if "messages" in rec and "response" in rec:
        return "litellm"
    if "attributes" in rec and "startTimeUnixNano" in rec:
        return "otel"
    return None


# ── Every provider's own bodies ────────────────────────────────────────────────


def _pair_dialect(rec: dict[str, Any]) -> str:
    """Whose request and reply these are, from their shapes. ``chat`` when unsure."""
    req, resp = rec.get("request"), rec.get("response")
    req = req if isinstance(req, dict) else {}
    resp = resp if isinstance(resp, dict) else {}
    if "contents" in req:
        return "gemini"
    if "choices" in resp:
        return "chat"
    if "input" in req:
        return "responses"
    if isinstance(resp.get("output"), dict) or "inferenceConfig" in req:
        return "bedrock"
    if isinstance(resp.get("content"), list):
        return "anthropic"
    if isinstance(resp.get("message"), dict):
        return "cohere"
    return "chat"


def _call(id_: Any, name: Any, args: Any) -> dict[str, Any]:
    args = args if isinstance(args, str) else json.dumps(args or {})
    fn = {"name": str(name or ""), "arguments": args}
    return {"id": str(id_ or ""), "type": "function", "function": fn}


def _turns(
    role: str, text: list[str], images: list[str], calls: list[dict], results: list[tuple]
) -> list[dict[str, Any]]:
    """One native turn as chat messages: its tool results first, then what was said."""
    out: list[dict[str, Any]] = [
        {"role": "tool", "tool_call_id": str(i or ""), "content": t} for i, t in results
    ]
    if images:
        content: Any = [{"type": "text", "text": t} for t in text]
        content += [{"type": "image_url", "image_url": {"url": u}} for u in images]
    else:
        content = "\n".join(text)
    if text or images or calls:
        out.append({"role": role, "content": content} | ({"tool_calls": calls} if calls else {}))
    return out


def _tool(name: Any, description: Any, schema: Any) -> dict[str, Any]:
    fn = {"name": str(name or ""), "description": str(description or "")}
    return {"type": "function", "function": fn | ({"parameters": schema} if schema else {})}


def _said(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def _gemini_request(req: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    def get(d: dict[str, Any], camel: str, snake: str) -> Any:
        return d.get(camel, d.get(snake))  # the REST examples use both spellings

    system = get(req, "systemInstruction", "system_instruction") or {}
    msgs = _turns(
        "system", [p["text"] for p in system.get("parts") or () if "text" in p], [], [], []
    )
    ids: dict[str, str] = {}
    for turn in req["contents"]:
        text, images, calls, results = [], [], [], []
        for p in turn.get("parts") or ():
            if "text" in p:
                text.append(p["text"])
            elif blob := get(p, "inlineData", "inline_data"):
                kind = get(blob, "mimeType", "mime_type")
                images.append(f"data:{kind};base64,{blob['data']}")
            elif c := get(p, "functionCall", "function_call"):
                ids[c["name"]] = c.get("id") or f"call_{c['name']}"
                calls.append(_call(ids[c["name"]], c["name"], c.get("args")))
            elif r := get(p, "functionResponse", "function_response"):
                results.append((r.get("id") or ids.get(r["name"]), _said(r.get("response"))))
            else:
                raise Unsendable(f"a part with {', '.join(p) or 'nothing'} in it")
        role = "assistant" if turn.get("role") == "model" else "user"
        msgs += _turns(role, text, images, calls, results)
    tools = [
        _tool(f["name"], f.get("description"), f.get("parametersJsonSchema", f.get("parameters")))
        for t in req.get("tools") or ()
        for f in get(t, "functionDeclarations", "function_declarations") or ()
    ]
    return msgs, tools


def _bedrock_request(req: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    msgs = _turns("system", [b["text"] for b in req.get("system") or () if "text" in b], [], [], [])
    for turn in req["messages"]:
        text, images, calls, results = [], [], [], []
        for b in turn["content"]:
            if "text" in b:
                text.append(b["text"])
            elif c := b.get("toolUse"):
                calls.append(_call(c["toolUseId"], c["name"], c["input"]))
            elif r := b.get("toolResult"):
                said = [_said(x.get("text", x.get("json"))) for x in r["content"]]
                results.append((r["toolUseId"], "\n".join(said)))
            elif isinstance(raw := (b.get("image") or {}).get("source", {}).get("bytes"), str):
                images.append(f"data:image/{b['image']['format']};base64,{raw}")
            elif "reasoningContent" not in b and "cachePoint" not in b:
                raise Unsendable(f"a block with {', '.join(b) or 'nothing'} in it")
        msgs += _turns(turn["role"], text, images, calls, results)
    specs = [
        t["toolSpec"] for t in (req.get("toolConfig") or {}).get("tools") or () if "toolSpec" in t
    ]
    return msgs, [
        _tool(t["name"], t.get("description"), t["inputSchema"].get("json")) for t in specs
    ]


def _responses_request(req: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    msgs = _turns("system", [req["instructions"]] if req.get("instructions") else [], [], [], [])
    items = req["input"]
    if req.get("previous_response_id") or req.get("conversation"):
        raise Unsendable("the earlier turns are kept at the provider, not in the record")
    for i in [{"role": "user", "content": items}] if isinstance(items, str) else items:
        kind = i.get("type") or "message"
        if kind == "function_call":
            msgs += _turns(
                "assistant", [], [], [_call(i["call_id"], i["name"], i["arguments"])], []
            )
        elif kind == "function_call_output":
            msgs += _turns("user", [], [], [], [(i["call_id"], _said(i["output"]))])
        elif kind == "message":
            content = i["content"]
            parts = [{"text": content}] if isinstance(content, str) else content
            text = [p["text"] for p in parts if "text" in p]
            images = [p["image_url"] for p in parts if p.get("type") == "input_image"]
            msgs += _turns(i["role"], text, images, [], [])
        elif kind != "reasoning":
            raise Unsendable(f"an input item of type {kind}")
    return msgs, [
        _tool(t["name"], t.get("description"), t.get("parameters"))
        for t in req.get("tools") or ()
        if t.get("type") == "function"
    ]


_REQUESTS = {
    "gemini": _gemini_request,
    "bedrock": _bedrock_request,
    "responses": _responses_request,
    "anthropic": _normalize_anthropic_body,
    "cohere": lambda req: (list(req["messages"]), list(req.get("tools") or ())),
}


def _native_row(
    dialect: str, req: dict[str, Any], resp: dict[str, Any], model: Any, id_: Any
) -> dict[str, Any]:
    """One provider's request and reply as a capture row.

    Raises:
        Unsendable: the reply is a refusal or an error, or a part cannot be carried over.
    """
    if dialect == "anthropic" and any(
        b.get("type") in ("image", "document")
        for m in req["messages"]
        if isinstance(m["content"], list)
        for b in m["content"]
    ):
        raise Unsendable("the request holds an image or a document")
    messages, tools = _REQUESTS[dialect](req)
    row = next(r for r in providers() if r["dialect"] == dialect)
    done = Connection(row, "", "").reply(resp)
    said, usage = done["choices"][0]["message"], done["usage"]
    if not messages:
        raise Unsendable("no messages")
    wants = json.dumps([req.get(k) for k in ("text", "output_config", "outputConfig")])
    config = req.get("generationConfig") or req.get("generation_config") or {}
    as_json = "json" in str(config.get("responseMimeType") or config.get("response_mime_type"))
    return {
        "request_id": str(resp.get("id") or resp.get("responseId") or id_ or ""),
        "model": str(model or req.get("model") or done["model"] or "unknown"),
        "messages": messages,
        "response": said["content"] or "",
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "tools": tools,
        "tool_calls": [c["function"] for c in said.get("tool_calls") or ()],
        "response_format": "json_schema"
        if '"json_schema"' in wants
        else "json_object"
        if as_json or '"json_object"' in wants
        else None,
        "latency_ms": None,
    }


def _import_native(rec: dict[str, Any], counts: SkipCounts) -> dict[str, Any] | None:
    """A ``{"request", "response"}`` pair in a provider's own shape."""
    dialect = _pair_dialect(rec)
    try:
        return _native_row(
            dialect, rec["request"], rec["response"], rec.get("model"), rec.get("id")
        )
    except Unsendable as e:
        # Up to the colon is onpar's own words. Past it may quote the record, and this
        # runs before redaction.
        _bump(counts, f"{dialect}: {str(e).partition(':')[0]}")
    except (KeyError, TypeError, AttributeError, IndexError):
        _bump(counts, f"{dialect}: not the documented shape")
    return None


def _as_dict(v: Any) -> Any:
    """A JSON object kept as a string, parsed; anything else as it is."""
    if isinstance(v, str) and v.lstrip()[:1] in ("{", "["):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _import_wrapped(fmt: str, rec: dict[str, Any], counts: SkipCounts) -> dict[str, Any] | None:
    """Helicone, LiteLLM and Bedrock's log: the two bodies, under other names."""
    if fmt == "helicone":
        req, resp, model = rec["request_body"], rec["response_body"], rec.get("request_model")
        id_, ms = rec.get("request_id"), rec.get("delay_ms")
        ok = str(rec.get("response_status") or 200).startswith("2")
    elif fmt == "litellm":
        # The proxy keeps the whole request here when it is told to; the log line does not
        # list tools otherwise.
        full = _as_dict(rec.get("proxy_server_request"))
        req = full if isinstance(full, dict) and "messages" in full else {}
        req = req or {"messages": _as_dict(rec["messages"])}
        params = _as_dict(rec.get("model_parameters"))
        if isinstance(params, dict) and "tools" not in req:
            req["tools"] = params.get("tools")
        resp, model, id_ = rec["response"], rec.get("model"), rec.get("id")
        start, end = rec.get("startTime"), rec.get("endTime")
        both = isinstance(start, (int, float)) and isinstance(end, (int, float))
        ms = (end - start) * 1000 if both else _ms_between(start, end)
        ok = rec.get("status") in (None, "success")
    else:
        req = (rec.get("input") or {}).get("inputBodyJson")
        resp = (rec.get("output") or {}).get("outputBodyJson")
        model, id_, ms = rec.get("modelId"), rec.get("requestId"), None
        ok = "errorCode" not in rec
    if not ok:
        _bump(counts, f"{fmt}: the request failed at the provider")
        return None
    pair = {"request": _as_dict(req), "response": _as_dict(resp), "model": model, "id": id_}
    if not isinstance(pair["request"], dict) or not isinstance(pair["response"], dict):
        _bump(counts, f"{fmt}: no request or reply body")
        return None
    if _pair_dialect(pair) == "chat":
        row = _import_openai_pair(pair, counts)
    else:
        row = _import_native(pair, counts)
    if row is None:
        return None
    if model and row["model"] == "unknown":
        row["model"] = str(model)
    row["request_id"] = row["request_id"] or str(id_ or "")
    row["latency_ms"] = int(ms) if isinstance(ms, (int, float)) and ms >= 0 else None
    return row


def _import_langsmith(rec: dict[str, Any], counts: SkipCounts) -> dict[str, Any] | None:
    """One LangSmith ``llm`` run."""
    if rec.get("error") or rec.get("status") == "error":
        _bump(counts, "langsmith: the request failed at the provider")
        return None
    inputs, outputs = rec.get("inputs") or {}, rec.get("outputs") or {}
    messages = inputs.get("messages")
    if isinstance(messages, list) and messages and isinstance(messages[0], list):
        messages = messages[0]  # LangChain batches, one conversation a run
    said = outputs.get("messages") or [
        (outputs.get("choices") or [{}])[0].get("message") or outputs.get("message") or outputs
    ]
    if not isinstance(messages, list) or not messages or not isinstance(said[-1], dict):
        _bump(counts, "langsmith: no messages")
        return None

    def chat(m: dict[str, Any]) -> dict[str, Any]:
        """A message whose content may hold LangSmith's own tool-call parts."""
        content, calls = m.get("content"), list(m.get("tool_calls") or ())
        if isinstance(content, list):
            made = [p for p in content if isinstance(p, dict) and p.get("type") == "tool_call"]
            calls += [_call(p.get("id"), p.get("name"), p.get("args")) for p in made]
            content = [p for p in content if p not in made]
            if all(isinstance(p, dict) and p.get("type") == "text" for p in content):
                content = "\n".join(str(p.get("text") or "") for p in content)
        return m | {"content": content} | ({"tool_calls": calls} if calls else {})

    extra = rec.get("extra") or {}
    meta = extra.get("metadata") or {}
    params = extra.get("invocation_params") or {}
    row = _import_openai_pair(
        {
            "request": {
                "messages": [chat(m) for m in messages if isinstance(m, dict)],
                "model": meta.get("ls_model_name")
                or extra.get("ls_model_name")
                or params.get("model"),
                "tools": inputs.get("tools") or params.get("tools"),
            },
            "response": {
                "id": rec.get("id"),
                "choices": [{"message": chat(said[-1])}],
                "usage": rec,
            },
        },
        counts,
    )
    return row and row | {"latency_ms": _ms_between(rec.get("start_time"), rec.get("end_time"))}


def _otlp(value: Any) -> Any:
    """An OTLP ``AnyValue`` as plain JSON."""
    if not isinstance(value, dict):
        return value
    if "arrayValue" in value:
        return [_otlp(v) for v in value["arrayValue"].get("values") or ()]
    if "kvlistValue" in value:
        return {kv["key"]: _otlp(kv["value"]) for kv in value["kvlistValue"].get("values") or ()}
    if "intValue" in value:
        return int(value["intValue"])  # 64-bit integers are strings in OTLP JSON
    return next(iter(value.values()), None)


def _otel_message(m: dict[str, Any]) -> list[dict[str, Any]]:
    """One GenAI message (``role`` and ``parts``) as chat messages."""
    text, calls, results = [], [], []
    for p in m.get("parts") or ():
        kind = p.get("type")
        if kind == "text":
            text.append(str(p.get("content") or ""))
        elif kind == "tool_call":
            calls.append(_call(p.get("id"), p.get("name"), p.get("arguments")))
        elif kind == "tool_call_response":
            results.append((p.get("id"), _said(p.get("response", p.get("result")))))
        elif kind != "reasoning":
            raise Unsendable(f"a part of type {kind}")
    return _turns(str(m.get("role") or "user"), text, [], calls, results)


def _import_otel(rec: dict[str, Any], counts: SkipCounts) -> dict[str, Any] | None:
    """One OpenTelemetry GenAI span. Its text is there only when the app chose to record it."""
    a = {kv["key"]: _as_dict(_otlp(kv["value"])) for kv in rec["attributes"]}
    if "error.type" in a:
        _bump(counts, "otel: the request failed at the provider")
        return None
    asked, said = a.get("gen_ai.input.messages"), a.get("gen_ai.output.messages")
    if not asked or not said:
        _bump(counts, "otel: the span holds no messages (content recording was off)")
        return None
    system = a.get("gen_ai.system_instructions")
    try:
        messages = _otel_message({"role": "system", "parts": system}) if system else []
        for m in asked:
            messages += _otel_message(m)
        answer = _otel_message(said[0])[-1]
        tools = [
            _tool(t["name"], t.get("description"), t.get("parameters"))
            for t in a.get("gen_ai.tool.definitions") or ()
        ]
    except Unsendable as e:
        _bump(counts, f"otel: {e}")
        return None
    start, end = int(rec["startTimeUnixNano"]), int(rec.get("endTimeUnixNano") or 0)
    pt, ct = a.get("gen_ai.usage.input_tokens"), a.get("gen_ai.usage.output_tokens")
    return {
        "request_id": str(a.get("gen_ai.response.id") or rec.get("spanId") or ""),
        "model": str(a.get("gen_ai.response.model") or a.get("gen_ai.request.model") or "unknown"),
        "messages": messages,
        "response": answer["content"],
        "prompt_tokens": pt if isinstance(pt, int) else None,
        "completion_tokens": ct if isinstance(ct, int) else None,
        "tools": tools,
        "tool_calls": [c["function"] for c in answer.get("tool_calls") or ()],
        "response_format": "json_object" if a.get("gen_ai.output.type") == "json" else None,
        "latency_ms": (end - start) // 1_000_000 if end > start else None,
    }


def _expand(records: list[Any], counts: SkipCounts) -> Iterator[Any]:
    """Records one per request: OTLP files opened up, batch files joined by their id."""
    asked: dict[str, dict[str, Any]] = {}
    answered: dict[str, dict[str, Any]] = {}
    for rec in records:
        if not isinstance(rec, dict):
            yield rec
        elif isinstance(rec.get("resourceSpans"), list):
            for r in rec["resourceSpans"]:
                for scope in r.get("scopeSpans") or ():
                    for span in scope.get("spans") or ():
                        keys = {kv.get("key") for kv in span.get("attributes") or ()}
                        if "gen_ai.request.model" in keys or "gen_ai.input.messages" in keys:
                            yield span
        elif "custom_id" in rec and ("body" in rec or "params" in rec):
            asked[rec["custom_id"]] = rec.get("body") or rec["params"]
        elif "custom_id" in rec and ("response" in rec or "result" in rec):
            answered[rec["custom_id"]] = rec
        else:
            yield rec
    for id_, rec in answered.items():
        result = rec.get("result") or {}
        body = result.get("message") or (rec.get("response") or {}).get("body")
        status = (rec.get("response") or {}).get("status_code", 200)
        if id_ not in asked:
            _bump(counts, "batch: a result whose request is not in the file")
        elif not isinstance(body, dict) or status != 200:
            _bump(counts, "batch: the request failed at the provider")
        else:
            yield {"request": asked[id_], "response": body, "id": id_}
    for _ in asked.keys() - answered.keys():
        _bump(counts, "batch: a request whose result is not in the file")


# ── Langfuse importer ──────────────────────────────────────────────────────────


def _ms_between(start: Any, end: Any) -> int | None:
    if not (start and end):
        return None
    try:
        t0 = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        t1 = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
        return max(0, int((t1 - t0).total_seconds() * 1000))
    except (ValueError, OverflowError):
        return None


def _import_langfuse(rec: dict[str, Any], counts: SkipCounts) -> dict[str, Any] | None:
    """Import one Langfuse GENERATION observation.

    See module docstring for field-level verification status.
    """
    # The blob export spells its fields in snake_case and may keep both as JSON text.
    raw_input = _as_dict(rec.get("input"))
    raw_output = _as_dict(rec.get("output"))
    model = str(rec.get("model") or rec.get("provided_model_name") or "unknown")

    messages: list[dict[str, Any]] = []
    tools: list[dict[str, Any]] = []
    is_anthropic_shaped = False

    if isinstance(raw_input, list):
        # Already an OpenAI-style messages array
        messages = [m for m in raw_input if isinstance(m, dict)]
    elif isinstance(raw_input, dict):
        # Anthropic-shaped when it has a 'system' key: must be checked before
        # 'messages', because Anthropic request bodies have both and the system
        # prompt is in a top-level 'system' field that the 'messages' branch
        # would silently ignore.
        if "system" in raw_input:
            is_anthropic_shaped = True
            messages, tools = _normalize_anthropic_body(raw_input)
        elif "messages" in raw_input:
            msgs_val = raw_input["messages"]
            if isinstance(msgs_val, list):
                messages = [m for m in msgs_val if isinstance(m, dict)]
            # tools nested in the input wrapper
            inp_tools = raw_input.get("tools")
            if isinstance(inp_tools, list):
                tools = [t for t in inp_tools if isinstance(t, dict)]
        else:
            # Generic dict — treat it as a single user message
            messages = [{"role": "user", "content": json.dumps(raw_input)}]
    elif isinstance(raw_input, str):
        messages = [{"role": "user", "content": raw_input}]
    elif raw_input is None:
        _bump(counts, "langfuse: missing input")
        return None
    else:
        _bump(counts, "langfuse: unrecognised input shape")
        return None

    # Tools in other locations (UNVERIFIED field names — see module docstring)
    if not tools:
        for container in (
            {"tools": [_as_dict(t) for t in rec.get("tool_definitions") or ()] or None},
            _as_dict(rec.get("metadata")),
            rec.get("modelParameters"),
        ):
            if isinstance(container, dict):
                candidate = container.get("tools")
                if isinstance(candidate, list):
                    tools = [t for t in candidate if isinstance(t, dict)]
                    break

    if not messages:
        _bump(counts, "langfuse: no messages resolved from input")
        return None

    # Output → response text + tool_calls
    response_text = ""
    tool_calls: list[dict[str, Any]] = []

    if is_anthropic_shaped:
        response_text, tool_calls = _anthropic_response_to_parts(raw_output)
    elif isinstance(raw_output, str):
        response_text = raw_output
    elif isinstance(raw_output, dict):
        # Could be an Anthropic-shaped response (content list) or OpenAI message dict
        content_val = raw_output.get("content")
        if isinstance(content_val, list):
            response_text, tool_calls = _anthropic_response_to_parts(raw_output)
        else:
            response_text = str(content_val or "")
            tc_list = raw_output.get("tool_calls")
            if isinstance(tc_list, list):
                for tc in tc_list:
                    if isinstance(tc, dict):
                        fn = tc.get("function") or {}
                        name = str(fn.get("name") or tc.get("name") or "")
                        args = str(fn.get("arguments") or tc.get("arguments") or "")
                        if name:
                            tool_calls.append({"name": name, "arguments": args})
    elif raw_output is None:
        pass  # no-op response, valid for tool-call-only outputs
    else:
        _bump(counts, "langfuse: unrecognised output shape")
        return None

    # Token counts — accept both Langfuse spellings
    # (usage.input/output verified; promptTokens/completionTokens UNVERIFIED)
    usage = rec.get("usage") or rec.get("usageDetails") or _as_dict(rec.get("usage_details")) or {}
    pt = usage.get("input") or usage.get("promptTokens") or usage.get("prompt_tokens")
    ct = usage.get("output") or usage.get("completionTokens") or usage.get("completion_tokens")

    return {
        "request_id": str(rec.get("id") or rec.get("traceId") or ""),
        "model": model,
        "messages": messages,
        "response": response_text,
        "prompt_tokens": int(pt) if isinstance(pt, (int, float)) else None,
        "completion_tokens": int(ct) if isinstance(ct, (int, float)) else None,
        "tools": tools,
        "tool_calls": tool_calls,
        "response_format": None,
        "latency_ms": _ms_between(
            rec.get("startTime") or rec.get("start_time"), rec.get("endTime") or rec.get("end_time")
        ),
    }


# ── OpenAI request/response pair importer ─────────────────────────────────────


def _import_openai_pair(rec: dict[str, Any], counts: SkipCounts) -> dict[str, Any] | None:
    """Import an OpenAI-compatible request/response pair.

    Shape: ``{"request": {...chat.completions...}, "response": {...}}``
    This is the recommended portable format for platforms not natively supported.
    """
    request = rec.get("request")
    response = rec.get("response")
    if not isinstance(request, dict) or not isinstance(response, dict):
        _bump(counts, "openai_pair: request or response is not a dict")
        return None

    messages = request.get("messages")
    if not isinstance(messages, list):
        _bump(counts, "openai_pair: request.messages missing or not a list")
        return None
    messages = [m for m in messages if isinstance(m, dict)]

    tools = request.get("tools") or []
    if not isinstance(tools, list):
        tools = []
    tools = [t for t in tools if isinstance(t, dict)]

    # response_format: "json_object", "json_schema", etc.
    rf = request.get("response_format")
    if isinstance(rf, dict):
        rf = rf.get("type") or None
    elif not isinstance(rf, str):
        rf = None

    # Extract the assistant reply from choices[0].message
    choices = response.get("choices") or []
    message: dict[str, Any] = {}
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message") or {}

    response_text = str(message.get("content") or "")

    # tool_calls in the response message
    tool_calls: list[dict[str, Any]] = []
    tc_list = message.get("tool_calls")
    if isinstance(tc_list, list):
        for tc in tc_list:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "")
            args = str(fn.get("arguments") or "")
            if name:
                tool_calls.append({"name": name, "arguments": args})

    usage = response.get("usage") or {}
    pt = usage.get("prompt_tokens")
    ct = usage.get("completion_tokens")

    model = str(request.get("model") or response.get("model") or "unknown")
    req_id = str(response.get("id") or request.get("id") or "")

    return {
        "request_id": req_id,
        "model": model,
        "messages": messages,
        "response": response_text,
        "prompt_tokens": int(pt) if isinstance(pt, (int, float)) else None,
        "completion_tokens": int(ct) if isinstance(ct, (int, float)) else None,
        "tools": tools,
        "tool_calls": tool_calls,
        "response_format": rf,
        "latency_ms": None,
    }


# ── Top-level loader ───────────────────────────────────────────────────────────


def _parse_file(path: str | Path) -> list[Any]:
    """Read a JSONL or JSON file, returning a list of records.

    JSON arrays (pretty-printed or compact) and JSONL are both handled.
    Detection is from content, not filename: a file starting with ``[`` is
    tried as a JSON array first; otherwise each non-empty line is parsed as
    a separate JSON object.
    """
    text = Path(path).read_text(encoding="utf-8").strip()
    if not text:
        return []
    # JSON array: try first when the content starts with '[' — avoids the
    # JSONL path treating `[{...}, {...}]` as one record that is a list.
    if text.startswith("["):
        try:
            result = json.loads(text)
            if isinstance(result, list):
                return result
        except json.JSONDecodeError:
            pass  # not a valid JSON array; try JSONL
    # JSONL: one JSON object per non-empty line
    records: list[Any] = []
    errors = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            errors += 1
    if errors and not records:
        # Last resort: try parsing the whole thing as a single JSON value
        records = [json.loads(text)]
        if not isinstance(records, list):
            records = [records]
    return records


def load(path: str | Path, *, unredacted: bool = False) -> tuple[list[dict[str, Any]], SkipCounts]:
    """Load a trace export file as onpar capture rows.

    Reads JSONL (one record per line) or a JSON array. Format is auto-detected
    from each record's shape. Returns (rows, skip_counts).

    Raises:
        RuntimeError: the compiled extension is absent and *unredacted* is False
            — invariant 4, fails closed.
        json.JSONDecodeError: the file is not valid JSON or JSONL.
        OSError: the file cannot be read.
    """
    from onpar import core

    if not unredacted and not core.available():
        raise RuntimeError(
            f"importing traces requires the compiled redactor "
            f"({core.why_unavailable()}). "
            "Pass unredacted=True to skip redaction, or run: pip install onpar-core"
        )

    if unredacted:
        print(
            "  WARNING: --unredacted — the eval set will contain unredacted text "
            "and must not leave this machine.",
            file=sys.stderr,
        )

    records = _parse_file(path)
    counts: SkipCounts = {}
    rows: list[dict[str, Any]] = []

    for rec in _expand(records, counts):
        if not isinstance(rec, dict):
            _bump(counts, "not a JSON object")
            continue

        fmt = _detect_format(rec)
        if fmt is None:
            _bump(counts, "unrecognised format")
            continue

        try:
            if fmt == "langfuse":
                row = _import_langfuse(rec, counts)
            elif fmt == "openai_pair":
                row = _import_openai_pair(rec, counts)
            elif fmt == "native_pair":
                row = _import_native(rec, counts)
            elif fmt == "langsmith":
                row = _import_langsmith(rec, counts)
            elif fmt == "otel":
                row = _import_otel(rec, counts)
            else:
                row = _import_wrapped(fmt, rec, counts)
        except (KeyError, TypeError, AttributeError, IndexError, ValueError):
            _bump(counts, f"{fmt}: not the documented shape")
            continue

        if row is None:
            continue

        if not unredacted:
            try:
                row = _redact_row(row)
            except ValueError:
                # Fails closed (invariant 4): a row that cannot be redacted is dropped.
                _bump(counts, "redaction failed")
                continue

        rows.append(row)

    return rows, counts


# ── Self-check ─────────────────────────────────────────────────────────────────


def demo() -> None:
    """Assert-based self-check: run with `python -m onpar.distill.importers`."""
    # ── Format detection ──────────────────────────────────────────────────────
    assert _detect_format({"type": "GENERATION", "id": "x"}) == "langfuse"
    assert _detect_format({"request": {}, "response": {}}) == "openai_pair"
    assert _detect_format({"foo": "bar"}) is None
    assert _detect_format("not a dict") is None  # type: ignore[arg-type]

    # ── Anthropic normalisation ───────────────────────────────────────────────
    # system string
    assert _anthropic_system_text("Be helpful.") == "Be helpful."
    # system block list
    blocks = [{"type": "text", "text": "A"}, {"type": "image"}, {"type": "text", "text": "B"}]
    assert _anthropic_system_text(blocks) == "A\nB"

    # tool_use block → OpenAI tool_call
    msgs = _anthropic_content_to_messages(
        "assistant",
        [{"type": "tool_use", "id": "tu1", "name": "search", "input": {"q": "hi"}}],
    )
    assert len(msgs) == 1 and msgs[0]["role"] == "assistant"
    tc = msgs[0]["tool_calls"][0]
    assert tc["function"]["name"] == "search"
    assert json.loads(tc["function"]["arguments"])["q"] == "hi"

    # tool_result blocks → separate role:tool messages
    msgs = _anthropic_content_to_messages(
        "user",
        [
            {"type": "tool_result", "tool_use_id": "tu1", "content": "result A"},
            {"type": "tool_result", "tool_use_id": "tu2", "content": "result B"},
        ],
    )
    assert len(msgs) == 2
    assert msgs[0]["role"] == "tool" and msgs[0]["tool_call_id"] == "tu1"

    # ── Langfuse importer ─────────────────────────────────────────────────────
    counts: SkipCounts = {}

    # Messages list input
    lf_rec = {
        "type": "GENERATION",
        "id": "obs1",
        "traceId": "tr1",
        "model": "gpt-4",
        "input": [{"role": "user", "content": "hello"}],
        "output": "Hi there",
        "usage": {"input": 10, "output": 5},
        "startTime": "2024-01-01T00:00:00.000Z",
        "endTime": "2024-01-01T00:00:01.000Z",
    }
    row = _import_langfuse(lf_rec, counts)
    assert row is not None
    assert row["request_id"] == "obs1"
    assert row["model"] == "gpt-4"
    assert row["messages"] == [{"role": "user", "content": "hello"}]
    assert row["response"] == "Hi there"
    assert row["prompt_tokens"] == 10
    assert row["latency_ms"] == 1000

    # Dict input with messages key
    lf_rec2 = {
        "type": "GENERATION",
        "id": "obs2",
        "model": "claude-3",
        "input": {"messages": [{"role": "user", "content": "translate"}]},
        "output": "hola",
        "usage": {"promptTokens": 8, "completionTokens": 2},
    }
    row2 = _import_langfuse(lf_rec2, {})
    assert row2 is not None
    assert row2["prompt_tokens"] == 8  # alternate spelling (UNVERIFIED field)

    # Skipped: missing input
    bad = {"type": "GENERATION", "id": "x", "model": "m"}
    r = _import_langfuse(bad, counts)
    assert r is None
    assert counts.get("langfuse: missing input", 0) == 1

    # ── OpenAI pair importer ──────────────────────────────────────────────────
    oai_rec = {
        "request": {
            "model": "gpt-4o",
            "messages": [{"role": "user", "content": "summarise"}],
            "tools": [{"type": "function", "function": {"name": "fetch"}}],
        },
        "response": {
            "id": "chatcmpl-1",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Here is the summary.",
                        "tool_calls": [
                            {
                                "id": "tc1",
                                "type": "function",
                                "function": {"name": "fetch", "arguments": '{"url":"x"}'},
                            }
                        ],
                    }
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10},
        },
    }
    row3 = _import_openai_pair(oai_rec, {})
    assert row3 is not None
    assert row3["model"] == "gpt-4o"
    assert row3["messages"][0]["content"] == "summarise"
    assert row3["prompt_tokens"] == 20
    assert row3["tool_calls"][0]["name"] == "fetch"
    assert row3["response_format"] is None

    # ── Skipped records counting ──────────────────────────────────────────────
    counts2: SkipCounts = {}
    _import_openai_pair({"request": "not a dict", "response": {}}, counts2)
    assert counts2.get("openai_pair: request or response is not a dict") == 1

    # ── _parse_file handles both JSONL and JSON array ─────────────────────────
    import tempfile

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".jsonl", delete=False, encoding="utf-8"
    ) as f:
        for rec in [lf_rec, lf_rec2]:
            f.write(json.dumps(rec) + "\n")
        jsonl_path = f.name
    records_from_jsonl = _parse_file(jsonl_path)
    assert len(records_from_jsonl) == 2

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump([lf_rec], f)
        json_path = f.name
    records_from_json = _parse_file(json_path)
    assert len(records_from_json) == 1

    print("importers: ok")


if __name__ == "__main__":  # pragma: no cover
    demo()
    sys.exit(0)
