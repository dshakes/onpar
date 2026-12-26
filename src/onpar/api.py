"""The job API — `onpar api`, for a host platform that embeds the crew.

See ADR-0026. An authenticated HTTP/1.1 JSON surface over `crew.conduct`:

- **No open mode.** Without a token file the server does not start. The file
  holds SHA-256 digests only, so reading it does not let anyone in.
- **A token names one tenant and one role.** Every path is built from the
  tenant on the token, never from anything in the request, and another tenant's
  run id is a 404 like any id that does not exist.
- **Refusals come first.** Host, then token, then route, then role, then body.
  Nothing touches the filesystem on behalf of a request that fails one.
- **Every authenticated request is one audit line**, and so is every failed
  authentication. The line never carries a goal, a body or a credential.
- **Nothing here moves traffic**, starts a server or names a model endpoint.

It speaks plain HTTP. Terminate TLS in front of it.

Stdlib only, like everything `onpar fit` can reach.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import io
import ipaddress
import json
import os
import queue
import re
import secrets
import socket
import stat
import sys
import threading
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from typing import Any
from urllib.parse import parse_qs

from . import catalog, crew, engine, hardware, intent, sdk, ui
from .hardware import Hardware
from .observe import state_dir

__all__ = [
    "ROLES",
    "ROUTES",
    "ApiServer",
    "Token",
    "TokenFileError",
    "demo",
    "load_tokens",
    "new_token",
    "serve",
]

#: Largest request body read. The only body is one goal, so this is generous;
#: raise it only together with `MAX_GOAL_CHARS`.
MAX_BODY_BYTES = 64 * 1024

#: Request line plus headers. The standard library alone allows about 100
#: headers of 64 KiB each, parsed before the token is checked: 120 tokenless
#: connections held 735 MB (measured in review, 2026-12-24).
MAX_HEADER_BYTES = 32 * 1024

#: Lines the audit log takes per second for requests with no valid token. More
#: are counted, and the count is written on the next line that is kept. Without
#: this a tokenless caller wrote 2 MB/s of audit log, and a full disk answers
#: every authenticated request with 500.
MAX_UNAUTH_AUDIT_PER_SECOND = 5

#: Path characters kept in an audit line for a request with no valid token.
UNAUTH_PATH_CHARS = 32

#: Largest context (tokens) and concurrency a sizing route accepts. Above these
#: the arithmetic overflowed into a 500. Far past any real deployment.
MAX_SIZING = 10**9

#: Longest goal accepted. A goal is a sentence or a paragraph. It is written to
#: the tenant's run log and matched against word lists, so length costs both.
MAX_GOAL_CHARS = 2000

#: Runs one tenant may have in flight. A run is CPU-bound for about a second, so
#: this is fairness between tenants, not throughput. Raise it on a big machine.
MAX_RUNS_PER_TENANT = 2

#: Runs in flight across every tenant. Python runs them on one core.
MAX_RUNS = 8

#: Runs a listing returns, newest first. Each one costs a file read.
MAX_LISTED_RUNS = 100

#: Seconds a client has to deliver its whole request, and to accept each write.
#: The first is a deadline and not an idle timeout: one byte every nine seconds
#: would keep an idle timeout alive for days.
IO_TIMEOUT_SECONDS = 10

#: Connections served at once, each one a thread. Beyond it a caller gets a 503.
#: Callers with no token count too, so a public deployment needs a proxy that
#: limits connections per client in front.
MAX_CONNECTIONS = 128

#: What each role may do. A method that is not listed is refused.
ROLES: dict[str, frozenset[str]] = {
    "viewer": frozenset({"GET"}),
    "operator": frozenset({"GET", "POST"}),
}

# Matched with `fullmatch`: `$` would accept a trailing newline.
_TENANT = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
#: Exactly what `crew.conduct` generates.
_RUN_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}")

_POSIX = os.name == "posix"


# --------------------------------------------------------------------------- #
# Tokens
# --------------------------------------------------------------------------- #


class TokenFileError(ValueError):
    """The token file is missing, readable by others or malformed.

    Messages name the entry and the field, never the value: someone who pastes
    a plaintext token in the wrong place must not find it in a log.
    """


@dataclass(frozen=True, slots=True)
class Token:
    """One caller: whose data it sees, what it may do, what the log calls it."""

    token_sha256: str = field(repr=False)
    tenant: str
    role: str
    name: str

    def __post_init__(self) -> None:
        for key, ok, want in (
            ("token_sha256", _DIGEST.fullmatch, "64 lowercase hex characters"),
            ("tenant", _TENANT.fullmatch, "lowercase letters, digits and hyphens, at most 63"),
            ("role", ROLES.__contains__, f"one of {', '.join(ROLES)}"),
            ("name", _NAME.fullmatch, "letters, digits, dot, underscore and hyphen, at most 63"),
        ):
            value = getattr(self, key)
            if not isinstance(value, str) or not ok(value):
                raise TokenFileError(f"{key} must be {want}")


def _digest(token: str) -> str:
    # A plain hash is enough because tokens are 256 random bits. It would not be
    # for a password.
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


def new_token(tenant: str, role: str, name: str) -> tuple[str, dict[str, str]]:
    """(plaintext, token-file entry). The entry holds only the digest."""
    token = secrets.token_urlsafe(32)
    t = Token(_digest(token), tenant, role, name)
    return token, {f.name: getattr(t, f.name) for f in fields(Token)}


def load_tokens(path: Path) -> tuple[Token, ...]:
    """Read and validate a token file.

    Raises:
        TokenFileError: if it is missing, not private to its owner, or malformed.
    """
    try:
        with path.open(encoding="utf-8") as fh:
            # The open file, not the path: the two can differ by the time of a
            # second lookup.
            info = os.fstat(fh.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise TokenFileError(f"{path} is not a regular file")
            if not _POSIX:
                print(
                    f"onpar api: no POSIX modes here, so who can read {path} was not checked",
                    file=sys.stderr,
                )
            elif info.st_mode & 0o077:
                raise TokenFileError(
                    f"{path} is open to group or others (mode {info.st_mode & 0o777:04o}); "
                    f"run: chmod 600 {path}"
                )
            data = json.load(fh)
    except OSError as e:
        raise TokenFileError(f"cannot read the token file {path}: {e.strerror}") from e
    except TokenFileError:
        raise
    except (ValueError, RecursionError) as e:
        raise TokenFileError(f"{path} is not valid JSON") from e

    if not isinstance(data, list) or not data:
        raise TokenFileError(f"{path} must be a JSON list with at least one token entry")
    want = {f.name for f in fields(Token)}
    out: list[Token] = []
    for i, entry in enumerate(data, 1):
        if not isinstance(entry, dict) or set(entry) != want:
            raise TokenFileError(
                f"{path}, entry {i}: must have exactly the fields {', '.join(sorted(want))}"
            )
        try:
            out.append(Token(**entry))
        except TokenFileError as e:
            raise TokenFileError(f"{path}, entry {i}: {e}") from e
    if len({t.token_sha256 for t in out}) != len(out):
        raise TokenFileError(f"{path} lists the same token twice")
    if len({(t.tenant, t.name) for t in out}) != len(out):
        raise TokenFileError(f"{path} gives two tokens of one tenant the same name")
    return tuple(out)


# --------------------------------------------------------------------------- #
# Server state
# --------------------------------------------------------------------------- #


class ApiError(Exception):
    """A refusal, with everything the caller is told about it."""

    def __init__(
        self, status: int, code: str, message: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.headers = headers or {}

    def payload(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": str(self)}}


def _no_such_run() -> ApiError:
    # One message for every reason, so the answer does not say which it was.
    return ApiError(404, "run_not_found", "no such run")


def _failure(e: BaseException) -> str:
    """What failed and where, without the message: it could quote a goal."""
    frames = traceback.extract_tb(e.__traceback__)
    at = f" at {frames[-1].filename}:{frames[-1].lineno}" if frames else ""
    return f"{type(e).__name__}{at}"


class _Runs:
    """The runs in flight: how many, which, and a signal when one moves."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._count: Counter[str] = Counter()
        self._live: set[tuple[str, str]] = set()
        self.version = 0

    def reserve(self, tenant: str) -> None:
        with self._cond:
            if self._count[tenant] >= MAX_RUNS_PER_TENANT or self._count.total() >= MAX_RUNS:
                # A run takes about a second, hence the hint.
                raise ApiError(
                    429, "too_many_runs", "too many runs in flight; retry", {"Retry-After": "1"}
                )
            self._count[tenant] += 1

    def release(self, tenant: str, run_id: str) -> None:
        with self._cond:
            self._count[tenant] -= 1
            self._live.discard((tenant, run_id))
            self._changed()

    def progressed(self, tenant: str, run_id: str) -> None:
        with self._cond:
            self._live.add((tenant, run_id))
            self._changed()

    def _changed(self) -> None:
        self.version += 1
        self._cond.notify_all()

    def live(self, tenant: str, run_id: str) -> bool:
        with self._cond:
            return (tenant, run_id) in self._live

    def wait_past(self, version: int, timeout: float) -> bool:
        with self._cond:
            return self._cond.wait_for(lambda: self.version != version, timeout)


class ApiServer(ThreadingHTTPServer):
    """One process, many tenants. State is on disk; this holds only what is in flight."""

    daemon_threads = True
    #: On Windows SO_REUSEADDR lets a second program bind a port already in use.
    allow_reuse_address = os.name != "nt"

    def __init__(
        self,
        address: tuple[str, int],
        *,
        tokens: Iterable[Token],
        root: Path,
        allow_hosts: Iterable[str] = (),
        hw: Hardware | None = None,
    ) -> None:
        self.tokens = tuple(tokens)
        if not self.tokens:
            raise TokenFileError("no tokens; there is no open mode")
        self.hw = hw
        self.runs = _Runs()
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self._audit_lock = threading.Lock()
        self._unauth = [0.0, 0, 0]  # second, lines kept in it, lines dropped since
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root = root.resolve()
        # Not a legal tenant name, so no tenant directory can collide with it.
        self.audit_path = self.root / "audit.jsonl"
        # Opened before the port is: a server that cannot keep its log does not start.
        os.close(self._open_audit())

        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, Handler)
        host, port = self.server_address[:2]
        names = {"127.0.0.1", "localhost", "[::1]"}
        if not ipaddress.ip_address(host).is_unspecified:
            names.add(f"[{host}]" if ":" in host else str(host))
        self.allowed_hosts = {f"{n}:{port}" for n in names} | {h.lower() for h in allow_hosts}

    def server_bind(self) -> None:
        # Not HTTPServer's: that one looks the address up in DNS for a name
        # nothing here uses.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = str(self.server_address[0]), self.server_address[1]

    # -- connections ------------------------------------------------------- #

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._slots.acquire(blocking=False):
            body = json.dumps(ApiError(503, "busy", "too many connections; retry").payload())
            # Closing on unread bytes can cost the caller the answer, so take what
            # has already arrived. Never wait for more: this is the accept loop.
            with contextlib.suppress(OSError):
                request.setblocking(False)
                request.recv(65536)
            with contextlib.suppress(OSError):
                request.sendall(
                    f"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\n"
                    f"Content-Length: {len(body)}\r\nRetry-After: 1\r\n"
                    f"Connection: close\r\n\r\n{body}".encode()
                )
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except RuntimeError:  # no thread to be had, so nothing will release the slot
            self._slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        e = sys.exception()
        if e is not None and not isinstance(e, OSError):  # an OSError is a client that left
            print(f"onpar api: {_failure(e)}", file=sys.stderr)

    # -- who is calling ---------------------------------------------------- #

    def authenticate(self, authorization: list[str]) -> Token:
        """The caller, or a 401 that does not say what was wrong."""
        scheme, _, token = (authorization[0] if len(authorization) == 1 else "").partition(" ")
        found = None
        if scheme.lower() == "bearer" and token.strip():
            digest = _digest(token.strip())
            for t in self.tokens:  # all of them, so timing does not say which matched
                if hmac.compare_digest(digest, t.token_sha256):
                    found = t
        if found is None:
            raise ApiError(
                401,
                "unauthorized",
                "a valid bearer token is required",
                {"WWW-Authenticate": "Bearer"},
            )
        return found

    # -- audit ------------------------------------------------------------- #

    def _open_audit(self) -> int:
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.audit_path, flags, 0o600)
        if _POSIX:
            os.fchmod(fd, 0o600)  # the mode above applies only to a file it creates
        return fd

    def audit(self, **entry: Any) -> None:
        """Append one line. JSON escaping is what keeps a caller's bytes on it."""
        line = json.dumps({"ts": datetime.now(UTC).isoformat(), **entry}).encode() + b"\n"
        with self._audit_lock:
            # Opened per line, so a rotated file is picked up.
            fd = self._open_audit()
            try:
                size = os.fstat(fd).st_size
                if os.write(fd, line) != len(line):
                    # A fragment left behind would be glued to the next line.
                    os.ftruncate(fd, size)
                    raise OSError("short write to the audit log")
            finally:
                os.close(fd)

    def unauth_budget(self, now: float) -> int | None:
        """How many tokenless lines were dropped since the last kept one, or None to drop."""
        with self._audit_lock:
            window = self._unauth
            if int(now) != window[0]:
                window[0], window[1] = int(now), 0
            if window[1] >= MAX_UNAUTH_AUDIT_PER_SECOND:
                window[2] += 1
                return None
            window[1] += 1
            dropped, window[2] = window[2], 0
            return dropped

    # -- tenant state ------------------------------------------------------ #

    def _inside(self, tenant: str, *parts: str) -> Path | None:
        """A path under this tenant's directory, or None if anything on the way
        is a symlink. Every caller validates `parts` against a pattern first;
        this is the second check, on what the filesystem says."""
        if not _TENANT.fullmatch(tenant):
            return None
        path = self.root.joinpath(tenant, *parts)
        return path if path.resolve() == path else None

    def run_log(self, tenant: str, run_id: str) -> Path:
        """The log of one of this tenant's runs, or the 404."""
        log = None
        if _RUN_ID.fullmatch(run_id):
            log = self._inside(tenant, "crew", run_id, "events.jsonl")
        if log is None or not log.is_file():
            raise _no_such_run()
        return log

    def run_ids(self, tenant: str) -> list[str]:
        """This tenant's run ids, newest first."""
        base = self._inside(tenant, "crew")
        if base is None or not base.is_dir():
            return []
        return sorted((p.name for p in base.iterdir() if _RUN_ID.fullmatch(p.name)), reverse=True)

    def start(self, tenant: str, goal: str) -> str:
        """Start a run in the background and return its id."""
        # What `conduct` opens. A symlink here would read or write elsewhere.
        for parts in ((), ("crew",), ("crew", "memory.json")):
            if self._inside(tenant, *parts) is None:
                raise ApiError(500, "state_refused", "the tenant's state directory was refused")
        home = self.root / tenant
        home.mkdir(exist_ok=True, mode=0o700)

        self.runs.reserve(tenant)
        first: queue.SimpleQueue[str] = queue.SimpleQueue()

        def work() -> None:
            run_id = ""

            def on_event(e: crew.Event) -> None:
                nonlocal run_id
                self.runs.progressed(tenant, e.run)
                if not run_id:
                    run_id = e.run
                    first.put(run_id)

            try:
                crew.conduct(goal, hw=self.hw, home=home, on_event=on_event)
            except Exception as e:  # noqa: BLE001 - a thread has nobody to raise to
                # The log has no verdict, so the run reads as incomplete.
                print(f"onpar api: run {run_id or '?'} failed: {_failure(e)}", file=sys.stderr)
            finally:
                self.runs.release(tenant, run_id)
                first.put("")

        try:
            threading.Thread(target=work, daemon=True).start()
        except RuntimeError:
            self.runs.release(tenant, "")
            raise
        run_id = ""
        with contextlib.suppress(queue.Empty):
            # The goal is the first event, written before any work is done.
            run_id = first.get(timeout=IO_TIMEOUT_SECONDS)
        if not run_id:
            raise ApiError(500, "run_failed", "the run did not start")
        return run_id


# --------------------------------------------------------------------------- #
# Runs, read back from their logs
# --------------------------------------------------------------------------- #

_EVENT_FIELDS = frozenset(f.name for f in fields(crew.Event))


def _events(log: Path) -> list[tuple[str, crew.Event]]:
    """(line, event) for each complete line. A line still being written waits."""
    out = []
    for line in log.read_text(encoding="utf-8").split("\n")[:-1]:
        try:
            out.append(
                (
                    line,
                    crew.Event(**{k: v for k, v in json.loads(line).items() if k in _EVENT_FIELDS}),
                )
            )
        except (ValueError, TypeError, AttributeError):
            break  # damaged from here on, so the run reads as incomplete
    return out


def _started(run_id: str) -> str | None:
    """When a run began, in UTC. `crew` puts local time in the id."""
    try:
        return datetime.strptime(run_id[:15], "%Y%m%d-%H%M%S").astimezone(UTC).isoformat()
    except ValueError:
        return None


def _load(server: ApiServer, tenant: str, run_id: str) -> tuple[crew.Run, str]:
    """(run, status). `incomplete` means it ended with no verdict."""
    log = server.run_log(tenant, run_id)
    live = server.runs.live(tenant, run_id)  # before the read, so "finished" is never early
    events = [e for _, e in _events(log)]
    run = crew.Run(goal=events[0].name if events else "", id=run_id, events=events)
    if live:
        return run, "running"
    return run, "incomplete" if run.verdict == "INCOMPLETE" else "finished"


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #

#: (status, body). An iterator is a stream of Server-Sent Events.
Answer = tuple[int, dict[str, Any] | Iterator[bytes] | None]


def _create_run(req: Handler, who: Token) -> Answer:
    try:
        body = json.loads(req.body())
    except (ValueError, RecursionError) as e:
        raise ApiError(400, "bad_json", "the body is not valid JSON") from e
    if not isinstance(body, dict) or set(body) != {"goal"}:
        # Refused, not ignored: a caller that sends a brain endpoint must learn
        # that it did nothing.
        raise ApiError(400, "bad_request", 'the body must be {"goal": "..."} and nothing else')
    goal = body["goal"]
    if not isinstance(goal, str) or not goal.strip():
        raise ApiError(400, "bad_request", "goal must be a non-empty string")
    if len(goal) > MAX_GOAL_CHARS:
        raise ApiError(400, "goal_too_long", f"goal is over {MAX_GOAL_CHARS} characters")
    req.run_id = req.server.start(who.tenant, goal)
    _, status = _load(req.server, who.tenant, req.run_id)
    return 202, {"id": req.run_id, "status": status}


def _list_runs(req: Handler, who: Token) -> Answer:
    ids = req.server.run_ids(who.tenant)
    rows = []
    for run_id in ids[:MAX_LISTED_RUNS]:
        try:
            run, status = _load(req.server, who.tenant, run_id)
        except (ApiError, OSError, ValueError):
            continue  # a symlink, no log yet, a log removed meanwhile, or bytes that are not text
        rows.append(
            {
                "id": run_id,
                "goal": run.goal,
                "verdict": run.verdict,
                "started": _started(run_id),
                "status": status,
            }
        )
    return 200, {"runs": rows, "truncated": len(ids) > MAX_LISTED_RUNS}


def _get_run(req: Handler, who: Token, run_id: str) -> Answer:
    run, status = _load(req.server, who.tenant, run_id)
    req.run_id = run_id
    return 200, {**run.to_dict(), "status": status, "started": _started(run_id)}


def _run_events(req: Handler, who: Token, run_id: str) -> Answer:
    server = req.server
    log = server.run_log(who.tenant, run_id)
    req.run_id = run_id
    last = req.headers.get("Last-Event-ID", "").strip()
    if not re.fullmatch(r"[0-9]{0,9}", last):
        raise ApiError(400, "bad_request", "Last-Event-ID must be the id of an event")
    after = int(last) if last else -1

    if last and not server.runs.live(who.tenant, run_id):
        done = _events(log)
        if not done or done[-1][1].seq <= after:
            # An EventSource reconnects whenever a stream ends. 204 stops it.
            return 204, None

    def stream() -> Iterator[bytes]:
        seen = after
        while True:
            # Both before the read: a change after them is caught by the next turn.
            version, live = server.runs.version, server.runs.live(who.tenant, run_id)
            for line, e in _events(log):
                if e.seq > seen:
                    seen = e.seq
                    yield f"id: {e.seq}\ndata: {line}\n\n".encode()
            if not live:
                return
            if not server.runs.wait_past(version, 1.0):
                yield b": waiting\n\n"  # a write is how a departed client is noticed

    return 200, stream()


def _sizing(req: Handler) -> tuple[int, int]:
    try:
        ctx, conc = sdk.parse_size(req.query("context", "32k")), int(req.query("concurrency", "1"))
    except (ValueError, OverflowError) as e:
        raise ApiError(400, "bad_request", "context or concurrency is not a size") from e
    if not (1 <= ctx <= MAX_SIZING and 1 <= conc <= MAX_SIZING):
        raise ApiError(
            400, "bad_request", f"context and concurrency must be between 1 and {MAX_SIZING}"
        )
    return ctx, conc


def _get_fit(req: Handler, who: Token) -> Answer:
    ctx, conc = _sizing(req)
    return 200, engine.fit(context=ctx, concurrency=conc, hw=req.server.hw).to_dict()


def _get_models(req: Handler, who: Token) -> Answer:
    return 200, ui._catalog()


def _get_where(req: Handler, who: Token) -> Answer:
    model = req.query("model", "")
    if not model:
        raise ApiError(400, "bad_request", "model is required")
    ctx, conc = _sizing(req)
    try:
        catalog.get(model)
    except KeyError as e:
        raise ApiError(404, "unknown_model", "no such model in the catalogue") from e
    return 200, ui._where(model, str(ctx), conc)


#: Every route that needs a token, which is every route except `/healthz`.
#: Matched on the raw path: nothing is percent-decoded, so `%2e%2e` and `%2f`
#: stay the literal characters no pattern accepts. Nothing here moves traffic,
#: starts a model server or changes a gateway phase (invariant 8).
ROUTES: tuple[tuple[str, str, Callable[..., Answer]], ...] = (
    ("POST", r"/v1/runs", _create_run),
    ("GET", r"/v1/runs", _list_runs),
    ("GET", r"/v1/runs/([^/]+)", _get_run),
    ("GET", r"/v1/runs/([^/]+)/events", _run_events),
    ("GET", r"/v1/fit", _get_fit),
    ("GET", r"/v1/models", _get_models),
    ("GET", r"/v1/where", _get_where),
)


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #


class _DeadlineReader(io.RawIOBase):
    """Socket reads that all share one deadline, however the bytes trickle in."""

    def __init__(
        self, sock: socket.socket, seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._sock, self._clock = sock, clock
        self._deadline = clock() + seconds
        # One request per connection, so one budget covers it: the headers,
        # and the most body `_drain` will read.
        self._left = MAX_HEADER_BYTES + 4 * MAX_BODY_BYTES

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        left = self._deadline - self._clock()
        if left <= 0:
            raise TimeoutError("the request took too long to arrive")
        if self._left <= 0:
            return 0  # reads as end of stream: the request is malformed, the connection closes
        self._sock.settimeout(left)
        got = self._sock.recv_into(buffer, min(len(buffer), self._left))
        self._left -= got
        return got


class Handler(BaseHTTPRequestHandler):
    """One request per connection, so a refused body can never be read as the next one."""

    protocol_version = "HTTP/1.1"
    server: ApiServer

    def setup(self) -> None:
        super().setup()
        self.rfile.close()
        self.rfile = io.BufferedReader(_DeadlineReader(self.connection, IO_TIMEOUT_SECONDS))
        self.run_id = ""
        self._body_read = False

    def version_string(self) -> str:
        return "onpar"  # the default names the Python version

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return  # the audit log is the log

    def __getattr__(self, name: str) -> Any:
        # The base class looks up `do_<METHOD>` and answers an unknown one itself,
        # in HTML and unauthenticated. Every method goes the same way instead.
        if name.startswith("do_"):
            return self._dispatch
        raise AttributeError(name)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """What the base class calls for a request it could not parse."""
        self._send(code, ApiError(code, "bad_request", HTTPStatus(code).phrase).payload(), {})

    # -- reading ----------------------------------------------------------- #

    def query(self, name: str, default: str) -> str:
        return parse_qs(self.path.partition("?")[2]).get(name, [default])[0]

    def _length(self) -> int:
        """The declared body length, or the refusal."""
        sizes = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") is not None or not sizes:
            raise ApiError(411, "length_required", "send the body with a Content-Length")
        if len(sizes) > 1 or not re.fullmatch(r"[0-9]+", sizes[0]):
            raise ApiError(400, "bad_request", "Content-Length is malformed")
        # Compared by length first: Python refuses to parse thousands of digits.
        if len(sizes[0]) > 18 or int(sizes[0]) > MAX_BODY_BYTES:
            raise ApiError(413, "body_too_large", f"the body is over {MAX_BODY_BYTES} bytes")
        return int(sizes[0])

    def body(self) -> bytes:
        length = self._length()
        self._body_read = True
        try:
            data = self.rfile.read(length)
        except TimeoutError as e:
            raise ApiError(408, "timeout", "the body took too long to arrive") from e
        if len(data) != length:
            raise ApiError(400, "bad_request", "the body is shorter than its Content-Length")
        return data

    def _drain(self) -> None:
        """Read off a body nobody wanted. Closing on unread bytes resets the
        connection, and the caller would lose the answer that explains why."""
        get = getattr(getattr(self, "headers", None), "get", None)
        declared = (get("Content-Length", "") if get else "") or ""
        if self._body_read or not re.fullmatch(r"[0-9]{1,18}", declared):
            return
        left = min(int(declared), 4 * MAX_BODY_BYTES)
        with contextlib.suppress(OSError):
            while left > 0 and (chunk := self.rfile.read(min(left, 65536))):
                left -= len(chunk)

    # -- answering --------------------------------------------------------- #

    def _dispatch(self) -> None:
        who: Token | None = None
        path = self.path.partition("?")[0]
        extra: dict[str, str] = {}
        payload: Any
        try:
            # HTTP/0.9 has no headers. What the handler then holds varies by
            # Python version (nothing, or something that is not a message), so
            # ask only for the method needed.
            get_all = getattr(getattr(self, "headers", None), "get_all", None)
            hosts = (get_all("Host") if get_all else None) or []
            if len(hosts) != 1 or hosts[0].strip().lower() not in self.server.allowed_hosts:
                # A page that rebinds its name to this address sends its own name.
                raise ApiError(421, "wrong_host", "this server does not answer to that Host")
            if path == "/healthz":
                if self.command != "GET":
                    raise ApiError(405, "method_not_allowed", "use GET", {"Allow": "GET"})
                status, payload = 200, {"ok": True}
            else:
                who = self.server.authenticate(self.headers.get_all("Authorization") or [])
                status, payload = self._route(who, path)
        except ApiError as e:
            status, payload, extra = e.status, e.payload(), e.headers
        except Exception as e:  # noqa: BLE001 - the caller gets JSON, the operator gets the place
            print(f"onpar api: {_failure(e)}", file=sys.stderr)
            status, payload = 500, ApiError(500, "internal", "internal error").payload()

        if who is not None:
            dropped = 0
        elif status == 401:
            # Budget is drawn down only by real failed-auth attempts, so a
            # flood of healthz or wrong-Host probes cannot exhaust it and
            # make the next genuine 401 vanish from the audit log.
            dropped = self.server.unauth_budget(time.time())
        else:
            dropped = None
        if who is not None or (status == 401 and dropped is not None):
            try:
                self.server.audit(
                    name=who.name if who else None,
                    tenant=who.tenant if who else None,
                    role=who.role if who else None,
                    method=self.command[:16],
                    # Without the query, which is where a caller would misplace a secret.
                    path=path[: 200 if who else UNAUTH_PATH_CHARS],
                    status=int(status),
                    **({"dropped": dropped} if dropped else {}),
                    run=self.run_id or None,
                    remote=self.client_address[0],
                )
            except OSError as e:
                # No line, no answer.
                print(f"onpar api: audit log: {_failure(e)}", file=sys.stderr)
                gone = ApiError(500, "audit_unavailable", "the request could not be logged")
                status, payload, extra = 500, gone.payload(), {}
        self._send(status, payload, extra)
        self._drain()

    def _route(self, who: Token, path: str) -> Answer:
        matches = [(m, hit, fn) for m, p, fn in ROUTES if (hit := re.fullmatch(p, path))]
        if not matches:
            raise ApiError(404, "not_found", "no such route")
        chosen = next(((hit, fn) for m, hit, fn in matches if m == self.command), None)
        if chosen is None:
            allow = ", ".join(sorted(m for m, _, _ in matches))
            raise ApiError(405, "method_not_allowed", f"use {allow}", {"Allow": allow})
        if self.command not in ROLES.get(who.role, frozenset()):
            raise ApiError(403, "forbidden", f"the {who.role} role may not {self.command}")
        hit, fn = chosen
        return fn(self, who, *hit.groups())

    def _send(self, status: int, payload: Any, extra: dict[str, str]) -> None:
        # Otherwise a request with no version gets a body and no status line.
        self.request_version = self.protocol_version
        self.connection.settimeout(IO_TIMEOUT_SECONDS)
        streaming = isinstance(payload, Iterator)
        body = b"" if streaming or payload is None else json.dumps(payload, default=str).encode()
        self.send_response(status)
        if payload is not None:
            self.send_header(
                "Content-Type", "text/event-stream" if streaming else "application/json"
            )
            if not streaming:  # a stream ends when the connection does
                self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command == "HEAD":
            return
        for chunk in payload if streaming else (body,):
            self.wfile.write(chunk)


def _loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def serve(
    *,
    tokens: Iterable[Token],
    host: str = "127.0.0.1",
    port: int = 7272,
    root: Path | None = None,
    allow_hosts: Iterable[str] = (),
) -> int:
    """Serve until interrupted."""
    server = ApiServer(
        (host, port),
        tokens=tokens,
        root=root or state_dir() / "api",
        allow_hosts=allow_hosts,
        # Once: detection spawns subprocesses, and a viewer could loop on /v1/fit.
        hw=hardware.detect(),
    )
    if not _loopback(host):
        print(
            f"\n  WARNING: bound to {host}, which other machines may reach, and this server\n"
            "  speaks plain HTTP. Tokens and goals cross the network readable unless TLS is\n"
            "  terminated in front of it.",
            file=sys.stderr,
        )
    shown = f"[{host}]" if ":" in host else host
    print(f"\n  onpar api → http://{shown}:{server.server_port}", flush=True)
    print(f"  state and audit log in {server.root} · moves no traffic · ^C to stop\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  stopped\n")
    finally:
        server.server_close()
    return 0


def demo() -> None:
    import http.client
    import tempfile

    h100 = Hardware(
        kind="nvidia",
        name="H100 80GB",
        total_bytes=80 * 2**30,
        usable_bytes=76 * 2**30,
        bandwidth_gbps=3350.0,
        cores=32,
    )
    op, op_entry = new_token("acme", "operator", "ci-bot")
    view, view_entry = new_token("beta", "viewer", "dash")
    assert op not in json.dumps(op_entry), "an entry must hold only the digest"

    with tempfile.TemporaryDirectory() as tmp:
        tokens = [Token(**op_entry), Token(**view_entry)]
        srv = ApiServer(("127.0.0.1", 0), tokens=tokens, root=Path(tmp), hw=h100)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def call(method: str, path: str, token: str = "", body: Any = None) -> tuple[int, bytes]:
            conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=30)
            try:
                conn.request(
                    method,
                    path,
                    None if body is None else json.dumps(body),
                    {"Authorization": f"Bearer {token}"} if token else {},
                )
                r = conn.getresponse()
                return r.status, r.read()
            finally:
                conn.close()

        try:
            assert call("GET", "/healthz") == (200, b'{"ok": true}')
            assert call("GET", "/v1/runs")[0] == 401
            assert call("POST", "/v1/runs", view, {"goal": "chat"})[0] == 403

            status, raw = call("POST", "/v1/runs", op, {"goal": "chat for my team"})
            assert status == 202, raw
            run_id = json.loads(raw)["id"]
            assert _RUN_ID.fullmatch(run_id), "crew changed its run ids; change the pattern"
            stream = call("GET", f"/v1/runs/{run_id}/events", op)[1].decode()
            sent = [json.loads(x[6:]) for x in stream.split("\n") if x.startswith("data: ")]
            assert sent[-1]["type"] == "verdict" and all(e["run"] == run_id for e in sent)
            assert call("GET", f"/v1/runs/{run_id}", view)[0] == 404, "another tenant's run"

            # A paragraph is a goal and a page is not; a page is still a body, and
            # a hundred thousand characters is not.
            assert b"goal_too_long" in call("POST", "/v1/runs", op, {"goal": "x" * 3000})[1]
            assert call("POST", "/v1/runs", op, {"goal": "x" * 100_000})[0] == 413

            # A listing reads at most `MAX_LISTED_RUNS` logs, and says so.
            for i in range(150):
                d = Path(tmp) / "beta" / "crew" / f"20260101-000000-{i:06x}"
                d.mkdir(parents=True)
                (d / "events.jsonl").write_text(
                    crew.Event(0, "conductor", "goal", "g").to_json(), encoding="utf-8"
                )
            listed = json.loads(call("GET", "/v1/runs", view)[1])
            assert len(listed["runs"]) == MAX_LISTED_RUNS and listed["truncated"]

            # Connections: a client that opens hundreds is refused, in JSON.
            taken = 0
            # The wait is for a thread from a call above that has answered and
            # not yet given its slot back: on a slow machine that one slot let
            # the connection below in.
            while taken < 200 and srv._slots.acquire(timeout=0.5):
                taken += 1
            assert taken < 200, "no ceiling on threads"
            with socket.create_connection(srv.server_address[:2], timeout=30) as s:
                assert s.recv(65536).startswith(b"HTTP/1.1 503"), "refused without saying so"
            for _ in range(taken):
                srv._slots.release()

            log = srv.audit_path.read_text(encoding="utf-8")
            assert op not in log and view not in log and "chat for my team" not in log
        finally:
            srv.shutdown()
            srv.server_close()

    def admitted(tenants: Iterable[str]) -> int:
        runs, n = _Runs(), 0
        with contextlib.suppress(ApiError):
            for t in tenants:
                runs.reserve(t)
                n += 1
        return n

    # One tenant cannot take four slots, and ten tenants cannot take ten.
    assert 1 <= admitted(["acme"] * 4) < 4
    assert 4 <= admitted(f"t{i}" for i in range(10)) < 10

    # Fifteen seconds is too long to send a request, even with bytes waiting.
    a, b = socket.socketpair()
    now = [0.0]
    with a, b:
        b.sendall(b"GET")
        reader = _DeadlineReader(a, IO_TIMEOUT_SECONDS, clock=lambda: now[0])
        now[0] = 15.0
        try:
            reader.read(3)
        except TimeoutError:
            pass
        else:
            raise AssertionError("a slow client was allowed to keep its thread")

    # A request that will not stop sending headers reaches end of stream instead.
    a, b = socket.socketpair()
    with a, b:
        flood = b"x" * (2 * (MAX_HEADER_BYTES + 4 * MAX_BODY_BYTES))

        def send() -> None:
            with contextlib.suppress(OSError):  # the reader stops listening, which is the point
                b.sendall(flood)

        threading.Thread(target=send, daemon=True).start()
        reader = io.BufferedReader(_DeadlineReader(a, IO_TIMEOUT_SECONDS))
        assert len(reader.read()) == MAX_HEADER_BYTES + 4 * MAX_BODY_BYTES

    # Tokenless requests get five audit lines a second; the rest are counted.
    with tempfile.TemporaryDirectory() as tmp:
        srv = ApiServer(("127.0.0.1", 0), tokens=tokens, root=Path(tmp), hw=h100)
        try:
            kept = [srv.unauth_budget(100.5) for _ in range(MAX_UNAUTH_AUDIT_PER_SECOND + 3)]
            assert kept == [0] * MAX_UNAUTH_AUDIT_PER_SECOND + [None] * 3, kept
            assert srv.unauth_budget(101.0) == 3
        finally:
            srv.server_close()

    # A goal built to make a pattern backtrack is answered in well under a second.
    t0 = time.monotonic()
    intent.read("1," * 350 + " " * 1298 + "xx")
    assert time.monotonic() - t0 < 2.0, "a 2000-character goal held the interpreter"

    print("api: ok")


if __name__ == "__main__":
    demo()
