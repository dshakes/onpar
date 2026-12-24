"""The job API over a real socket, from the position of someone attacking it.

Everything goes through HTTP on an ephemeral loopback port: the checks that
matter are about what the transport lets through, and calling a handler as a
function would skip all of them. Tokens are generated at run time.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from onpar import api, cli, crew
from onpar.hardware import Hardware

H100 = Hardware(
    kind="nvidia",
    name="H100 80GB",
    total_bytes=80 * 2**30,
    usable_bytes=76 * 2**30,
    bandwidth_gbps=3350.0,
    cores=32,
)
GOAL = "chat for the Northwind merger team"
CALLERS = {
    "op_a": ("acme", "operator", "ci-bot"),
    "view_a": ("acme", "viewer", "dashboard"),
    "op_b": ("beta", "operator", "ci-bot"),
}
posix_only = pytest.mark.skipif(os.name != "posix", reason="needs POSIX modes and symlinks")


class Api:
    """A live server and one token per caller."""

    def __init__(self, root: Path, **kw):
        made = {k: api.new_token(*v) for k, v in CALLERS.items()}
        self.tokens = {k: token for k, (token, _) in made.items()}
        self.root = root
        self.srv = api.ApiServer(
            ("127.0.0.1", 0),
            tokens=[api.Token(**entry) for _, entry in made.values()],
            root=root,
            hw=H100,
            **kw,
        )
        self.port = self.srv.server_port

    def call(self, method, path, who=None, body=None, headers=None):
        """(status, headers, bytes)."""
        send = {"Authorization": f"Bearer {self.tokens[who]}"} if who else {}
        send |= headers or {}
        raw = body if isinstance(body, bytes | None) else json.dumps(body)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, raw, send)
            r = conn.getresponse()
            return r.status, r.headers, r.read()
        finally:
            conn.close()

    def raw(self, data: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=30) as s:
            s.sendall(data)
            out = b""
            while chunk := s.recv(65536):
                out += chunk
            return out

    def code(self, *a, **kw):
        status, _, body = self.call(*a, **kw)
        return status, json.loads(body)["error"]["code"]

    def run(self, who="op_a", goal=GOAL) -> str:
        """Start a run, follow its stream to the end, return its id."""
        status, _, body = self.call("POST", "/v1/runs", who, {"goal": goal})
        assert status == 202, body
        run_id = json.loads(body)["id"]
        self.call("GET", f"/v1/runs/{run_id}/events", who)
        return run_id

    def audit(self) -> list[dict]:
        return [json.loads(line) for line in self.srv.audit_path.read_text().splitlines()]


@contextmanager
def serving(root: Path, **kw):
    a = Api(root, **kw)
    threading.Thread(target=a.srv.serve_forever, args=(0.01,), daemon=True).start()
    try:
        yield a
    finally:
        a.srv.shutdown()
        a.srv.server_close()


@pytest.fixture
def live(tmp_path):
    with serving(tmp_path / "state") as a:
        yield a


@pytest.fixture
def held(live, monkeypatch):
    """Runs on `live` write their goal and then wait to be let go."""
    gate = threading.Event()
    monkeypatch.setattr(live.srv, "hw", None)
    monkeypatch.setattr(crew.sdk, "detect_hardware", lambda: gate.wait(30) and H100)
    yield gate
    gate.set()


def _frames(body: bytes) -> list[tuple[int, dict]]:
    return [
        (int(i), json.loads(d))
        for i, d in re.findall(r"^id: (\d+)\ndata: (.*)$", body.decode(), re.M)
    ]


# --- starting -------------------------------------------------------------------


def _token_file(path: Path, entries, mode=0o600) -> Path:
    path.write_text(entries if isinstance(entries, str) else json.dumps(entries))
    path.chmod(mode)
    return path


def test_there_is_no_open_mode(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(api, "serve", lambda **kw: pytest.fail("it served"))
    assert cli.main(["api"]) == 2
    assert "no open mode" in capsys.readouterr().err
    assert cli.main(["api", "--tokens", str(tmp_path / "absent.json")]) == 2
    with pytest.raises(api.TokenFileError):
        api.ApiServer(("127.0.0.1", 0), tokens=[], root=tmp_path)


@posix_only
@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o644])
def test_a_token_file_others_can_open_refuses_to_start(tmp_path, capsys, monkeypatch, mode):
    monkeypatch.setattr(api, "serve", lambda **kw: pytest.fail("it served"))
    f = _token_file(tmp_path / "t.json", [api.new_token("acme", "viewer", "x")[1]], mode)
    assert cli.main(["api", "--tokens", str(f)]) == 2
    assert "chmod 600" in capsys.readouterr().err


def _entry(**change):
    return api.new_token("acme", "viewer", "x")[1] | change


@pytest.mark.parametrize(
    "entries",
    [
        "{not json",
        "[" * 50_000,
        {},
        [],
        ["x"],
        [_entry(role="admin")],
        [_entry(role=["viewer"])],
        [_entry(tenant="../beta")],
        [_entry(tenant="Acme")],
        [_entry(tenant="acme\n")],
        [_entry(tenant=None)],
        [_entry(name="a\nb")],
        [_entry(token_sha256="abc")],
        [_entry(token="a plaintext credential")],
        [_entry(), _entry()],
    ],
)
def test_a_malformed_token_file_is_refused_without_quoting_it(tmp_path, entries):
    f = _token_file(tmp_path / "t.json", entries)
    with pytest.raises(api.TokenFileError) as e:
        api.load_tokens(f)
    assert "plaintext" not in str(e.value) and "../beta" not in str(e.value)


def test_one_token_cannot_belong_to_two_tenants(tmp_path):
    a = api.new_token("acme", "viewer", "x")[1]
    f = _token_file(tmp_path / "t.json", [a, a | {"tenant": "beta"}])
    with pytest.raises(api.TokenFileError, match="twice"):
        api.load_tokens(f)


def test_the_token_command_prints_an_entry_the_server_accepts(tmp_path, capsys):
    argv = ["api", "token", "--tenant", "acme", "--role", "operator", "--name", "ci-bot"]
    assert cli.main(argv) == 0
    lines = [x.strip() for x in capsys.readouterr().out.splitlines() if x.startswith("  ")]
    token, entry = lines[0], json.loads(lines[1])
    assert token not in lines[1]
    (t,) = api.load_tokens(_token_file(tmp_path / "t.json", [entry]))
    with serving(tmp_path / "state") as a:
        a.srv.tokens = (t,)
        assert a.srv.authenticate([f"Bearer {token}"]) == t
    assert entry["token_sha256"] not in repr(t)
    assert cli.main(["api", "token", "--tenant", "../x", "--role", "viewer", "--name", "n"]) == 2
    assert cli.main(["api", "token"]) == 2


def test_only_a_non_loopback_bind_warns(tmp_path, capsys, monkeypatch):
    # `serve_forever` returns at once and the bind is faked: nothing here may
    # listen on another interface.
    monkeypatch.setattr(api.ApiServer, "serve_forever", lambda self: None)
    real = api.TCPServer.server_bind

    def bind(self):
        self.server_address = ("127.0.0.1", 0)
        real(self)

    monkeypatch.setattr(api.TCPServer, "server_bind", bind)
    tokens = [api.Token(**_entry())]
    api.serve(tokens=tokens, port=0, root=tmp_path)
    assert "WARNING" not in capsys.readouterr().err
    api.serve(tokens=tokens, host="0.0.0.0", port=0, root=tmp_path)
    assert "TLS" in capsys.readouterr().err


# --- who is calling -------------------------------------------------------------


def test_healthz_says_nothing_about_the_host(live):
    status, headers, body = live.call("GET", "/healthz")
    assert (status, body) == (200, b'{"ok": true}')
    assert "python" not in str(headers).lower()
    assert live.audit() == []


@pytest.mark.parametrize(
    "value",
    [None, "", "Bearer", "Bearer ", "Bearer wrong", "Basic dXNlcjpwYXNz", "Bearer \xff\xfe"],
)
def test_a_bad_credential_is_a_401_and_an_audit_line(live, value):
    headers = {} if value is None else {"Authorization": value}
    status, sent, body = live.call("GET", "/v1/runs", headers=headers)
    assert status == 401 and sent["WWW-Authenticate"] == "Bearer"
    assert json.loads(body)["error"]["code"] == "unauthorized"
    (line,) = live.audit()
    assert line["status"] == 401 and line["name"] is None and line["tenant"] is None
    assert line["remote"] == "127.0.0.1" and line["path"] == "/v1/runs"


def test_the_digest_in_the_file_is_not_a_credential(live):
    digest = live.srv.tokens[0].token_sha256
    assert live.call("GET", "/v1/runs", headers={"Authorization": f"Bearer {digest}"})[0] == 401


def test_two_authorization_headers_are_refused(live):
    good = f"Authorization: Bearer {live.tokens['op_a']}\r\n"
    host = f"Host: 127.0.0.1:{live.port}\r\n"
    out = live.raw(f"GET /v1/runs HTTP/1.1\r\n{host}{good}{good}\r\n".encode())
    assert out.startswith(b"HTTP/1.1 401")


def test_a_viewer_reads_and_cannot_start_a_run(live):
    run_id = live.run("op_a")
    assert live.call("GET", f"/v1/runs/{run_id}", "view_a")[0] == 200
    assert live.code("POST", "/v1/runs", "view_a", {"goal": GOAL}) == (403, "forbidden")
    assert len(json.loads(live.call("GET", "/v1/runs", "view_a")[2])["runs"]) == 1
    assert live.audit()[-2] | {"ts": 0} == {
        "ts": 0,
        "name": "dashboard",
        "tenant": "acme",
        "role": "viewer",
        "method": "POST",
        "path": "/v1/runs",
        "status": 403,
        "run": None,
        "remote": "127.0.0.1",
    }


@pytest.mark.parametrize(
    "host",
    ["attacker.example", "attacker.example:{port}", "127.0.0.1", "127.0.0.1:1", "0.0.0.0:{port}"],
)
def test_a_rebound_hostname_is_refused_even_with_a_token(live, host):
    headers = {"Host": host.format(port=live.port)}
    assert live.code("GET", "/v1/runs", "op_a", headers=headers) == (421, "wrong_host")
    assert live.code("GET", "/healthz", headers=headers) == (421, "wrong_host")


def test_a_missing_or_repeated_host_is_refused(live):
    good = f"Host: 127.0.0.1:{live.port}\r\n"
    for hosts in ("", good + good, good + "Host: attacker.example\r\n"):
        out = live.raw(f"GET /healthz HTTP/1.1\r\n{hosts}\r\n".encode())
        assert out.startswith(b"HTTP/1.1 421"), hosts
    # HTTP/0.9 carries no headers, so it carries no Host.
    assert live.raw(b"GET /healthz\r\n\r\n").startswith(b"HTTP/1.1 421")


def test_a_proxy_name_is_accepted_only_when_named(tmp_path):
    with serving(tmp_path, allow_hosts=["Onpar.Internal"]) as a:
        assert a.call("GET", "/healthz", headers={"Host": "onpar.internal"})[0] == 200
        assert a.call("GET", "/healthz", headers={"Host": "x.onpar.internal"})[0] == 421
        assert a.call("GET", "/healthz", headers={"Host": f"localhost:{a.port}"})[0] == 200


def test_no_answer_carries_a_cors_header(live):
    origin = {"Origin": "http://attacker.example", "Access-Control-Request-Method": "POST"}
    for method, who in (("OPTIONS", None), ("OPTIONS", "op_a"), ("GET", "op_a"), ("GET", None)):
        status, headers, _ = live.call(method, "/v1/runs", who, headers=origin)
        assert not [h for h in headers if h.lower().startswith("access-control")]
        assert method == "GET" or status in (401, 405)


# --- one tenant and another -----------------------------------------------------


def test_another_tenants_run_looks_like_one_that_does_not_exist(live):
    run_id = live.run("op_a")
    absent = "20200101-000000-abcdef"
    for suffix in ("", "/events"):
        theirs = live.call("GET", f"/v1/runs/{run_id}{suffix}", "op_b")
        nobody = live.call("GET", f"/v1/runs/{absent}{suffix}", "op_b")
        assert theirs[0] == nobody[0] == 404
        assert theirs[2] == nobody[2]
    assert json.loads(live.call("GET", "/v1/runs", "op_b")[2])["runs"] == []
    assert (live.root / "acme" / "crew" / run_id / "events.jsonl").is_file()


@pytest.mark.parametrize(
    "attempt",
    [
        "..",
        "../../acme/crew/{id}",
        "..%2f..%2facme%2fcrew%2f{id}",
        "%2e%2e/%2e%2e/acme/crew/{id}",
        "..%5c..%5cacme%5ccrew%5c{id}",
        "/etc/passwd",
        "%2fetc%2fpasswd",
        "//{id}",
        "{id}%00",
        "{id}%0a",
        "{id}/",
        "{id}/../{id}",
        "{id}/events.jsonl",
        "{ID}",
        "memory.json",
    ],
)
def test_traversal_fails_closed(live, attempt):
    run_id = live.run("op_a")
    path = "/v1/runs/" + attempt.replace("{id}", run_id).replace("{ID}", run_id.upper() + "A")
    for suffix in ("", "/events"):
        out = live.raw(
            f"GET {path}{suffix} HTTP/1.1\r\nHost: 127.0.0.1:{live.port}\r\n"
            f"Authorization: Bearer {live.tokens['op_b']}\r\n\r\n".encode()
        )
        assert out.startswith(b"HTTP/1.1 404"), out[:80]
        assert GOAL.encode() not in out


def test_ids_are_checked_before_the_filesystem_is(live, monkeypatch):
    """`\\d` would accept other scripts' digits and `$` a trailing newline."""
    monkeypatch.setattr(Path, "resolve", lambda *a, **k: pytest.fail("touched the filesystem"))
    for bad in ("", ".", "..", "/", "٢٠٢٦١٢٢٣-000000-abcdef", "20260101-000000-abcdef\n"):
        with pytest.raises(api.ApiError):
            live.srv.run_log("acme", bad)
    for bad in ("", "..", "/etc", "acme/../beta", "acme\n", "a" * 64, "audit.jsonl"):
        with pytest.raises(api.ApiError):
            live.srv.run_log(bad, "20260101-000000-abcdef")


@posix_only
def test_symlinks_do_not_cross_a_tenant_boundary(live, tmp_path):
    run_id = live.run("op_a")
    theirs = live.root / "acme" / "crew" / run_id
    mine = live.root / "beta" / "crew"
    mine.mkdir(parents=True)

    linked_dir = mine / "20260101-000000-aaaaaa"
    linked_dir.symlink_to(theirs)
    linked_file = mine / "20260101-000000-bbbbbb"
    linked_file.mkdir()
    (linked_file / "events.jsonl").symlink_to(theirs / "events.jsonl")
    for link in (linked_dir, linked_file):
        assert live.call("GET", f"/v1/runs/{link.name}", "op_b")[0] == 404
        assert live.call("GET", f"/v1/runs/{link.name}/events", "op_b")[0] == 404
    assert json.loads(live.call("GET", "/v1/runs", "op_b")[2])["runs"] == []

    # A run reads memory.json, so a link there would bring in another tenant's
    # measurements.
    (mine / "memory.json").symlink_to(live.root / "acme" / "crew" / "memory.json")
    assert live.code("POST", "/v1/runs", "op_b", {"goal": GOAL}) == (500, "state_refused")


@posix_only
def test_a_symlinked_tenant_directory_is_refused(live):
    live.run("op_a")
    (live.root / "beta").symlink_to(live.root / "acme")
    assert json.loads(live.call("GET", "/v1/runs", "op_b")[2])["runs"] == []
    assert live.code("POST", "/v1/runs", "op_b", {"goal": GOAL}) == (500, "state_refused")


# --- runs -----------------------------------------------------------------------


def test_a_run_from_start_to_listing(live):
    run_id = live.run()
    status, _, body = live.call("GET", f"/v1/runs/{run_id}", "op_a")
    run = json.loads(body)
    assert status == 200 and run["status"] == "finished" and run["goal"] == GOAL
    assert run["verdict"].startswith("READY") and run["events"][-1]["type"] == "verdict"
    assert str(live.root) not in body.decode(), "the host's paths are not the caller's business"
    (row,) = json.loads(live.call("GET", "/v1/runs", "op_a")[2])["runs"]
    assert row["id"] == run_id and row["verdict"] == run["verdict"]
    assert row["started"].endswith("+00:00")


def test_a_finished_run_replays_from_its_log(live):
    run_id = live.run()
    status, headers, body = live.call("GET", f"/v1/runs/{run_id}/events", "op_a")
    assert status == 200 and headers["Content-Type"] == "text/event-stream"
    frames = _frames(body)
    log = (live.root / "acme" / "crew" / run_id / "events.jsonl").read_text().splitlines()
    assert [e for _, e in frames] == [json.loads(line) for line in log]
    assert [i for i, _ in frames] == list(range(len(log)))
    assert all(e["schema"] == crew.SCHEMA and e["run"] == run_id for _, e in frames)


def test_last_event_id_resumes_after_that_event(live):
    url = f"/v1/runs/{live.run()}/events"
    everything = _frames(live.call("GET", url, "op_a")[2])
    rest = live.call("GET", url, "op_a", headers={"Last-Event-ID": "4"})
    assert _frames(rest[2]) == everything[5:]
    # Nothing left: 204 is what stops an EventSource from reconnecting forever.
    last = {"Last-Event-ID": str(everything[-1][0])}
    assert live.call("GET", url, "op_a", headers=last)[0] == 204
    for bad in ("-1", "x", "9" * 30):
        assert live.call("GET", url, "op_a", headers={"Last-Event-ID": bad})[0] == 400


def test_a_stream_opened_mid_run_follows_it_to_the_end(live, held):
    status, _, body = live.call("POST", "/v1/runs", "op_a", {"goal": GOAL})
    assert status == 202 and json.loads(body)["status"] == "running"
    run_id = json.loads(body)["id"]
    conn = http.client.HTTPConnection("127.0.0.1", live.port, timeout=30)
    conn.request(
        "GET",
        f"/v1/runs/{run_id}/events",
        headers={"Authorization": f"Bearer {live.tokens['op_a']}"},
    )
    r = conn.getresponse()
    assert r.readline() == b"id: 0\n", "the goal must arrive while the run is still going"
    held.set()
    assert b'"type": "verdict"' in r.read()
    conn.close()


def test_a_run_that_dies_is_incomplete_and_gives_its_slot_back(live, monkeypatch, capsys):
    def dies():
        raise RuntimeError(f"could not plan {GOAL}")

    monkeypatch.setattr(live.srv, "hw", None)
    monkeypatch.setattr(crew.sdk, "detect_hardware", dies)
    for _ in range(api.MAX_RUNS_PER_TENANT + 1):
        run_id = live.run()
    run = json.loads(live.call("GET", f"/v1/runs/{run_id}", "op_a")[2])
    assert run["status"] == "incomplete" and run["verdict"] == "INCOMPLETE"
    err = capsys.readouterr().err
    assert "RuntimeError" in err and GOAL not in err


def test_the_run_cap_is_per_tenant_and_says_when_to_retry(live, held):
    for _ in range(api.MAX_RUNS_PER_TENANT):
        assert live.call("POST", "/v1/runs", "op_a", {"goal": GOAL})[0] == 202
    status, headers, body = live.call("POST", "/v1/runs", "op_a", {"goal": GOAL})
    assert status == 429 and int(headers["Retry-After"]) >= 1
    assert json.loads(body)["error"]["code"] == "too_many_runs"
    assert live.call("POST", "/v1/runs", "op_b", {"goal": GOAL})[0] == 202, "beta has its own"


def test_the_overall_run_cap(live, held, monkeypatch):
    monkeypatch.setattr(api, "MAX_RUNS", 1)
    assert live.call("POST", "/v1/runs", "op_a", {"goal": GOAL})[0] == 202
    assert live.call("POST", "/v1/runs", "op_b", {"goal": GOAL})[0] == 429


# --- bodies and limits ----------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        (b"{", 400, "bad_json"),
        (b"\xff\xfe\xfd", 400, "bad_json"),
        (b"[" * 60_000, 400, "bad_json"),
        (b"[]", 400, "bad_request"),
        (b"{}", 400, "bad_request"),
        ({"goal": "  "}, 400, "bad_request"),
        ({"goal": 7}, 400, "bad_request"),
        ({"goal": "chat", "tenant": "beta"}, 400, "bad_request"),
        ({"goal": "x" * (api.MAX_GOAL_CHARS + 1)}, 400, "goal_too_long"),
        (b" " * (api.MAX_BODY_BYTES + 1), 413, "body_too_large"),
        (b" " * 2_000_000, 413, "body_too_large"),
    ],
)
def test_a_body_that_is_not_a_goal_is_refused(live, body, status, code):
    try:
        assert live.code("POST", "/v1/runs", "op_a", body) == (status, code)
    except (BrokenPipeError, ConnectionResetError):
        # Past the drain limit the server hangs up mid-upload. The refusal is
        # still in the log.
        assert isinstance(body, bytes) and len(body) > 4 * api.MAX_BODY_BYTES
    assert live.audit()[-1]["status"] == status
    assert not (live.root / "acme").exists()


def test_a_caller_cannot_name_a_model_endpoint(live):
    """SSRF: the server would be the one calling it."""
    for key in ("brain_endpoint", "brain-endpoint", "brain"):
        body = {"goal": "chat", key: "http://169.254.169.254/latest"}
        assert live.code("POST", "/v1/runs", "op_a", body) == (400, "bad_request")
    source = Path(api.__file__).read_text()
    assert "endpoint_brain" not in source and "urlopen" not in source


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ("", 411),
        ("Transfer-Encoding: chunked\r\nContent-Length: 2\r\n", 411),
        ("Content-Length: 2\r\nContent-Length: 3\r\n", 400),
        ("Content-Length: -1\r\n", 400),
        ("Content-Length: +2\r\n", 400),
        (f"Content-Length: {'9' * 5000}\r\n", 413),
    ],
)
def test_an_ambiguous_length_is_refused(live, headers, status):
    out = live.raw(
        f"POST /v1/runs HTTP/1.1\r\nHost: 127.0.0.1:{live.port}\r\n"
        f"Authorization: Bearer {live.tokens['op_a']}\r\n{headers}\r\n{{}}".encode()
    )
    assert out.startswith(f"HTTP/1.1 {status}".encode()), out[:80]


def test_a_second_request_on_the_connection_is_never_read(live):
    """A refused body must not be parsed as the next request."""
    one = f"GET /healthz HTTP/1.1\r\nHost: 127.0.0.1:{live.port}\r\n\r\n".encode()
    assert live.raw(one + one).count(b"HTTP/1.1 200") == 1


def test_a_slow_client_loses_its_thread(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "IO_TIMEOUT_SECONDS", 2)
    with serving(tmp_path) as a:
        head = f"POST /v1/runs HTTP/1.1\r\nHost: 127.0.0.1:{a.port}\r\n"
        auth = f"Authorization: Bearer {a.tokens['op_a']}\r\n"
        # Headers that never finish: the connection just closes.
        assert a.raw(head.encode()) == b""
        # A body that never arrives is told why.
        out = a.raw(f"{head}{auth}Content-Length: 50\r\n\r\n{{".encode())
        assert out.startswith(b"HTTP/1.1 408")
        # Trickling does not extend the deadline.
        with socket.create_connection(("127.0.0.1", a.port), timeout=30) as s:
            s.settimeout(0.2)
            for _ in range(100):
                try:
                    s.sendall(b"G")
                    if s.recv(1) == b"":
                        break
                except TimeoutError:
                    continue
                except OSError:
                    break
            else:
                pytest.fail("one byte at a time held the thread for twenty seconds")


@pytest.mark.parametrize("who", [None, "op_a"])
def test_every_error_is_json(live, who):
    host = f"Host: 127.0.0.1:{live.port}\r\n"
    for raw in (b"\x00\x01\r\n\r\n", b"GET / HTTP/9.9\r\n\r\n", b"GET /" + b"a" * 65_540):
        head, _, body = live.raw(raw).partition(b"\r\n\r\n")
        assert b"application/json" in head and json.loads(body)["error"]["message"]
    auth = f"Authorization: Bearer {live.tokens[who]}\r\n" if who else ""
    for method in ("PUT", "DELETE", "PATCH", "BREW"):
        out = live.raw(f"{method} /v1/runs HTTP/1.1\r\n{host}{auth}\r\n".encode())
        assert out.startswith(b"HTTP/1.1 405" if who else b"HTTP/1.1 401"), out[:60]
        assert json.loads(out.partition(b"\r\n\r\n")[2])["error"]["code"]


def test_unknown_routes_and_wrong_methods(live):
    assert live.code("GET", "/v2/runs", "op_a") == (404, "not_found")
    assert live.code("GET", "/", "op_a") == (404, "not_found")
    status, headers, _ = live.call("POST", "/v1/models", "op_a", {})
    assert status == 405 and headers["Allow"] == "GET"
    assert live.call("DELETE", "/v1/runs", "op_a")[1]["Allow"] == "GET, POST"


# --- the audit log --------------------------------------------------------------


def test_the_audit_log_never_holds_a_goal_or_a_credential(live):
    run_id = live.run()
    live.call("GET", f"/v1/runs?access_token={live.tokens['op_a']}&q=Northwind", "op_a")
    live.call("POST", "/v1/runs", body={"goal": GOAL})
    text = live.srv.audit_path.read_text()
    assert "Northwind" not in text
    for t, token in zip(live.srv.tokens, live.tokens.values(), strict=True):
        assert token not in text and t.token_sha256 not in text
    created = next(line for line in live.audit() if line["method"] == "POST")
    assert created["run"] == run_id and created["status"] == 202 and created["name"] == "ci-bot"
    assert created["ts"].endswith("+00:00")


@posix_only
def test_the_audit_log_is_private_to_its_owner(tmp_path):
    (tmp_path / "audit.jsonl").touch(mode=0o644)
    with serving(tmp_path) as a:
        a.call("GET", "/v1/runs")
        assert a.srv.audit_path.stat().st_mode & 0o777 == 0o600


def test_a_path_cannot_forge_an_audit_line(live):
    host = f"Host: 127.0.0.1:{live.port}\r\n"
    evil = '/v1/x"}\\n{"status":200}\x00\x1b[2J\xff' + "A" * 5000
    live.raw(f"GET {evil} HTTP/1.1\r\n{host}\r\n".encode("latin-1"))
    raw = live.srv.audit_path.read_bytes()
    assert raw.count(b"\n") == 1 and raw.isascii() and b"\x1b" not in raw
    assert len(live.audit()[0]["path"]) <= 200


def test_concurrent_requests_write_whole_lines(live):
    workers = [
        threading.Thread(target=lambda: [live.call("GET", "/nope", "op_a") for _ in range(10)])
        for _ in range(8)
    ]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert len(live.audit()) == 80


@posix_only
def test_no_audit_line_means_no_answer(live, tmp_path):
    run_id = live.run()
    live.srv.audit_path.unlink()
    live.srv.audit_path.symlink_to(tmp_path / "elsewhere")
    assert live.code("GET", f"/v1/runs/{run_id}", "op_a") == (500, "audit_unavailable")
    assert not (tmp_path / "elsewhere").exists()


# --- the read-only passthroughs, and what is not here ---------------------------


def test_the_passthroughs_answer_for_the_servers_machine(live):
    fit = json.loads(live.call("GET", "/v1/fit?context=8k&concurrency=2", "view_a")[2])
    assert fit["hardware"]["name"] == H100.name and fit["context"] == 8192 and fit["feasible"]
    assert json.loads(live.call("GET", "/v1/models", "view_a")[2])["models"]
    assert json.loads(live.call("GET", "/v1/where?model=qwen3-32b", "view_a")[2])["placements"]
    assert live.code("GET", "/v1/where?model=nope", "view_a") == (404, "unknown_model")
    for bad in ("where", "fit?context=x", "fit?concurrency=0", "fit?context=1e999k"):
        assert live.code("GET", f"/v1/{bad}", "view_a") == (400, "bad_request")


def test_a_server_fault_is_json_and_names_no_path(live, monkeypatch):
    monkeypatch.setenv("ONPAR_CATALOG", "/tmp/onpar-does-not-exist.json")
    status, _, body = live.call("GET", "/v1/models", "view_a")
    assert status == 500 and json.loads(body)["error"]["code"] == "internal"
    assert b"onpar-does-not-exist" not in body


def test_no_api_route_can_move_traffic():
    """Invariant 8. The whole table is pinned: a new route is a new decision
    about a trust boundary, and it should have to change this test."""
    assert {(method, path) for method, path, _ in api.ROUTES} == {
        ("POST", r"/v1/runs"),
        ("GET", r"/v1/runs"),
        ("GET", r"/v1/runs/([^/]+)"),
        ("GET", r"/v1/runs/([^/]+)/events"),
        ("GET", r"/v1/fit"),
        ("GET", r"/v1/models"),
        ("GET", r"/v1/where"),
    }
    source = Path(api.__file__).read_text()
    for forbidden in ("migrate", "control", "gateway", "launch", "k8s", "subprocess"):
        assert not re.search(rf"^\s*(from|import)\b.*{re.escape(forbidden)}", source, re.M), (
            forbidden
        )
    assert api.ROLES["viewer"] == {"GET"} and set(api.ROLES) == {"viewer", "operator"}


# -- found by review, 2026-12-24 ------------------------------------------- #


def test_a_goal_built_to_backtrack_does_not_hold_the_server(live):
    # Was 8 seconds inside one pattern, with every other tenant waiting on it.
    goal = "1," * 350 + " " * 1298 + "xx"
    assert len(goal) == api.MAX_GOAL_CHARS
    t0 = time.monotonic()
    status, _, _ = live.call("POST", "/v1/runs", "op_a", {"goal": goal})
    assert status == 202 and time.monotonic() - t0 < 3.0


def test_headers_are_capped_before_anyone_is_authenticated(live):
    flood = b"GET /v1/runs HTTP/1.1\r\nHost: 127.0.0.1\r\n" + b"".join(
        b"X-%d: %s\r\n" % (i, b"a" * 60_000) for i in range(40)
    )
    try:
        out = live.raw(flood + b"\r\n")
    except OSError:
        out = b""  # the server hung up with bytes unread
    assert b" 200 " not in out and b" 401 " not in out
    assert live.call("GET", "/healthz")[0] == 200


def test_a_tokenless_flood_cannot_fill_the_audit_log(live, monkeypatch):
    monkeypatch.setattr(api.time, "time", lambda: 1000.5)
    for _ in range(api.MAX_UNAUTH_AUDIT_PER_SECOND + 4):
        assert live.call("GET", "/v1/runs/" + "a" * 150)[0] in (400, 401)
    lines = live.audit()
    assert len(lines) <= api.MAX_UNAUTH_AUDIT_PER_SECOND
    assert all(len(line["path"]) <= api.UNAUTH_PATH_CHARS for line in lines)
    monkeypatch.setattr(api.time, "time", lambda: 1002.0)
    live.call("GET", "/v1/runs")
    assert live.audit()[-1]["dropped"] == 4
    # A caller with a token is always logged, flood or not.
    monkeypatch.setattr(api.time, "time", lambda: 1000.5)
    live.call("GET", "/v1/runs", "op_a")
    assert live.audit()[-1]["tenant"] is not None


def test_non_401_traffic_cannot_drain_the_unauth_audit_budget(live, monkeypatch):
    # healthz (200) and wrong-Host (421) are unauthenticated but never audited
    # themselves; they must not draw down the budget a real 401 needs.
    monkeypatch.setattr(api.time, "time", lambda: 1000.5)
    for _ in range(api.MAX_UNAUTH_AUDIT_PER_SECOND + 4):
        assert live.call("GET", "/healthz")[0] == 200
    for _ in range(api.MAX_UNAUTH_AUDIT_PER_SECOND + 4):
        assert live.call("GET", "/healthz", headers={"Host": "nope.invalid"})[0] == 421
    assert live.call("GET", "/v1/runs")[0] == 401
    assert live.audit()[-1]["status"] == 401 and live.audit()[-1].get("dropped", 0) == 0


def test_a_log_that_is_not_text_does_not_break_the_listing(live):
    run_id = live.run()
    (bad,) = live.root.rglob("events.jsonl")
    twin = bad.parent.parent / "20260101-000000-abcdef"
    twin.mkdir()
    (twin / "events.jsonl").write_bytes(b"\xff\xfe not text\n")
    status, _, body = live.call("GET", "/v1/runs", "op_a")
    assert status == 200 and [r["id"] for r in json.loads(body)["runs"]] == [run_id]


@pytest.mark.parametrize(
    "query", ["context=1e300k", "context=" + "9" * 400, "concurrency=" + "9" * 400]
)
def test_an_absurd_size_is_a_400_not_a_500(live, query):
    assert live.code("GET", f"/v1/fit?{query}", "view_a") == (400, "bad_request")
