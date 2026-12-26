#!/usr/bin/env python3
"""Drive onpar's MCP server the way a client does, and write down what was said.

Starts the real server as a child process in a temporary folder, speaks both eras of the
protocol to it, and calls every tool, prompt and resource. `tests/test_mcp_protocol.py`
imports `Client` and `fill`, so the transcript and the test exercise the same thing.

    python3 tools/mcp_drive.py > docs/guide/_runs/mcp-session.txt
    python3 tools/mcp_drive.py --start llama-3.1-8b > docs/guide/_runs/mcp-start.txt

`--start` runs a model that is already on this disk; it refuses one that is not.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
META = "io.modelcontextprotocol/"
MODERN = "2026-07-28"


class Client:
    """One server process and a request counter."""

    def __init__(self, cwd: Path, *flags: str, env: dict[str, str] | None = None) -> None:
        self.modern = True
        self.n = 0
        self.process = subprocess.Popen(
            [sys.executable, "-m", "onpar.mcp", *flags],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=cwd,
            env=os.environ
            | {
                "PYTHONPATH": str(ROOT / "src"),
                "ONPAR_EVAL_ROOT": str(cwd),
                "ONPAR_HOME": str(cwd / "home"),
            }
            | (env or {}),
        )

    def ask(self, method: str, **params: Any) -> dict[str, Any]:
        """Send one request and return the whole reply."""
        self.n += 1
        if self.modern:
            params["_meta"] = {
                META + "protocolVersion": MODERN,
                META + "clientCapabilities": {},
                META + "clientInfo": {"name": "mcp_drive", "version": "1"},
            }
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
        assert self.process.stdout
        reply = json.loads(self.process.stdout.readline())
        assert reply["id"] == self.n, reply
        return reply

    def send(self, message: dict[str, Any]) -> None:
        assert self.process.stdin
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        self.process.stdin.flush()

    def call(self, tool: str, **arguments: Any) -> dict[str, Any]:
        reply = self.ask("tools/call", name=tool, arguments=arguments)
        return reply.get("result") or reply

    def close(self) -> int:
        """Hang up, as a client does, and return the server's exit code."""
        assert self.process.stdin and self.process.stdout
        self.process.stdin.close()
        code = self.process.wait(30)
        self.process.stdout.close()
        return code


def fill(root: Path) -> None:
    """An eval set and a small codebase for the tools that read files."""
    rows = [
        {"item_id": f"{c}{i}", "cluster": c, "prompt": f"{c} {i}", "baseline": '{"a": 1}'}
        | {"candidate": '{"a": 1}' if c == "codegen" else '{"b": 1}'}
        for c, n in (("codegen", 45), ("rare-json", 15))
        for i in range(n)
    ]
    doc = {"items": rows, "shares": {"codegen": 0.75, "rare-json": 0.25}}
    (root / "evalset.json").write_text(json.dumps(doc))
    (root / "app").mkdir()
    (root / "app" / "llm.py").write_text(
        "from openai import OpenAI\n\nclient = OpenAI()\n"
        'client.chat.completions.create(model="gpt-6.2-sol", messages=[])\n'
    )


#: One call for each tool that reads, with arguments that work in the folder `fill` makes.
CALLS: dict[str, dict[str, Any]] = {
    "onpar_next": {"goal": "a chat assistant for 5 people"},
    "onpar_fit": {"context": "8k"},
    "onpar_explain": {"model_id": "qwen3.5-9b"},
    "onpar_where": {"model": "qwen3-30b-a3b"},
    "onpar_catalog": {},
    "onpar_advise": {"context": "8k", "concurrency": 4},
    "onpar_build": {"description": "a chat assistant for 5 people", "machine": "h100"},
    "onpar_prove": {"eval_set": "evalset.json", "candidate": "qwen3.5-9b", "incumbent": "gpt"},
    "onpar_receipt": {"path": "receipt.json", "against": "receipt.json"},
    "onpar_guard": {"path": "receipt.json"},
    "onpar_learn": {"track": "basics", "lesson": 1},
    "onpar_crew": {"goal": "a chat assistant for 5 people"},
    "onpar_guide": {"goal": "a chat assistant for 5 people"},
    "onpar_weights": {"model": "qwen3.5-9b"},
    "onpar_local_status": {},
    "onpar_cost": {"model": "qwen3.5-9b", "provider": "openai", "provider_model": "gpt-6.2-sol"}
    | {"mtok_in": 50, "mtok_out": 10},
    "onpar_providers": {},
    "onpar_scan": {"path": "app"},
}


def call_all(c: Client, root: Path) -> dict[str, dict[str, Any]]:
    """Call every tool in CALLS. `prove` runs first, because the others read its receipt."""
    out = {"onpar_prove": c.call("onpar_prove", **CALLS["onpar_prove"])}
    got = out["onpar_prove"]["structuredContent"]
    doc = {"digest": got["receipt_digest"], "receipt": got["receipt"]}
    (root / "receipt.json").write_text(json.dumps(doc))
    return out | {n: c.call(n, **a) for n, a in CALLS.items() if n != "onpar_prove"}


def _tidy(text: str, root: Path) -> str:
    for path in (str(root.resolve()), str(root)):
        text = text.replace(path, "<eval root>")
    text = text.replace(str(Path.home()), "~")
    # What else this machine was running is nobody's business.
    text = re.sub(r"busiest: .*?(?=, over|\n|$)", "busiest: (names left out)", text)
    return re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:PORT", text)


def _short(value: Any, width: int = 150) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= width else text[: width - 1] + "…"


def session(root: Path) -> None:
    """The whole surface, printed."""

    def say(text: str = "") -> None:
        print(_tidy(text, root))

    c = Client(root)
    found = c.ask("server/discover")["result"]
    say("# A 2026-07-28 client: no handshake, the version travels in each request")
    say(f"> server/discover\n  versions {found['supportedVersions']}")
    say(f"  capabilities {sorted(found['capabilities'])}")
    listed = c.ask("tools/list")["result"]["tools"]
    say(f"\n> tools/list\n  {len(listed)} tools")
    for t in listed:
        hints = t["annotations"]
        kind = "reads" if hints["readOnlyHint"] else "ACTS"
        reach = "can contact huggingface.co" if hints["openWorldHint"] else "this machine only"
        say(f"  {t['name']:<20} {kind}, {reach}")
    say("\n# Every tool, once")
    for name, got in call_all(c, root).items():
        say(f"> tools/call {name} {_short(CALLS[name], 90)}")
        body = got.get("structuredContent") or got
        marked = " [marked as data]" if body.pop("data_notice", None) else ""
        say(f"  {_short(body)}{marked}")
    say("onpar_distill is not called here: it reads a capture log, and this folder has none.")
    say("\n# What it refuses")
    for name, args in (
        ("onpar_prove", {"eval_set": "/etc/hosts"}),
        ("onpar_measure", {"endpoint": "http://example.com/v1", "model": "m"}),
        ("onpar_start_model", {"model": "qwen3.5-9b", "confirm": "yes"}),
    ):
        got = c.call(name, **args)
        said = got["error"]["message"] if "error" in got else got["content"][0]["text"]
        say(f"> tools/call {name} {_short(args)}\n  {said}")
    say("\n# Resources and prompts")
    for r in c.ask("resources/list")["result"]["resources"]:
        read = c.ask("resources/read", uri=r["uri"])["result"]["contents"][0]
        say(f"> resources/read {r['uri']}\n  {r['description']} ({len(read['text']):,} characters)")
    for p in c.ask("prompts/list")["result"]["prompts"]:
        given = {a["name"]: "example" for a in p["arguments"]}
        got = c.ask("prompts/get", name=p["name"], arguments=given)["result"]
        say(f"> prompts/get {p['name']}\n  {_short(got['messages'][0]['content']['text'], 110)}")
    say(f"\nclient hangs up; server exits {c.close()}")

    old = Client(root)
    old.modern = False
    say("\n# An earlier client: opens with initialize")
    for asked in ("2025-06-18", "1999-01-01"):
        got = old.ask("initialize", protocolVersion=asked, capabilities={}, clientInfo={})
        say(f"> initialize {asked}\n  server answers {got['result']['protocolVersion']}")
    old.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    say(f"> tools/list\n  {len(old.ask('tools/list')['result']['tools'])} tools")
    say(f"client hangs up; server exits {old.close()}")


def start(root: Path, model: str) -> int:
    """Start, time and stop a model that is already on this disk."""

    def say(text: str = "") -> None:
        print(_tidy(text, root), flush=True)

    c = Client(root, "--allow-local-actions")
    try:
        here = c.call("onpar_weights", model=model)["structuredContent"]
        say(f"> onpar_weights {model}\n  on disk: {here['on_disk']}, repo {here['repo']}")
        if not here["on_disk"]:
            say("  not on this disk, so this script will not start it")
            return 1
        # The precision and engine of the copy on disk. Left to choose, a start may settle on
        # another one and need a download, which this script must never agree to.
        size = {"quant": here["quant"], "engine": here["engine"]}
        no = c.call("onpar_start_model", model=model, confirm="yes", **size)
        said = no["content"][0]["text"]
        say(f'> onpar_start_model confirm="yes"\n  {said}')
        confirm = re.findall(r"exactly '([^']+)'", said)[0]
        if not confirm.endswith("download 0.0 GB"):
            say("  that would download, so this script stops here")
            return 1
        got = c.call("onpar_start_model", model=model, confirm=confirm, **size)["structuredContent"]
        say(f'> onpar_start_model confirm="{confirm}"\n  state {got["state"]}')
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            now = c.call("onpar_local_status")["structuredContent"]
            if now["state"] in ("ready", "failed", "stopped"):
                break
            time.sleep(1)
        engine = now["engine"]
        say(f"> onpar_local_status\n  state {now['state']}")
        if now["state"] != "ready":
            say(f"  {engine['error']}")
            return 1
        timed = c.call("onpar_measure", samples=3)
        body = timed.get("structuredContent")
        said = body["text"] if body else timed["content"][0]["text"]
        say(f"> onpar_measure\n{said}")
        no = c.call("onpar_stop_model", model=model, handle="1")
        say("> onpar_stop_model with the wrong handle\n  " + no["content"][0]["text"][:60] + "…")
        done = c.call("onpar_stop_model", model=model, handle=got["handle"])["structuredContent"]
        say(f"> onpar_stop_model\n  state {done['state']}")
        return 0
    finally:
        say(f"client hangs up; server exits {c.close()}")


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--start", metavar="MODEL", help="start, time and stop a model on this disk")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        fill(root)
        if args.start:
            return start(root, args.start)
        session(root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
