"""The provider layer, against local servers that replay each provider's documented reply.

No test here can reach a paid API or a real key: every connection is given a loopback
address, the environment is cleared of every variable a provider reads, and the keychain
lookup is replaced.
"""

from __future__ import annotations

import binascii
import json
import struct
import threading
import traceback
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from onpar import cli, providers
from onpar.prove.collect import check, collect, endpoint_judge, exit_code_for
from onpar.prove.graders import EvalItem
from onpar.prove.judge import Comparison

FIXTURES = sorted((Path(__file__).parent / "fixtures" / "providers").glob("*.json"))
KEY = "sk-NOT/a+real=key-0123456789"
#: The reply each request shape is answered with.
REPLY = {
    "chat": "chat_text",
    "responses": "responses_text",
    "anthropic": "anthropic_text",
    "gemini": "gemini_tool",
    "bedrock": "bedrock_text",
    "cohere": "cohere_tool",
}
PATHS = {
    "chat": "/chat/completions",
    "responses": "/responses",
    "anthropic": "/messages",
    "gemini": "/models/a%3Amodel:generateContent",
    "bedrock": "/model/a%3Amodel/converse",
    "cohere": "/chat",
}
ALL = [r["id"] for r in providers.providers()]


def fixture(name: str) -> dict[str, Any]:
    return next(json.loads(p.read_text()) for p in FIXTURES if p.stem == name)


@pytest.fixture(autouse=True)
def no_real_credentials(monkeypatch):
    for row in providers.providers():
        for name in (*row["key_env"], *row.get("settings", ())):
            monkeypatch.delenv(name, raising=False)
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SESSION_TOKEN", "AWS_DEFAULT_REGION", "ONPAR_PRICES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(providers, "_keychain", lambda name: "")


@pytest.fixture
def server():
    """A local stand-in. `server.answer` is (status, headers, bytes) or a function of the body."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            srv.seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
            answer = srv.answer(body) if callable(srv.answer) else srv.answer
            status, headers, raw = answer
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.seen, srv.answer = [], (200, {}, b"{}")
    srv.base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def connect(monkeypatch, name: str, base: str) -> providers.Connection:
    """A connection to the stand-in, holding a made-up key."""
    row = providers.provider(name)
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    if name == "bedrock":
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIDEXAMPLE")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", KEY)
    else:
        monkeypatch.setenv(row["key_env"][0], KEY)
    return providers.connect(name, "a:model", base)


def item(**k: Any) -> EvalItem:
    return EvalItem("i0", "c", "hi", baseline="", candidate="", **k)


# ── replies ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_a_documented_reply_is_read(path):
    doc = json.loads(path.read_text())
    want = doc["expect"]
    assert doc["source"].startswith("https://")
    row = next(r for r in providers.providers() if r["dialect"] == want["dialect"])
    got = providers.Connection(row, "https://h", "m").reply(doc["reply"])
    message = got["choices"][0]["message"]
    assert (message["content"] or "") == want["text"]
    calls = message.get("tool_calls") or []
    assert [c["function"]["name"] for c in calls] == want["tools"]
    for c in calls:
        assert isinstance(json.loads(c["function"]["arguments"]), dict)
    assert got["usage"].get("prompt_tokens") == want["prompt"]
    assert got["usage"].get("completion_tokens") == want["completion"]


@pytest.mark.parametrize("name", ALL)
def test_every_provider_collects_end_to_end(server, monkeypatch, tmp_path, name):
    conn = connect(monkeypatch, name, server.base)
    doc = fixture(REPLY[conn.dialect])
    server.answer = (200, {}, json.dumps(doc["reply"]).encode())
    ledger = tmp_path / "l.jsonl"
    got = collect([item()], model="a:model", side="baseline", via=conn, resume=ledger)

    assert not got.failures, got.render()
    assert got.items[0].baseline == doc["expect"]["text"]
    assert got.replies[0].prompt_tokens == doc["expect"]["prompt"]
    path, headers, body = server.seen[0]
    assert path == PATHS[conn.dialect]
    # Exactly one of the documented ways to authenticate, and the key nowhere else.
    kind = conn.row.get("auth")
    if name == "bedrock":
        assert "/us-east-1/bedrock/aws4_request" in headers["authorization"]
        assert KEY not in str(headers)
    elif conn.dialect == "anthropic":
        assert headers["x-api-key"] == KEY
        assert headers["anthropic-version"] == "2026-10-21"
        assert body["max_tokens"] and "temperature" not in body
    elif conn.dialect == "gemini" and kind != "bearer":
        assert headers["x-goog-api-key"] == KEY
    elif kind == "api-key":
        assert headers["api-key"] == KEY
    else:
        assert headers["authorization"] == f"Bearer {KEY}"
    if conn.dialect == "responses":
        assert body["store"] is False, "the API keeps replies unless told not to"
    assert KEY not in json.dumps(body) + path
    assert KEY not in got.render() + repr(got) + repr(conn) + ledger.read_text()


def test_a_ledger_does_not_mix_two_providers_at_one_address(server, monkeypatch, tmp_path):
    ledger = tmp_path / "l.jsonl"
    for name in ("openai", "openai-responses"):
        conn = connect(monkeypatch, name, server.base)
        reply = fixture(REPLY[conn.dialect])["reply"]
        server.answer = (200, {}, json.dumps(reply).encode())
        collect([item()], model="a:model", via=conn, resume=ledger)
    assert len(server.seen) == 2


# ── requests ──────────────────────────────────────────────────────────────────

PIXEL = "data:image/png;base64,iVBORw0KGgo="
CONVERSATION = {
    "model": "m",
    "temperature": 0.0,
    "max_tokens": 64,
    "messages": [
        {"role": "system", "content": "Be brief."},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "What is this?"},
                {"type": "image_url", "image_url": {"url": PIXEL}},
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "look", "arguments": '{"x": 1}'},
                },
                {
                    "id": "c2",
                    "type": "function",
                    "function": {"name": "look", "arguments": '{"x": 2}'},
                },
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "a cat"},
        {"role": "tool", "tool_call_id": "c2", "content": "a dog"},
    ],
    "tools": [
        {
            "type": "function",
            "function": {
                "name": "look",
                "description": "d",
                "parameters": {"type": "object", "properties": {"x": {"type": "integer"}}},
            },
        }
    ],
    "response_format": {
        "type": "json_schema",
        "json_schema": {"name": "n", "schema": {"type": "object", "properties": {}}},
    },
}


def built(dialect: str, body: dict[str, Any] = CONVERSATION) -> tuple[dict, providers.Connection]:
    row = next(r for r in providers.providers() if r["dialect"] == dialect)
    conn = providers.Connection(
        row, "https://h", "m", {"key": providers.Secret(KEY)}, region="us-east-1"
    )
    return json.loads(conn.request(body)[1]), conn


@pytest.mark.parametrize("dialect", sorted(REPLY))
def test_no_part_of_the_question_is_lost(dialect):
    out, _ = built(dialect)
    flat = json.dumps(out)
    for piece in ("Be brief.", "What is this?", "iVBORw0KGgo=", "look", "a cat", "a dog", "c1"):
        assert piece in flat, f"{dialect} lost {piece!r}"
    assert "64" in flat


def test_anthropic_puts_both_tool_results_in_one_turn():
    out, conn = built("anthropic")
    assert out["system"] == "Be brief."
    assert [m["role"] for m in out["messages"]] == ["user", "assistant", "user"]
    assert [b["tool_use_id"] for b in out["messages"][2]["content"]] == ["c1", "c2"]
    assert out["messages"][1]["content"][0]["input"] == {"x": 1}
    assert out["output_config"]["format"]["type"] == "json_schema"
    assert any("temperature" in n for n in conn.notes)


def test_gemini_and_bedrock_use_their_documented_names():
    g, _ = built("gemini")
    assert g["systemInstruction"] == {"parts": [{"text": "Be brief."}]}
    assert [c["role"] for c in g["contents"]] == ["user", "model", "user"]
    assert g["contents"][2]["parts"][0]["functionResponse"]["name"] == "look"
    assert g["generationConfig"]["maxOutputTokens"] == 64
    b, _ = built("bedrock")
    assert b["inferenceConfig"] == {"temperature": 0.0, "maxTokens": 64}
    assert b["messages"][2]["content"][1]["toolResult"]["toolUseId"] == "c2"
    assert b["messages"][0]["content"][1]["image"]["format"] == "png"


@pytest.mark.parametrize("dialect", ["gemini", "bedrock"])
def test_an_image_address_fails_that_item_with_the_reason(dialect):
    part = {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}
    with pytest.raises(providers.Unsendable, match="takes bytes"):
        built(dialect, {"model": "m", "messages": [{"role": "user", "content": [part]}]})


def test_a_refusal_is_not_an_answer(server, monkeypatch):
    conn = connect(monkeypatch, "anthropic", server.base)
    body = {"content": [], "stop_reason": "refusal", "stop_details": {"category": "cyber"}}
    server.answer = (200, {}, json.dumps(body).encode())
    got = collect([item()], model="a:model", via=conn)
    assert not got.items and "declined: refusal (cyber)" in got.failures[0].reason


def test_a_refused_temperature_is_dropped_once_and_disclosed(server, monkeypatch):
    conn = connect(monkeypatch, "openai", server.base)
    good = json.dumps(fixture("chat_text")["reply"]).encode()
    bad = b'{"error":{"message":"Unsupported value: temperature","type":"invalid_request_error"}}'
    server.answer = lambda body: (400, {}, bad) if "temperature" in body else (200, {}, good)
    items = [EvalItem(f"i{n}", "c", f"p{n}", baseline="", candidate="") for n in range(3)]
    got = collect(items, model="a:model", via=conn, workers=1)
    assert len(got.items) == 3 and len(server.seen) == 4, "asked again once, not per item"
    assert "refused a temperature" in got.render()


# ── keys ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "answer",
    [
        (401, {}, f"Incorrect API key provided: {KEY}".encode()),
        (401, {}, ("x" * 190 + KEY).encode()),  # straddles where the detail is cut
        (302, {"Location": f"https://evil.example/?k={KEY}"}, b""),
        (200, {}, f"not json {KEY}".encode()),
        (200, {}, json.dumps({"error": {"message": f"bad {KEY}"}}).encode()),
        (200, {}, json.dumps({"choices": [{"message": {"content": f"key {KEY}"}}]}).encode()),
        (200, {}, json.dumps({"unexpected": KEY}).replace("/", "\\/").encode()),
    ],
)
def test_a_server_that_quotes_the_key_cannot_get_it_printed(
    server, monkeypatch, tmp_path, capfd, answer
):
    log = tmp_path / "events.log"
    monkeypatch.setenv("ONPAR_LOG", str(log))
    server.answer = answer
    connect(monkeypatch, "openai", server.base)
    evalset = tmp_path / "e.json"
    evalset.write_text(
        json.dumps([{"item_id": "a", "cluster": "c", "prompt": "p", "baseline": "b"}])
    )
    argv = ["prove", str(evalset), "--candidate-provider", "openai", "--candidate-model", "m"]
    argv += ["--candidate-endpoint", server.base, "--resume", str(tmp_path / "r")]
    argv += ["--out", str(tmp_path / "receipt.json")]
    cli.main(argv)
    cli.main(["providers", "check", "openai", "--model", "m", "--endpoint", server.base, "--json"])
    cli.main(
        ["providers", "check", "openai", "--model", "m", "--endpoint", server.base, "--stream"]
    )
    out, err = capfd.readouterr()
    written = "".join(p.read_text() for p in tmp_path.iterdir() if p.is_file())
    assert server.seen, "the stand-in was never asked"
    for text in (out, err, written):
        assert KEY[8:] not in text and "sk-NOT" not in text


def test_a_key_is_not_in_a_traceback(monkeypatch):
    conn = connect(monkeypatch, "openai", "http://127.0.0.1:9")
    try:
        conn.reply({"error": {"message": "x"}})
    except providers.Unsendable as e:
        text = "".join(traceback.TracebackException.from_exception(e, capture_locals=True).format())
    assert KEY not in text and providers.HIDDEN in text
    with pytest.raises(TypeError):
        __import__("pickle").dumps(conn.secrets["key"])


def test_a_malformed_key_is_refused_without_being_quoted(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "abc\nInjected: yes")
    with pytest.raises(providers.MissingKey) as e:
        providers.connect("openai", "m")
    assert "abc" not in str(e.value)


@pytest.mark.parametrize("base", ["http://example.com/v1", "https://u:p@h/v1", "ftp://h"])
def test_a_key_goes_only_to_a_safe_address(monkeypatch, base):
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    with pytest.raises(ValueError) as e:
        providers.connect("openai", "m", base)
    assert KEY not in str(e.value)


def test_a_missing_key_is_exit_2_and_names_the_variable(capsys):
    assert cli.main(["providers", "check", "mistral", "--model", "m"]) == 2
    assert "MISTRAL_API_KEY" in capsys.readouterr().err


def test_naming_no_provider_reads_no_key(server, monkeypatch, tmp_path):
    """--incumbent-endpoint alone keeps its old meaning: no credential is found for it."""
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    server.answer = (200, {}, json.dumps(fixture("chat_text")["reply"]).encode())
    evalset = tmp_path / "e.json"
    evalset.write_text(
        json.dumps([{"item_id": "a", "cluster": "c", "prompt": "p", "baseline": "b"}])
    )
    cli.main(["prove", str(evalset), "--candidate-endpoint", server.base, "--candidate", "m"])
    assert server.seen and all("authorization" not in h for _, h, _ in server.seen)


def test_the_keychain_is_asked_for_one_service_only(monkeypatch):
    monkeypatch.undo()
    asked = []

    class Done:
        returncode, stdout = 0, KEY + "\n"

    monkeypatch.setattr(providers.sys, "platform", "darwin")
    monkeypatch.setattr(providers.subprocess, "run", lambda argv, **k: asked.append(argv) or Done)
    assert providers._keychain("openai") == KEY
    assert asked == [
        ["/usr/bin/security", "find-generic-password", "-s", "onpar", "-a", "openai", "-w"]
    ]


# ── the judge, exit codes ─────────────────────────────────────────────────────


def test_a_named_provider_can_judge(server, monkeypatch):
    conn = connect(monkeypatch, "anthropic", server.base)
    server.answer = (200, {}, json.dumps({"content": [{"type": "text", "text": "TIE"}]}).encode())
    assert endpoint_judge(model="a:model", via=conn)(Comparison("p", "a", "b")).winner == "tie"


@pytest.mark.parametrize(
    ("status", "code"), [(400, 2), (401, 2), (404, 2), (429, 1), (500, 1), (529, 1)]
)
def test_check_maps_a_status_to_an_exit_code(server, monkeypatch, status, code):
    server.answer = (status, {}, b"no")
    connect(monkeypatch, "openai", server.base)
    argv = ["providers", "check", "openai", "--model", "m", "--endpoint", server.base]
    assert cli.main(argv) == code
    assert cli.main([*argv, "--stream"]) == code
    assert exit_code_for("could not reach http://h") == 1


# ── streams ───────────────────────────────────────────────────────────────────


def frame(kind: str, payload: dict[str, Any], message: str = "event") -> bytes:
    """One AWS event-stream message, per https://smithy.io/2.0/aws/amazon-eventstream.html"""
    label = ":event-type" if message == "event" else ":exception-type"
    headers = b""
    for k, v in ((label, kind), (":message-type", message)):
        headers += bytes([len(k)]) + k.encode() + b"\x07" + struct.pack(">H", len(v)) + v.encode()
    raw = json.dumps(payload).encode()
    prelude = struct.pack(">II", 16 + len(headers) + len(raw), len(headers))
    prelude += struct.pack(">I", binascii.crc32(prelude))
    body = prelude + headers + raw
    return body + struct.pack(">I", binascii.crc32(body))


def sse(*events: Any) -> bytes:
    lines = [e if isinstance(e, str) else json.dumps(e) for e in events]
    return "".join(f"data: {line}\n\n" for line in lines).encode()


STREAMS = {
    "openai": sse(
        {"choices": [{"delta": {"content": "Hel"}}], "usage": None},
        {"choices": [{"delta": {"content": "lo"}}], "usage": None},
        {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 2}},
        "[DONE]",
    ),
    "openai-responses": sse(
        {"type": "response.created", "response": {}},
        {"type": "response.output_text.delta", "delta": "Hel"},
        {"type": "response.output_text.delta", "delta": "lo"},
        {
            "type": "response.completed",
            "response": {"usage": {"input_tokens": 3, "output_tokens": 2}},
        },
    ),
    "anthropic": sse(
        {"type": "message_start", "message": {"usage": {"input_tokens": 3, "output_tokens": 1}}},
        {"type": "ping"},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hel"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "lo"}},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 2},
        },
        {"type": "message_stop"},
    ),
    "gemini": sse(
        {"candidates": [{"content": {"parts": [{"text": "hm", "thought": True}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "Hel"}]}}]},
        {
            "candidates": [{"content": {"parts": [{"text": "lo"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 2},
        },
    ),
    "cohere": sse(
        {"type": "content-delta", "delta": {"message": {"content": {"text": "Hel"}}}},
        {"type": "content-delta", "delta": {"message": {"content": {"text": "lo"}}}},
        {
            "type": "message-end",
            "delta": {"usage": {"tokens": {"input_tokens": 3, "output_tokens": 2}}},
        },
    ),
    "bedrock": frame("messageStart", {"role": "assistant"})
    + frame("contentBlockDelta", {"contentBlockIndex": 0, "delta": {"text": "Hel"}})
    + frame("contentBlockDelta", {"contentBlockIndex": 0, "delta": {"text": "lo"}})
    + frame("messageStop", {"stopReason": "end_turn"})
    + frame("metadata", {"usage": {"inputTokens": 3, "outputTokens": 2, "totalTokens": 5}}),
}


@pytest.mark.parametrize("name", sorted(STREAMS))
def test_a_stream_is_read(server, monkeypatch, name):
    conn = connect(monkeypatch, name, server.base)
    server.answer = (200, {}, STREAMS[name])
    got = check(conn, stream=True)
    assert got["ok"], got
    assert got["text"] == "Hello" and got["first_token_seconds"] is not None
    assert (got["prompt_tokens"], got["completion_tokens"]) == (3, 2)


@pytest.mark.parametrize(
    ("name", "raw"),
    [
        ("openrouter", sse({"choices": []}, {"error": {"code": 502, "message": "upstream"}})),
        ("anthropic", sse({"type": "error", "error": {"type": "overloaded_error"}})),
        ("bedrock", frame("throttlingException", {"message": "slow"}, "exception")),
        ("bedrock", STREAMS["bedrock"][:-3]),
        ("bedrock", STREAMS["bedrock"].replace(b"Hel", b"HeL")),
        ("openai", b"data: {broken\n\n"),
    ],
)
def test_a_stream_that_breaks_is_a_failure(server, monkeypatch, name, raw):
    server.answer = (200, {}, raw)
    got = check(connect(monkeypatch, name, server.base), stream=True)
    assert not got["ok"] and got["reason"]


# ── AWS signature ─────────────────────────────────────────────────────────────


def test_the_session_token_is_signed_as_in_the_aws_suite():
    """aws-c-auth, tests/aws-signing-test-suite/v4/get-vanilla-with-session-token"""
    got = providers.sign(
        "https://example.amazonaws.com/",
        b"",
        access="AKIDEXAMPLE",
        secret="wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY",
        session="6e86291e8372ff2a2260956d9b8aae1d763fbf315fa00fa31553b73ebf194267",
        region="us-east-1",
        service="service",
        now=datetime(2015, 8, 30, 12, 36, tzinfo=UTC),
        method="GET",
    )
    assert "SignedHeaders=host;x-amz-date;x-amz-security-token" in got["Authorization"]
    assert got["Authorization"].endswith(
        "07ec1639c89043aa0e3e2de82b96708f198cceab042d4a97044c66dd9f74e7f8"
    )


def test_an_s3_example_matches_the_aws_documentation():
    """docs.aws.amazon.com/AmazonS3/latest/developerguide/sig-v4-header-based-auth.html"""
    empty = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    got = providers.sign(
        "https://examplebucket.s3.amazonaws.com/test.txt",
        b"",
        access="AKIAIOSFODNN7EXAMPLE",
        secret="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        region="us-east-1",
        service="s3",
        now=datetime(2013, 5, 24, tzinfo=UTC),
        method="GET",
        headers={"Range": "bytes=0-9", "x-amz-content-sha256": empty},
    )
    assert got["Authorization"].endswith(
        "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    )


# ── prices ────────────────────────────────────────────────────────────────────


def test_every_price_has_a_source_and_a_date_or_no_number():
    for row in providers.prices():
        assert row["source"].startswith("https://"), row
        if row["verified"]:
            datetime.strptime(row["verified"], "%Y-%m-%d")
            assert row["input"] is not None and row["output"] is not None
        else:
            assert row["input"] is None and row["output"] is None, "an unverified number"


def test_your_own_price_wins_and_is_marked_yours(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(
        json.dumps([{"provider": "openai", "model": "gpt-6.2-sol", "input": 1, "output": 2}])
    )
    row = providers.price("openai", "gpt-6.2-sol", f)
    assert row["input"] == 1 and row["yours"] and row["verified"] is None
    assert providers.price("openai-responses", "gpt-6.2-sol")["input"] == 2
    assert providers.price("openai", "gpt-6.2-so") is None, "a near match is a guess"
    f.write_text(json.dumps([{"provider": "openai", "model": "x", "input": "1", "output": 2}]))
    with pytest.raises(ValueError, match="row 0"):
        providers.prices(f)


def test_cost_shows_a_question_mark_for_an_unconfirmed_price(capsys):
    argv = ["cost", "qwen3.5-9b", "--mtok-in", "50", "--mtok-out", "10", "--provider"]
    assert cli.main([*argv, "openai", "--provider-model", "gpt-6.2-sol"]) == 0
    assert "$200.00" in capsys.readouterr().out
    assert cli.main([*argv, "cohere", "--provider-model", "command-a-plus-05-2026"]) == 0
    out = capsys.readouterr().out
    assert "?  Cohere" in out and "$0" not in out.split("this machine")[0]


def test_a_key_sent_to_another_host_is_announced(monkeypatch, capsys):
    from onpar import providers

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")
    providers.connect("openai", "m", "https://gateway.example.test/v1")
    assert "gateway.example.test, not api.openai.com" in capsys.readouterr().err
    providers.connect("openai", "m", "")
    assert capsys.readouterr().err == ""
