#!/usr/bin/env python3
"""Build the wheel, install it somewhere clean, and use it the way a person would.

The test suite imports the source tree. This runs what a user gets: the installed
`onpar` and `onpar-mcp`, with an empty home and no PYTHONPATH, on whatever operating
system this is. CI runs it on Linux, macOS and Windows.

    python3 tools/smoke.py

Needs `uv` on PATH. Standard library only. Starts no model.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "llama-3.1-8b"
TIMEOUT = 300


def check(ok: bool, what: str, detail: str = "") -> None:
    if not ok:
        sys.exit(f"FAIL  {what}\n{detail}")
    print(f"ok    {what}", flush=True)


def run(
    argv: list[str], env: dict[str, str], cwd: Path, codes: tuple[int, ...] = (0,), stdin: str = ""
) -> str:
    """Run one command; its exit code must be expected and nothing may be a traceback."""
    p = subprocess.run(
        argv, env=env, cwd=cwd, input=stdin.encode(), capture_output=True, timeout=TIMEOUT
    )
    # Strict: output that is not UTF-8 is a failure on every system.
    out, err = p.stdout.decode("utf-8"), p.stderr.decode("utf-8")
    name = " ".join([Path(argv[0]).stem, *argv[1:]])
    check(
        p.returncode in codes and "Traceback" not in out + err,
        f"{name} (exit {p.returncode})",
        out[-4000:] + err[-4000:],
    )
    check(bool(out.strip()), f"{name} printed something", err[-4000:])
    return out


def mcp(exe: str, env: dict[str, str], cwd: Path) -> None:
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "smoke", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "onpar_fit", "arguments": {"context": "8k"}},
        },
    ]
    out = run([exe], env, cwd, stdin="".join(json.dumps(m) + "\n" for m in messages))
    replies = {r["id"]: r for r in map(json.loads, out.splitlines())}
    check(replies[1]["result"]["serverInfo"]["name"] == "onpar", "mcp initialize")
    tools = {t["name"] for t in replies[2]["result"]["tools"]}
    check("onpar_fit" in tools, f"mcp tools/list ({len(tools)} tools)")
    fit = replies[3]["result"]
    check(
        not fit.get("isError") and "hardware" in fit["structuredContent"],
        "mcp onpar_fit",
        json.dumps(fit)[:2000],
    )


def app(exe: str, env: dict[str, str], cwd: Path) -> None:
    """The app's server without a window: `--app` picks a free port and stops at EOF."""
    p = subprocess.Popen(
        [exe, "ui", "--app"],
        env=env,
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    watchdog = threading.Timer(TIMEOUT, p.kill)  # a hung start must not hang CI
    watchdog.start()
    try:
        assert p.stdin and p.stdout
        first = p.stdout.readline().decode("utf-8")
        if not first:
            p.kill()
            check(False, "ui --app printed its address", p.communicate()[1].decode("utf-8"))
        url, _, token = json.loads(first)["url"].partition("#token=")
        req = urllib.request.Request(
            url + "api/status", headers={"Authorization": f"Bearer {token}"}
        )
        # No proxy: a runner's proxy settings must not be asked about loopback.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=30) as reply:
            state = json.loads(reply.read())["state"]
        check(state == "stopped", "ui answered an authenticated GET /api/status")
        out, err = p.communicate(timeout=60)  # closes stdin, which is the stop signal
        text = (out + err).decode("utf-8")
        check(p.returncode == 0 and "Traceback" not in text, "ui stopped when stdin closed", text)
    finally:
        watchdog.cancel()
        if p.poll() is None:
            p.kill()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="onpar-smoke-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        home = work / "home"
        home.mkdir()
        drop = {"PYTHONPATH", "PYTHONUTF8", "PYTHONIOENCODING", "VIRTUAL_ENV"}
        env = {k: v for k, v in os.environ.items() if k not in drop}

        def uv(*args: str) -> None:
            subprocess.run(["uv", *args], env=env, cwd=work, check=True, timeout=TIMEOUT)

        uv("build", "--wheel", "--out-dir", str(work / "dist"), str(ROOT))
        (wheel,) = (work / "dist").glob("*.whl")
        venv = work / "venv"
        uv("venv", "--python", sys.executable, str(venv))
        bin_dir, suffix = (venv / "Scripts", ".exe") if os.name == "nt" else (venv / "bin", "")
        uv("pip", "install", "--python", str(bin_dir / f"python{suffix}"), str(wheel))
        onpar, onpar_mcp = (str(bin_dir / f"{n}{suffix}") for n in ("onpar", "onpar-mcp"))

        # An empty home: nothing on the runner or the laptop leaks into the answers.
        env |= {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "ONPAR_HOME": str(home / ".onpar"),
        }
        where = run(
            [
                str(bin_dir / f"python{suffix}"),
                "-c",
                "import onpar, sys; print(onpar.__file__)",
            ],
            env,
            work,
        )
        check(str(ROOT / "src") not in where, "the installed package, not the source tree")

        run([onpar, "--version"], env, work)
        run([onpar], env, work)  # stdin is empty and closed: the overview, exit 0
        run([onpar, "fit"], env, work)
        # 1 means it does not fit this machine, which a small runner may well say.
        run([onpar, "fit", "--explain", MODEL], env, work, codes=(0, 1))
        run([onpar, "doctor"], env, work, codes=(0, 1))
        run([onpar, "mcp", "list"], env, work)
        mcp(onpar_mcp, env, work)
        app(onpar, env, work)
    print(f"\nsmoke passed on {sys.platform}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
