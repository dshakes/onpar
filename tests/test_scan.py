"""`onpar scan`: which lines call a closed model, without ever repeating a line."""

from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

from onpar import cli
from onpar.scan import scan

FIXTURES = Path(__file__).parent / "fixtures" / "scan"


def at(got: dict, file: str) -> set[tuple[int, str, str, str]]:
    return {
        (f["line"], f["kind"], f["provider"], f["match"])
        for f in got["findings"]
        if f["file"] == file
    }


def test_a_python_service():
    got = scan(FIXTURES / "py-service")
    rows = at(got, "app/llm.py")
    assert {
        (13, "call", "openai", "chat.completions"),
        (14, "model", "openai", "gpt-6.2-sol"),
        (21, "call", "anthropic", "messages"),
        (22, "model", "anthropic", "claude-sonnet-5-6"),
        (30, "call", "bedrock", "converse"),
        (31, "model", "bedrock", "anthropic.claude-sonnet-5-6"),
    } <= rows, rows
    # The OpenAI SDK pointed at Groq is a Groq call.
    groq = at(got, "app/groq_client.py")
    assert {p for _, k, p, _ in groq if k in ("client", "call", "address")} == {"groq"}
    # Twilio's messages.create is not Anthropic's.
    assert not at(got, "app/sms.py")
    deps = {(p, m) for _, k, p, m in at(got, "requirements.txt")}
    assert deps == {("openai", "openai"), ("anthropic", "anthropic")}
    assert got["uses"] == {"streaming": 1, "tools": 1}
    assert {r["sdk"] for r in got["to_change"]} >= {"OpenAI SDK", "Anthropic SDK"}


def test_a_node_app_and_a_go_service():
    got = scan(FIXTURES / "node-app")
    rows = at(got, "src/chat.ts")
    assert (6, "call", "azure", "chat.completions") in rows, rows
    assert (10, "call", "gemini", "generate_content") in rows, rows
    # Already local: nothing left to migrate in that file.
    assert {p for _, _, p, _ in at(got, "src/local.js")} == {"local"}
    go = at(scan(FIXTURES / "go-svc"), "main.go")
    assert (11, "call", "openai", "chat.completions") in go
    assert (11, "model", "openai", "gpt-6-luna") in go


def test_a_key_is_never_repeated_and_secret_files_are_not_opened(tmp_path, monkeypatch, capsys):
    key = "sk-NOT-a-real-key-123"
    (tmp_path / "a.py").write_text(f'from openai import OpenAI; c = OpenAI(api_key="{key}")\n')
    for name in (".env", ".env.local", "server.pem", "credentials.json", "secrets.yaml"):
        (tmp_path / name).write_text(f"OPENAI_API_KEY={key} https://api.openai.com\n")
    (tmp_path / "link.py").symlink_to(tmp_path / ".env")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text('import OpenAI from "openai"')
    opened = []
    real = Path.read_text
    monkeypatch.setattr(
        Path, "read_text", lambda self, *a, **k: opened.append(self.name) or real(self, *a, **k)
    )
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("scan opened a socket"))
    assert cli.main(["scan", str(tmp_path), "--json"]) == 0
    out = capsys.readouterr().out
    got = json.loads(out)
    assert [n for n in opened if n != "providers.json"] == ["a.py"]
    assert got["not_opened"]["may hold secrets"] == 5
    assert key not in out and "NOT-a-real" not in out


def test_exit_codes_and_the_empty_answer(capsys):
    assert cli.main(["scan", str(FIXTURES / "clean")]) == 0
    assert "No call to a closed model found" in capsys.readouterr().out
    assert cli.main(["scan", str(FIXTURES / "nowhere")]) == 2
    assert cli.main(["scan", str(FIXTURES / "py-service")]) == 0
    assert "app/llm.py:13  call: chat.completions" in capsys.readouterr().out
