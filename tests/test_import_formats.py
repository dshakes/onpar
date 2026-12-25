"""Every provider's own bodies and every platform's log, through the one importer.

Records are written from the pages named in ``onpar/distill/importers.py``. Langfuse,
Helicone and LiteLLM show no whole sample record, so theirs follow the field lists.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from onpar import core
from onpar.distill.importers import load

CHAT_REQ = {"model": "gpt-x", "messages": [{"role": "user", "content": "hi"}]}
CHAT_RESP = {
    "id": "r1",
    "choices": [{"message": {"role": "assistant", "content": "yo"}}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 2},
}
CLAUDE_REQ = {
    "model": "claude-x",
    "max_tokens": 9,
    "system": "Be brief.",
    "messages": [{"role": "user", "content": "hi"}],
}
CLAUDE_RESP = {
    "id": "r1",
    "stop_reason": "end_turn",
    "content": [{"type": "text", "text": "yo"}],
    "usage": {"input_tokens": 3, "output_tokens": 2},
}
CONVERSE_REQ = {
    "system": [{"text": "Be brief."}],
    "messages": [
        {"role": "user", "content": [{"text": "hi"}]},
        {
            "role": "assistant",
            "content": [{"toolUse": {"toolUseId": "t1", "name": "f", "input": {"a": 1}}}],
        },
        {
            "role": "user",
            "content": [{"toolResult": {"toolUseId": "t1", "content": [{"text": "7"}]}}],
        },
    ],
    "toolConfig": {
        "tools": [{"toolSpec": {"name": "f", "inputSchema": {"json": {"type": "object"}}}}]
    },
}
CONVERSE_RESP = {
    "output": {"message": {"role": "assistant", "content": [{"text": "yo"}]}},
    "stopReason": "end_turn",
    "usage": {"inputTokens": 3, "outputTokens": 2, "totalTokens": 5},
}


def attr(key, value):
    kind = "intValue" if isinstance(value, int) else "stringValue"
    return {"key": key, "value": {kind: str(value)}}


OTEL = {
    "resourceSpans": [
        {
            "scopeSpans": [
                {
                    "spans": [
                        {"name": "GET /", "attributes": [], "startTimeUnixNano": "1"},
                        {
                            "spanId": "s1",
                            "startTimeUnixNano": "1000000000",
                            "endTimeUnixNano": "1250000000",
                            "attributes": [
                                attr("gen_ai.request.model", "m"),
                                attr("gen_ai.usage.input_tokens", 3),
                                attr("gen_ai.usage.output_tokens", 2),
                                attr(
                                    "gen_ai.input.messages",
                                    json.dumps(
                                        [
                                            {
                                                "role": "user",
                                                "parts": [{"type": "text", "content": "hi"}],
                                            }
                                        ]
                                    ),
                                ),
                                attr(
                                    "gen_ai.output.messages",
                                    json.dumps(
                                        [
                                            {
                                                "role": "assistant",
                                                "parts": [{"type": "text", "content": "yo"}],
                                            }
                                        ]
                                    ),
                                ),
                            ],
                        },
                    ]
                }
            ]
        }
    ]
}

RECORDS = {
    "anthropic": [{"request": CLAUDE_REQ, "response": CLAUDE_RESP}],
    "bedrock": [{"request": CONVERSE_REQ, "response": CONVERSE_RESP, "model": "m"}],
    "gemini": [
        {
            "model": "g",
            "request": {
                "system_instruction": {"parts": [{"text": "Be brief."}]},
                "contents": [{"role": "user", "parts": [{"text": "hi"}]}],
            },
            "response": {
                "candidates": [{"content": {"parts": [{"text": "yo"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 2},
            },
        }
    ],
    "responses": [
        {
            "request": {"model": "o", "instructions": "Be brief.", "input": "hi"},
            "response": {
                "id": "r",
                "output": [{"type": "message", "content": [{"type": "output_text", "text": "yo"}]}],
                "usage": {"input_tokens": 3, "output_tokens": 2},
            },
        }
    ],
    "cohere": [
        {
            "request": CHAT_REQ,
            "response": {
                "id": "r",
                "message": {"role": "assistant", "content": [{"type": "text", "text": "yo"}]},
                "usage": {"tokens": {"input_tokens": 3, "output_tokens": 2}},
            },
        }
    ],
    "openai-batch": [
        {"custom_id": "a", "method": "POST", "url": "/v1/chat/completions", "body": CHAT_REQ},
        {"id": "b", "custom_id": "a", "response": {"status_code": 200, "body": CHAT_RESP}},
    ],
    "anthropic-batch": [
        {"custom_id": "a", "params": CLAUDE_REQ},
        {"custom_id": "a", "result": {"type": "succeeded", "message": CLAUDE_RESP}},
    ],
    "bedrock-log": [
        {
            "schemaType": "ModelInvocationLog",
            "requestId": "q",
            "operation": "Converse",
            "modelId": "m",
            "input": {"inputBodyJson": CONVERSE_REQ, "inputTokenCount": 3},
            "output": {"outputBodyJson": CONVERSE_RESP, "outputTokenCount": 2},
        }
    ],
    "helicone": [
        {
            "request_id": "q",
            "request_model": "gpt-x",
            "request_body": CHAT_REQ,
            "response_body": CHAT_RESP,
            "response_status": 200,
            "delay_ms": 250,
        }
    ],
    "litellm": [
        {
            "id": "q",
            "status": "success",
            "model": "gpt-x",
            "messages": CHAT_REQ["messages"],
            "response": CHAT_RESP,
            "startTime": 10.0,
            "endTime": 10.25,
        }
    ],
    "langsmith": [
        {
            "id": "q",
            "run_type": "llm",
            "inputs": {"messages": CHAT_REQ["messages"]},
            "outputs": {"messages": [{"role": "assistant", "content": "yo"}]},
            "prompt_tokens": 3,
            "completion_tokens": 2,
            "start_time": "2026-01-01T00:00:00Z",
            "end_time": "2026-01-01T00:00:00.250Z",
        }
    ],
    "langfuse-blob": [
        {
            "id": "q",
            "type": "GENERATION",
            "provided_model_name": "gpt-x",
            "input": json.dumps(CHAT_REQ["messages"]),
            "output": json.dumps({"role": "assistant", "content": "yo"}),
            "usage_details": {"input": 3, "output": 2, "total": 5},
            "start_time": "2026-01-01T00:00:00Z",
            "end_time": "2026-01-01T00:00:00.250Z",
        }
    ],
    "otel": [OTEL],
}


def write(tmp_path: Path, records: list) -> Path:
    f = tmp_path / "t.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in records))
    return f


@pytest.mark.parametrize("name", sorted(RECORDS))
def test_a_documented_record_becomes_one_row(tmp_path, name):
    rows, skipped = load(write(tmp_path, RECORDS[name]), unredacted=True)
    assert len(rows) == 1 and not skipped, skipped
    row = rows[0]
    assert row["response"] == "yo"
    assert (row["prompt_tokens"], row["completion_tokens"]) == (3, 2)
    said = [(m["role"], m["content"]) for m in row["messages"]]
    assert ("user", "hi") in said
    if "Be brief." in json.dumps(RECORDS[name]):
        assert said[0] == ("system", "Be brief.")
    if name in ("helicone", "litellm", "langsmith", "langfuse-blob", "otel"):
        assert row["latency_ms"] == 250


def test_a_converse_tool_round_trip_keeps_its_ids(tmp_path):
    row = load(write(tmp_path, RECORDS["bedrock"]), unredacted=True)[0][0]
    assert row["messages"][2]["tool_calls"][0]["id"] == "t1"
    assert row["messages"][3] == {"role": "tool", "tool_call_id": "t1", "content": "7"}
    assert row["tools"][0]["function"]["parameters"] == {"type": "object"}


def test_what_holds_no_answer_is_skipped_and_counted_without_quoting_it(tmp_path):
    refused = CLAUDE_RESP | {"content": [], "stop_reason": "refusal"}
    pixel = {"type": "image", "source": {"type": "url", "url": "https://h/SECRET.png"}}
    image = CLAUDE_REQ | {"messages": [{"role": "user", "content": [pixel]}]}
    records = [
        {"request": CLAUDE_REQ, "response": refused},
        {"request": image, "response": CLAUDE_RESP},
        RECORDS["helicone"][0] | {"response_status": 500},
        {"custom_id": "lonely", "response": {"status_code": 200, "body": CHAT_RESP}},
        {"request": {"contents": "SECRET"}, "response": {}},
        {"run_type": "llm", "inputs": "SECRET", "outputs": 3},
    ]
    rows, skipped = load(write(tmp_path, records), unredacted=True)
    assert not rows and sum(skipped.values()) == len(records), skipped
    assert "SECRET" not in str(skipped)


@pytest.mark.parametrize("name", sorted(RECORDS))
def test_every_format_goes_through_redaction_and_fails_closed(tmp_path, monkeypatch, name):
    monkeypatch.setattr(core, "available", lambda: True)
    monkeypatch.setattr(core, "redact", lambda s: (s.replace("hi", "[X]"), 1))
    rows, _ = load(write(tmp_path, RECORDS[name]))
    assert "[X]" in json.dumps(rows) and '"hi"' not in json.dumps(rows)

    def broken(s):
        raise ValueError("cannot scan")

    monkeypatch.setattr(core, "redact", broken)
    rows, skipped = load(write(tmp_path, RECORDS[name]))
    assert not rows and skipped == {"redaction failed": 1}
