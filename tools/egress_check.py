#!/usr/bin/env python3
"""Run onpar with the network cut off, and list what it tried to reach.

    python3 tools/egress_check.py                         # commands and the app
    python3 tools/egress_check.py --with llama-3.1-8b     # also start a cached model
    python3 tools/egress_check.py --with llama-3.1-8b --engine llama.cpp   # on that engine

The kernel does the cutting: `sandbox-exec` on macOS, an empty network namespace
(`unshare -rn`) on Linux. Only this computer's own loopback address stays reachable.
Three things write down what was tried:

  * a proxy on loopback that every program here is told to use. It logs the host it is
    asked for and refuses, so nothing leaves even when something asks;
  * the same listener stands in for huggingface.co itself (`HF_ENDPOINT`, which MLX and
    llama.cpp both read), so a request is listed with its path. It answers no;
  * a hook inside every Python process that logs a lookup or a connection that goes
    around the proxy.

A list that is empty because nobody was looking proves nothing, so the last step runs
a command that does use the network and requires the log to catch it.

What this cannot see: a program that is not Python and ignores both settings. It is
still cut off, but its attempt is not listed. MLX is Python. llama.cpp is not, so its
start is also run once told to go online, which has to show up here to count.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import pathlib
import platform
import shutil
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from typing import Any

#: Everything but loopback and local sockets is denied, for this process and its children.
PROFILE = """(version 1)(allow default)(deny network*)
(allow network-bind (local ip "localhost:*"))(allow network-inbound (local ip "localhost:*"))
(allow network-outbound (remote ip "localhost:*"))
(allow network-bind (local unix-socket))(allow network-outbound (remote unix-socket))"""

HOOK = """
import os, sys
def _watch(event, args):
    if event == "socket.getaddrinfo":
        host = args[0]
    elif event == "socket.connect" and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if isinstance(host, bytes):
        host = host.decode()
    if host and host not in ("localhost", "::1", "0.0.0.0") and not host.startswith("127."):
        with open(os.environ["EGRESS_LOG"], "a") as f:
            f.write(f"direct {host}\\n")
sys.addaudithook(_watch)
"""

#: What a person sizing, planning and reading would type. None of these should ask for anything.
QUIET = (
    ("version",),
    (),
    ("fit", "--context", "32k", "--concurrency", "8"),
    ("fit", "--explain", "qwen3-30b-a3b", "--context", "32k", "--concurrency", "8"),
    ("where", "qwen3-30b-a3b"),
    ("models",),
    ("doctor",),
    ("learn", "basics", "1", "--no-quiz"),
    ("crew", "a support chat assistant for 40 people"),
    ("build", "support assistant for 20 agents", "--context", "32k", "--concurrency", "8"),
    ("cache",),
)
#: And one that exists to ask, which the log has to catch.
LOUD = ("catalog-add", "Qwen/Qwen3-4B", "--params-b", "4", "--license", "Apache-2.0", "--network")


class RefusedError(Exception):
    """The app answered no, and why."""


class Refuse(socketserver.StreamRequestHandler):
    """A proxy that writes down the host and says no."""

    def handle(self) -> None:
        words = self.rfile.readline().decode("latin-1").split()
        if len(words) > 1:
            path = words[1]
            host = path.split("://")[-1].split("/")[0]
            with open(os.environ["EGRESS_LOG"], "a") as f:
                f.write(f"huggingface.co{path}\n" if path[0] == "/" else f"proxy {host}\n")
        with contextlib.suppress(OSError):
            while self.rfile.readline().strip():
                pass
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")


def cut_off() -> bool:
    """Whether the outside is really unreachable, asked with a plain connection."""
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=5).close()
    except OSError:
        return True
    return False


def loopback_up() -> None:
    """A new Linux namespace starts with loopback down. SIOCSIFFLAGS, IFF_UP | IFF_RUNNING."""
    import fcntl

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        fcntl.ioctl(s, 0x8914, struct.pack("16sH14x", b"lo", 0x41))


class Check:
    def __init__(self, onpar: str) -> None:
        self.onpar, self.failed = onpar, False
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="onpar-egress-"))
        self.log = self.dir / "log"
        self.log.touch()
        os.environ["EGRESS_LOG"] = str(self.log)
        (self.dir / "sitecustomize.py").write_text(HOOK)
        server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Refuse)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        proxy = f"http://127.0.0.1:{server.server_address[1]}"
        self.env = os.environ | {
            **{k: proxy for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")},
            **{k: "127.0.0.1,localhost" for k in ("NO_PROXY", "no_proxy")},
            "HF_ENDPOINT": proxy,
            "PYTHONPATH": os.pathsep.join(
                p for p in (str(self.dir), os.environ.get("PYTHONPATH", "")) if p
            ),
            # Its own state, so nothing of yours is read or changed.
            "ONPAR_HOME": str(self.dir / "home"),
            "XDG_CONFIG_HOME": str(self.dir / "config"),
            "XDG_STATE_HOME": str(self.dir / "state"),
            "NO_COLOR": "1",
        }
        self.seen = 0

    def tried(self) -> list[str]:
        """What was asked for since the last call."""
        lines = self.log.read_text().splitlines()
        new, self.seen = lines[self.seen :], len(lines)
        return sorted(set(new))

    def report(self, what: str, asked: list[str], ok: bool, note: str = "") -> None:
        self.failed |= not ok
        print(f"  {'ok  ' if ok else 'FAIL'}  {what}{note}")
        print(f"          asked for: {', '.join(asked) or 'nothing'}", flush=True)

    def command(self, *args: str, loud: bool = False) -> None:
        r = subprocess.run(
            [self.onpar, *args], env=self.env, cwd=self.dir, capture_output=True, text=True,
            stdin=subprocess.DEVNULL, timeout=120,
        )  # fmt: skip
        asked = self.tried()
        ok = bool(asked) if loud else not asked and r.returncode == 0
        shown = " ".join(f'"{a}"' if " " in a else a for a in ("onpar", *args))
        self.report(shown, asked, ok, f"   (exit {r.returncode})")

    def app(self, model: str = "", engine: str = "", setting: str = "") -> None:
        """The app's server, driven as its page drives it. `setting` is `OFFLINE_VAR=value`."""
        env = self.env | (dict([setting.split("=")]) if setting else {})
        proc = subprocess.Popen(
            [self.onpar, "ui", "--app"], env=env, cwd=self.dir, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        assert proc.stdin and proc.stdout
        try:
            url, _, token = json.loads(proc.stdout.readline())["url"].partition("/#token=")
            direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def ask(path: str, body: dict[str, Any] | None = None) -> str:
                req = urllib.request.Request(
                    url + path, None if body is None else json.dumps(body).encode(),
                    {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                )  # fmt: skip
                try:
                    with direct.open(req, timeout=120) as r:
                        return r.read().decode()
                except urllib.error.HTTPError as e:
                    why = json.loads(e.read()).get("error", "")
                    raise RefusedError(why) from e

            if model:
                self._model(ask, model, engine, setting)
                return
            for path in ("welcome", "home", "fit", "catalog", "proof"):
                ask(f"/api/{path}")
            ask("/api/agents", {"goal": "a chat assistant for my team"})
            asked = self.tried()
            self.report(
                "onpar ui: open Home, plan a goal, read Explore and Prove", asked, not asked
            )
        finally:
            proc.stdin.close()
            proc.wait(60)

    def _model(self, ask: Any, model: str, engine: str, setting: str) -> None:
        want = {"model": model, "context": "8k", "concurrency": 4, "quant": "q4"}
        want |= {"engine": engine} if engine else {}
        # The first start of a model looks its repo's name up on huggingface.co. That is
        # onpar asking and not the engine, so it is done first and listed on its own. With
        # no answer, a complete copy on this disk is used.
        ask("/api/plan", want)
        asked = self.tried()
        only_hub = all("huggingface.co" in a for a in asked)
        self.report(f"onpar ui: look up where {model} comes from", asked, only_hub)
        ask("/api/deploy", want)
        until = time.time() + 180
        while (now := json.loads(ask("/api/status")))["state"] == "starting":
            assert time.time() < until, "the engine did not start in three minutes"
            time.sleep(0.5)
        engine = now.get("engine", "?")
        asked = self.tried()
        how = f"with {setting}" if setting else "from the copy on disk"
        # onpar tells the engine to stay offline. Told to go online, it has to be caught.
        online = setting.endswith("=0")
        ready = now["state"] == "ready"
        self.report(f"onpar ui: start {model} on {engine}, {how}", asked,
                    ready and bool(asked) == online, f"   ({now['state']})")  # fmt: skip
        if not online:
            prompt = [{"role": "user", "content": "Name three primary colours."}]
            reply = [json.loads(x) for x in ask("/api/chat", {"messages": prompt}).splitlines()]
            words = "".join(e.get("text", "") for e in reply).split()
            asked = self.tried()
            note = f"   ({len(words)} words back)" if words else f"   ({json.dumps(reply)[:200]})"
            self.report("onpar ui: send it one prompt", asked, not asked and bool(words), note)
        ask("/api/stop", {})


def inside(args: argparse.Namespace) -> int:
    if sys.platform.startswith("linux"):
        loopback_up()
    onpar = args.onpar or shutil.which("onpar")
    if not onpar:
        raise SystemExit("onpar is not on PATH; pass --onpar")
    how = "sandbox-exec" if sys.platform == "darwin" else "an empty network namespace"
    version = subprocess.run([onpar, "version"], capture_output=True, text=True).stdout.split()[1]
    print(f"\n  onpar {version}, {platform.system()}, cut off with {how}\n")
    check = Check(onpar)
    try:
        check.report("a plain connection to 1.1.1.1 is refused", [], cut_off())
        for command in QUIET:
            check.command(*command)
        check.app()
        if args.model:
            var = {"llama.cpp": "LLAMA_ARG_OFFLINE"}.get(args.engine, "HF_HUB_OFFLINE")
            for setting in ("", f"{var}=0"):
                check.app(args.model, args.engine, setting)
        print("\n  and one that is supposed to ask, to show that asking is noticed:\n")
        check.command(*LOUD, loud=True)
    finally:
        shutil.rmtree(check.dir, ignore_errors=True)
    print(f"\n  {'FAILED' if check.failed else 'passed'}\n")
    return int(check.failed)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--onpar", default="", help="the onpar to check (default: the one on PATH)")
    ap.add_argument("--with", dest="model", default="", help="also start this cached model")
    ap.add_argument("--engine", default="", help="the engine for --with (default: the planned one)")
    ap.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.inside:
        return inside(args)
    again = [sys.executable, __file__, "--inside", *sys.argv[1:]]
    cut = ["sandbox-exec", "-p", PROFILE] if sys.platform == "darwin" else ["unshare", "-rn"]
    if not shutil.which(cut[0]):
        raise SystemExit(f"{cut[0]} is not on this computer, so nothing was checked")
    return subprocess.run([*cut, *again]).returncode


if __name__ == "__main__":
    sys.exit(main())
