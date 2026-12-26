"""The local app — `onpar ui`, in a browser or inside a native window.

One page over the same functions the CLI calls: explore, download, deploy,
optimize, use, prove. ADR-0032 records what it is and what it is not.

**Every panel is backed by real computation.** Nothing here renders a number the
CLI could not also print. Panels whose backend does not exist yet are absent
rather than mocked — a dashboard of plausible fictions is worse than no
dashboard, because it looks like evidence.

**A loopback port is not a trust boundary.** Any program on the machine, and any
web page open in a browser on it, can send this server a request, and it can
start processes. So every `/api/` request carries a random per-launch token, the
`Host` and `Origin` are checked, changes are POSTs of JSON, and the page is served
under a policy that runs no script but its own file.

This module is the HTTP surface and those checks. What the actions do is in
[`app`][onpar.app]. Stdlib only: `onpar` must stay installable with nothing but
Python.
"""

from __future__ import annotations

import contextlib
import hmac
import json
import os
import secrets
import signal
import socketserver
import sys
import threading
import webbrowser
from collections.abc import Callable
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import app, catalog, fit, hardware, sdk, start

GB = 1024**3
DEFAULT_PORT = 7171

#: Room for a long test-bench conversation, and a ceiling on what one request holds.
MAX_BODY_BYTES = 1024 * 1024

ASSET = Path(__file__).parent / "workbench.html"

#: The page. Separate files so the policy below can refuse all inline script.
STATIC = {
    "/": ("workbench.html", "text/html; charset=utf-8"),
    "/workbench.js": ("workbench.js", "text/javascript; charset=utf-8"),
    "/workbench.css": ("workbench.css", "text/css; charset=utf-8"),
}

#: On every response. `trusted-types 'none'` makes the browser itself refuse to
#: turn a string into HTML, so a slip in the page cannot become a script.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
        "require-trusted-types-for 'script'; trusted-types 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


def _hardware() -> dict:
    hw = hardware.detect()
    return {
        **hw.to_dict(),
        "bandwidth_gbps": hw.bandwidth_gbps,
        "roofline_note": "throughput figures are memory-bandwidth estimates, not measurements",
    }


def _fit(ctx: str, conc: int) -> dict:
    from . import engine

    # Through the engine, like every other surface — ADR-0016. This was
    # already one computation (it called the SDK) rather than a second
    # one; entering by the same door is what keeps it that way.
    report = engine.fit(context=ctx, concurrency=conc)
    return report.to_dict()


def _crew(goal: str) -> dict:
    from . import crew

    return crew.conduct(goal, persist=False).to_dict()


def _where(model_id: str, ctx: str, conc: int) -> dict:
    m = catalog.get(model_id)
    places = fit.where(m, sdk.parse_size(ctx), conc)
    return {
        "model": m.id,
        "name": m.name,
        "params_b": m.params_b,
        "active_b": m.active_b if m.is_moe else None,
        "license": m.license,
        "license_ok": m.license_ok,
        "verified": m.verified,
        "placements": [
            {
                "id": p.profile_id,
                "name": p.profile_name,
                "feasible": p.feasible,
                "quant": p.fit.quant if p.fit else None,
                "engine": p.fit.engine if p.fit else None,
                "total_gb": round(p.fit.total_bytes / GB, 1) if p.fit else None,
                "tokens_per_sec": round(p.tokens_per_sec) if p.tokens_per_sec else None,
                # $/Mtok divides by this, not by the single-stream figure above.
                # A cost claim whose denominator is invisible is a verdict
                # without its basis.
                "aggregate_tokens_per_sec": (
                    round(p.fit.aggregate_tokens_per_sec)
                    if p.fit and p.fit.aggregate_tokens_per_sec
                    else None
                ),
                "hourly_usd": p.hourly_usd,
                "usd_per_mtok": round(p.cost_per_mtok_usd, 2) if p.cost_per_mtok_usd else None,
                # And how optimistic both are for an MoE at this batch: the
                # weight read is held at the active-parameter count, which is
                # exact only at batch 1. Null for dense models and at batch 1.
                "moe_batch_optimism": (
                    round(p.moe_batch_optimism, 1) if p.moe_batch_optimism else None
                ),
                "reason": p.reason or None,
            }
            for p in places
        ],
    }


def _explain(q: dict[str, list[str]]) -> dict:
    flat = {k: v[0] for k, v in q.items()}
    flat = {"context": "32k", "concurrency": "1"} | flat
    # `[]` so a missing model is the 400 it is on every other route.
    return app.explain(flat | {"model": q["model"][0]}, hardware.detect())


def _catalog() -> dict:
    return {
        "models": [
            {
                **{k: getattr(m, k) for k in ("id", "name", "params_b", "max_context", "license")},
                "active_b": m.active_b if m.is_moe else None,
                "is_moe": m.is_moe,
                "license_ok": m.license_ok,
                "verified": m.verified,
                "repo": m.repo,
            }
            for m in catalog.load()
        ]
    }


def _build(say: str, state: str = "", machine: str = "") -> dict:
    """One turn of the build conversation, without the server remembering anything.

    `session.py` is a complete multi-turn engine — one question at a time by
    construction, and a computable relevance filter that suppresses any question
    whose answer would not change the plan. The workbench reimplemented
    "understand the user" with six client-side regexes and never imported it, so
    the browser was the one surface that could not ask a follow-up.

    **The session lives in the browser, not here.** `state` arrives as the JSON
    the last turn handed back and leaves the same way. That keeps this route a
    GET with no side effect — and it means two tabs or a reload are independent
    conversations with no server-side store to grow, expire or leak between them.
    """
    from .session import Session

    session = Session.from_json(state) if state else Session()
    # The machine is passed, not parsed out of the sentence. `Session.turn`
    # takes it as its own argument for a reason — "on an M4 Max" in free text
    # would need a hardware-name parser that does not exist, and inventing one
    # here would put a second, worse copy of the catalogue in the surface layer.
    # `detect` is honest on this route specifically: the workbench is bound to
    # localhost, so the browser and the hardware are the same machine.
    turn = session.turn(
        say,
        machine=None if machine in ("", "detect") else machine,
        detect_hardware=machine == "detect",
    )
    return {
        "said": turn.said,
        "question": turn.question,
        "evidence": list(turn.evidence),
        "assuming": list(turn.assuming),
        "stage": str(turn.stage),
        "done": turn.done,
        # Handed straight back to the next call. Opaque to the page on purpose:
        # the browser carries it, it does not interpret it.
        "state": session.to_json(),
    }


#: Computed from the query and nothing else. No route here starts, stops or
#: writes anything; what does is in `ACTIONS`, and takes a POST.
ROUTES = {
    "/api/hardware": lambda q: _hardware(),
    "/api/catalog": lambda q: _catalog(),
    "/api/fit": lambda q: _fit(q.get("context", ["32k"])[0], int(q.get("concurrency", ["1"])[0])),
    "/api/where": lambda q: _where(
        q["model"][0], q.get("context", ["32k"])[0], int(q.get("concurrency", ["1"])[0])
    ),
    # A conversation turn is still a GET: it computes an answer from what the
    # caller sent and stores nothing. See `_build`.
    "/api/build": lambda q: _build(
        q.get("say", [""])[0], q.get("state", [""])[0], q.get("machine", [""])[0]
    ),
    # A run computes from the goal and writes nothing: `persist=False`.
    "/api/crew": lambda q: _crew(q.get("goal", [""])[0]),
    "/api/explain": _explain,
}

#: Reads that need the session: what is running, and what this launch has done.
SESSION_ROUTES: dict[str, Callable[[Workbench, dict[str, str]], Any]] = {
    "/api/home": lambda w, q: w.session.home(),
    "/api/welcome": lambda w, q: start.welcome(w.session.hw) | {"technical": app.technical()},
    "/api/status": lambda w, q: w.session.status(),
    "/api/suggestions": lambda w, q: w.session.suggestions(),
    "/api/goal": lambda w, q: app.goal(w.session, q.get("say", "")),
    "/api/cost": lambda w, q: app.cost(q, w.session.hw),
    "/api/proof": lambda w, q: app.proof(),
    "/api/posture": lambda w, q: w.posture(),
    "/api/coding-agents": lambda w, q: app.coding_agents(),
}

#: Everything that changes something. POST and JSON only. Each does what the
#: command it returns does, and none of them moves traffic (invariant 8).
ACTIONS: dict[str, Callable[[Workbench, dict[str, Any]], Any]] = {
    "/api/plan": lambda w, b: w.session.preview(b),
    "/api/deploy": lambda w, b: w.session.deploy(b),
    "/api/stop": lambda w, b: w.session.stop(),
    "/api/measure": lambda w, b: w.session.measure(),
    "/api/try": lambda w, b: w.session.try_change(b),
    "/api/keep": lambda w, b: w.session.keep(),
    "/api/revert": lambda w, b: w.session.revert(),
    "/api/gateway": lambda w, b: app.gateway(w.session, b),
    "/api/wording": lambda w, b: app.set_technical(b),
    "/api/coding-agents/add": lambda w, b: app.add_to_agent(b),
}

#: The actions that answer with a stream, one JSON object a line. The agents' is a
#: POST although it changes nothing: a goal is private text, and a URL gets logged.
CHAT = "/api/chat"
STREAMS: dict[str, Callable[[Workbench, dict[str, Any], Callable[[dict[str, Any]], None]], None]]
STREAMS = {
    CHAT: lambda w, b, send: w.session.chat(b, send),
    "/api/agents": lambda w, b, send: app.agents(w.session, b, send),
}


class _RefusedError(Exception):
    """A request turned away before any handler ran."""

    def __init__(self, status: int, error: str, **headers: str) -> None:
        super().__init__(error)
        self.status, self.headers = status, headers


class Workbench(ThreadingHTTPServer):
    """The page's server: loopback only, one random token per launch."""

    daemon_threads = True
    #: On Windows SO_REUSEADDR lets a second program bind a port already in use.
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        # `HTTPServer.server_bind` resolves its own address with `getfqdn`,
        # a reverse DNS lookup that takes tens of seconds on some machines and
        # is the one network call this server would otherwise make at start.
        # The name is never used: the address is always loopback.
        socketserver.TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]

    def __init__(self, port: int = 0, session: app.Session | None = None) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.port: int = self.server_address[1]
        self.token = secrets.token_urlsafe(32)
        self.session = session or app.Session()
        #: The names a browser on this machine uses. A page that rebinds its own
        #: name to 127.0.0.1 still sends that name.
        self.hosts = frozenset({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})
        self.turned_away = 0

    @property
    def url(self) -> str:
        """Where to open the page. The token is in the fragment, which is not sent."""
        return f"http://127.0.0.1:{self.port}/#token={self.token}"

    def posture(self) -> dict[str, Any]:
        """What this server allows and what it has contacted, for the person to check."""
        return {
            "bound_to": f"127.0.0.1:{self.port}",
            "token_required": True,
            "accepted_hosts": sorted(self.hosts),
            "turned_away": self.turned_away,
            "telemetry": "none",
            "outbound": list(self.session.ledger.entries),
            "limits": [
                "The model's own address has no key. While it runs, any program on this "
                "computer can use it, and so may a web page that finds its port.",
                "The list shows requests onpar made and downloads it asked an engine for. "
                "It cannot see what an engine process sends by itself.",
            ],
        }

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A browser closing a tab mid-reply is not worth a traceback."""
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    """Checks the caller, then answers. Order: Host, Origin, token, route, body."""

    protocol_version = "HTTP/1.1"
    timeout = 60
    server: Workbench
    _unread = False

    def version_string(self) -> str:
        return "onpar"  # the default names the Python version

    def log_message(self, fmt: str, *args) -> None:  # noqa: A002
        return  # the workbench is not a web server; its access log is noise

    def end_headers(self) -> None:
        # Here so that no response can be sent without them, errors included.
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """What the base class calls for a request it cannot parse. Its body is HTML."""
        self.close_connection = True
        self._json(code, {"error": message or "bad request"})

    def _send(self, code: int, body: bytes, ctype: str, **headers: str) -> None:
        if self._unread:
            # Left on the connection, it would be taken for the next request.
            self.close_connection = True
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, payload: Any, **headers: str) -> None:
        body = json.dumps(payload, default=_json_default).encode()
        self._send(code, body, "application/json", **headers)

    def _dispatch(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        self._unread = "Content-Length" in self.headers or "Transfer-Encoding" in self.headers
        try:
            self._check_caller(path)
            if path in STATIC:
                if self.command != "GET":
                    raise _RefusedError(405, "use GET", Allow="GET")
                name, ctype = STATIC[path]
                self._send(200, (ASSET.parent / name).read_bytes(), ctype)
                return
            if path in ACTIONS or path in STREAMS:
                if self.command != "POST":
                    raise _RefusedError(405, "use POST", Allow="POST")
                body = self._body()
                if path in STREAMS:
                    self._stream(path, body)
                else:
                    self._json(200, ACTIONS[path](self.server, body))
                return
            if path not in ROUTES and path not in SESSION_ROUTES:
                raise _RefusedError(404, "not found")
            if self.command != "GET":
                raise _RefusedError(405, "use GET", Allow="GET")
            query = parse_qs(parsed.query)
            if path in ROUTES:
                self._json(200, ROUTES[path](query))
            else:
                flat = {k: v[0] for k, v in query.items()}
                self._json(200, SESSION_ROUTES[path](self.server, flat))
        except _RefusedError as e:
            self.server.turned_away += e.status in (401, 403)
            self._json(e.status, {"error": str(e)}, **e.headers)
        except app.Conflict as e:
            self._json(409, {"error": str(e), **e.extra})
        except ConnectionError:
            self.close_connection = True  # the page went away
        except (KeyError, ValueError) as e:
            # An unknown model is a normal outcome; report it as data.
            # `KeyError.__str__` is the repr of its argument, quotes and all.
            self._json(400, {"error": str(e.args[0] if e.args else e)})
        except Exception as e:  # noqa: BLE001
            # Anything else is the server's problem, not the request's — a
            # missing $ONPAR_CATALOG file raises FileNotFoundError on every
            # catalogue route for the life of the process. Uncaught, the socket
            # closes with no response at all and the panel shows a bare network
            # error. Report it as JSON like everything else.
            self._json(500, {"error": str(e)})

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _dispatch  # noqa: N815

    def _check_caller(self, path: str) -> None:
        """Is this our page, in a browser on this machine? See ADR-0032."""
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0].strip().lower() not in self.server.hosts:
            raise _RefusedError(403, "this server does not answer to that Host")
        origins = self.headers.get_all("Origin") or []
        ours = {f"http://{h}" for h in self.server.hosts}
        if self.command not in ("GET", "HEAD") and any(o.lower() not in ours for o in origins):
            raise _RefusedError(403, "this request came from another site")
        if not path.startswith("/api/"):
            return
        given = self.headers.get_all("Authorization") or []
        scheme, _, token = (given[0] if len(given) == 1 else "").partition(" ")
        # Bytes, because `compare_digest` refuses text that is not ASCII.
        if scheme.lower() != "bearer" or not hmac.compare_digest(
            token.strip().encode("utf-8", "replace"), self.server.token.encode()
        ):
            raise _RefusedError(
                401,
                "this needs the key onpar printed when it started; open that address again",
                **{"WWW-Authenticate": "Bearer"},
            )

    def _body(self) -> dict[str, Any]:
        """The JSON object of a POST, or the refusal."""
        # A form or an image tag on another site cannot send this type without
        # asking permission first, and nothing here grants it.
        if self.headers.get_content_type() != "application/json" or not self.headers.get(
            "Content-Type"
        ):
            raise _RefusedError(415, "send application/json")
        sizes = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") or len(sizes) != 1 or not sizes[0].isdecimal():
            raise _RefusedError(411, "send one Content-Length")
        if len(sizes[0]) > 9 or int(sizes[0]) > MAX_BODY_BYTES:
            raise _RefusedError(413, f"the body is over {MAX_BODY_BYTES:,} bytes")
        try:
            raw = self.rfile.read(int(sizes[0]))
            self._unread = False
            doc = json.loads(raw)
        except (ValueError, RecursionError) as e:
            raise _RefusedError(400, f"the body is not JSON: {e}") from e
        if not isinstance(doc, dict):
            raise _RefusedError(400, "the body must be a JSON object")
        return doc

    def _stream(self, path: str, body: dict[str, Any]) -> None:
        """One JSON object per line, as each arrives."""
        started = False

        def send(event: dict[str, Any]) -> None:
            nonlocal started
            if not started:
                started = True
                self.close_connection = True  # the stream ends when the connection does
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Connection", "close")
                self.end_headers()
            self.wfile.write(json.dumps(event).encode() + b"\n")
            self.wfile.flush()

        STREAMS[path](self.server, body, send)


def _json_default(o: object):
    try:
        return asdict(o)  # type: ignore[arg-type]
    except TypeError:
        return str(o)


def serve(port: int = DEFAULT_PORT, *, app_mode: bool = False, open_browser: bool = True) -> int:
    """Run the page's server until told to stop, then stop any engine it started.

    Args:
        port: 0 picks a free one.
        app_mode: a window shell is the caller. Print one JSON line on stdout and
            stop when stdin closes, which is how the shell's exit is noticed.
        open_browser: open the page. Ignored in `app_mode`; the shell shows it.
    """
    server = Workbench(port)

    def stop(*_: object) -> None:
        # `shutdown` waits for `serve_forever` to return, so not on its thread.
        threading.Thread(target=server.shutdown, daemon=True).start()

    # SIGTERM and SIGHUP end a process without unwinding it, which would leave
    # the engine holding the memory. Off the main thread this cannot be set.
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            with contextlib.suppress(ValueError, OSError):
                signal.signal(getattr(signal, name), stop)

    if app_mode:

        def until_eof() -> None:
            with contextlib.suppress(OSError, ValueError):
                # Not `sys.stdin.read`: a thread blocked inside that holds a lock the
                # interpreter needs to exit, and aborts it.
                while os.read(sys.stdin.fileno(), 4096):
                    pass
            stop()

        threading.Thread(target=until_eof, daemon=True).start()
        print(json.dumps({"url": server.url, "port": server.port}), flush=True)
    else:
        print(f"\n  onpar → {server.url}")
        print("  this machine only · the address holds a one-time key · no telemetry")
        print("  ^C stops it, and any model it started\n", flush=True)
        if open_browser:
            # Headless is a normal state, not an error worth reporting.
            with contextlib.suppress(Exception):
                webbrowser.open(server.url)
    try:
        server.serve_forever(poll_interval=0.1)
    except KeyboardInterrupt:
        if not app_mode:
            print("\n  stopping\n")
    finally:
        server.server_close()
        server.session.close()
    return 0


def demo() -> None:
    assert ASSET.exists(), "workbench.html must ship with the package"

    hw = _hardware()
    assert "usable_gb" in hw and "not measurements" in hw["roofline_note"]

    f = _fit("8k", 2)
    assert {"hardware", "feasible", "rejected", "runtime"} <= f.keys()

    w = _where("qwen3-32b", "8k", 1)
    assert w["placements"] and any(p["feasible"] for p in w["placements"])
    assert all(p["reason"] for p in w["placements"] if not p["feasible"])

    # The cost figure's denominator must travel with it.
    cheap = [p for p in w["placements"] if p["usd_per_mtok"]]
    assert cheap and all(p["aggregate_tokens_per_sec"] for p in cheap)

    assert "weights" in _explain({"model": ["qwen3-32b"], "context": ["8k"]})["arithmetic"]

    # Not `len(...) == len(...)`: that comprehension emits one row per model by
    # construction, so it held however badly the fields were mapped.
    src = {m.id: m for m in catalog.load()}
    rows = {r["id"]: r for r in _catalog()["models"]}
    assert rows.keys() == src.keys(), "catalogue rows must not drop or invent a model"
    for mid, r in rows.items():
        m = src[mid]
        assert (r["params_b"], r["repo"], r["license"]) == (m.params_b, m.repo, m.license), mid
        # active_b is meaningful only for MoE; a dense model must not report one.
        assert r["active_b"] == (m.active_b if m.is_moe else None), mid

    # Every route must be JSON-serialisable — a workbench that 500s on render
    # is worse than one that is absent. Routes that take no model ignore the
    # argument, so pass it to all of them: the old spelling guessed which routes
    # needed it from their path, and half that guess ("model" in path) was never
    # true of any route.
    for fn in ROUTES.values():
        json.dumps(
            fn({"model": ["qwen3-32b"], "goal": ["chat for my team"]}), default=_json_default
        )

    # No route hands the serialiser a raw object today, so its fallback is only
    # reachable from here.
    assert _json_default(hardware.detect())["usable_bytes"] == hardware.detect().usable_bytes
    assert _json_default(ASSET) == str(ASSET)

    # A GET changes nothing, and nothing at all moves traffic.
    for name in ("deploy", "apply", "promote", "cutover", "rollback", "pull"):
        assert not any(name in p for p in ROUTES), f"{name} must not be a GET"
    for name in ("promote", "cutover", "rollback", "advance"):
        assert not any(name in p for p in ACTIONS), f"{name} is not this app's to do"
    changes = ACTIONS.keys() | STREAMS.keys()
    assert not changes & (ROUTES.keys() | SESSION_ROUTES.keys())

    # The page's own files must exist, and the policy must leave no inline script.
    for name, _ctype in STATIC.values():
        assert (ASSET.parent / name).is_file(), f"{name} must ship with the package"
    assert "unsafe" not in SECURITY_HEADERS["Content-Security-Policy"]
    assert MAX_BODY_BYTES > app.MAX_CHAT_CHARS, "a full conversation must fit in a request"

    print(f"workbench: {len(ROUTES) + len(SESSION_ROUTES)} reads, {len(changes)} actions")
    print("ok")


if __name__ == "__main__":
    demo()
