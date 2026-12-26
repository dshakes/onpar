"""Who may talk to the app's server, and what it will never do (ADR-0032).

A loopback port is reachable by every program on the machine and, through a
browser, by every web page open on it. This server can start processes, so each
rule here is one of the ways in that a real local-model app has been broken by.
Driven over a socket: a check that a handler's helper performs and `do_POST`
forgets to call is no check.
"""

from __future__ import annotations

import http.client
import json
import re
import threading
from pathlib import Path

import pytest

from onpar import app, launch, ui
from onpar.hardware import Hardware

GB = 1024**3
M4 = Hardware("apple", "M4 Max", 128 * GB, 96 * GB, 546.0, 16)
HOSTILE = '<img src=x onerror="alert(1)">'


class Client:
    """One kept-alive connection, so the suite does not use up a machine's ports."""

    def __init__(self, server: ui.Workbench) -> None:
        self.server = server
        self.conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)

    def __call__(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        *,
        token: str | None = "",
        **headers,
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        """`token=""` sends the right one, `None` sends none. `Host=` overrides."""
        send = {k.replace("_", "-"): v for k, v in headers.items()}
        if token is not None:
            send["Authorization"] = f"Bearer {token or self.server.token}"
        try:
            self.conn.request(method, path, body, send)
            r = self.conn.getresponse()
            return r.status, r.headers, r.read()
        except (OSError, http.client.HTTPException):
            self.conn.close()  # reopened by the next request
            raise

    def post(self, path: str, doc: object, **kw):
        kw.setdefault("Content_Type", "application/json")
        return self("POST", path, json.dumps(doc).encode(), **kw)


@pytest.fixture(autouse=True)
def _as_if_it_could_start(monkeypatch):
    """These are the refusals that come before a start, which must hold on any system."""
    monkeypatch.setattr(launch, "CAN_START", True)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("ONPAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for var in app.HUB_OVERRIDES:
        monkeypatch.delenv(var, raising=False)

    def offline(*_a, **_k):
        raise AssertionError("a test in this file reached for the network")

    monkeypatch.setattr(launch, "hf_exists", offline)
    server = ui.Workbench(session=app.Session(M4))
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    c = Client(server)
    yield c
    c.conn.close()
    server.shutdown()
    server.server_close()
    server.session.close()


# --- the token --------------------------------------------------------------------


def test_every_api_path_needs_the_token(client):
    for path in (*ui.ROUTES, *ui.SESSION_ROUTES, *ui.ACTIONS, ui.CHAT, "/api/x"):
        method = "POST" if path in ui.ACTIONS or path == ui.CHAT else "GET"
        kw = {"Content_Type": "application/json"} if method == "POST" else {}
        body = b"{}" if kw else None
        assert client(method, path, body, token=None, **kw)[0] == 401, path
        assert client(method, path, body, token="wrong", **kw)[0] == 401, path


def test_an_unread_body_is_never_taken_for_the_next_request(client):
    inner = f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{client.server.port}\r\n\r\n"
    status, headers, _ = client("GET", "/api/status", inner.encode())
    assert status == 200 and headers["Connection"] == "close"


@pytest.mark.parametrize("name", ["token", "access_token", "key"])
def test_a_token_in_the_query_string_is_not_a_token(client, name):
    path = f"/api/status?{name}={client.server.token}"
    assert client("GET", path, token=None)[0] == 401


@pytest.mark.parametrize("value", ["Basic {}", "{}", "Bearer", "Bearer {} x", "Bearer \xe9"])
def test_only_one_well_formed_bearer_header_is_accepted(client, value):
    header = value.format(client.server.token)
    assert client("GET", "/api/status", token=None, Authorization=header)[0] == 401


def test_the_token_is_long_random_and_only_in_the_fragment():
    one, two = ui.Workbench(session=app.Session(M4)), ui.Workbench(session=app.Session(M4))
    try:
        assert one.token != two.token and len(one.token) >= 43
        before, fragment = one.url.split("#")
        assert one.token not in before and fragment == f"token={one.token}"
        assert one.server_address[0] == "127.0.0.1"
    finally:
        one.server_close()
        two.server_close()


def test_the_page_itself_carries_no_token(client):
    for path in ui.STATIC:
        status, _, body = client("GET", path, token=None)
        assert status == 200 and client.server.token.encode() not in body


# --- Host and Origin ---------------------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/workbench.js", "/api/status"])
@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1", "127.0.0.1:1", "[::1]:{port}", ""])
def test_a_foreign_host_is_refused_even_with_the_token(client, path, host):
    # DNS rebinding: the page's own name now resolves here, and it is still sent.
    assert client("GET", path, Host=host.format(port=client.server.port))[0] == 403


def test_both_loopback_names_are_accepted(client):
    for name in ("127.0.0.1", "localhost", "LOCALHOST"):
        assert client("GET", "/api/status", Host=f"{name}:{client.server.port}")[0] == 200


@pytest.mark.parametrize(
    "origin", ["https://evil.example", "null", "http://127.0.0.1:1", "https://127.0.0.1:{port}"]
)
def test_a_post_from_another_origin_is_refused(client, origin):
    origin = origin.format(port=client.server.port)
    assert client.post("/api/stop", {}, Origin=origin)[0] == 403


def test_a_post_from_the_page_itself_or_from_a_shell_is_accepted(client):
    assert client.post("/api/stop", {}, Origin=f"http://127.0.0.1:{client.server.port}")[0] == 200
    assert client.post("/api/stop", {})[0] == 200


# --- method and body ---------------------------------------------------------------


def test_a_get_never_reaches_an_action(client):
    for path in (*ui.ACTIONS, ui.CHAT):
        status, headers, _ = client("GET", path)
        assert status == 405 and headers["Allow"] == "POST", path


def test_other_methods_reach_nothing(client):
    for method in ("PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
        assert client(method, "/api/stop")[0] == 405
        assert client(method, "/api/status")[0] == 405
    # Not a method at all: answered by the base class, which would send HTML.
    status, headers, body = client("BREW", "/api/status")
    assert status == 501 and headers["Content-Type"] == "application/json" and b"<" not in body


@pytest.mark.parametrize(
    "ctype", [None, "text/plain", "application/x-www-form-urlencoded", "multipart/form-data"]
)
def test_a_post_that_is_not_json_is_refused(client, ctype):
    # These are the types a form on another site can send without asking first.
    kw = {"Content_Type": ctype} if ctype else {}
    assert client("POST", "/api/stop", b"{}", **kw)[0] == 415


@pytest.mark.parametrize(
    ("body", "status"),
    [(b"{", 400), (b"[]", 400), (b"[" * 100_000, 400), (b"x" * (ui.MAX_BODY_BYTES + 1), 413)],
    ids=["cut-off", "a-list", "deeply-nested", "too-big"],
)
def test_a_bad_body_is_an_answer_not_a_crash(client, body, status):
    try:
        got = client("POST", "/api/stop", body, Content_Type="application/json")[0]
    except (BrokenPipeError, ConnectionResetError):
        got = 413  # it answered and hung up before the whole oversized body was sent
    assert got == status
    assert client("GET", "/api/status")[0] == 200, "the server must survive it"


# --- headers -----------------------------------------------------------------------


def test_every_response_carries_the_policy(client):
    seen = [
        client("GET", "/"),
        client("GET", "/workbench.js"),
        client("GET", "/api/status"),
        client("GET", "/api/status", token=None),
        client("GET", "/nope"),
        client("GET", "/api/stop"),
        client("GET", "/", Host="evil.example"),
        client("POST", "/api/stop", b"{}"),
        client("BREW", "/"),
    ]
    assert {s for s, _, _ in seen} >= {200, 401, 403, 404, 405, 415, 501}
    for status, headers, _ in seen:
        policy = headers["Content-Security-Policy"]
        assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy, status
        assert "script-src 'self'" in policy and "unsafe" not in policy, status
        assert headers["X-Content-Type-Options"] == "nosniff", status
        assert headers["Access-Control-Allow-Origin"] is None, status
        assert "Python" not in headers["Server"], status


# --- nothing from outside is ever HTML ---------------------------------------------


def test_a_hostile_model_name_makes_the_round_trip_as_data(client, monkeypatch, tmp_path):
    rows = json.loads(Path(ui.__file__).with_name("models.json").read_text())
    models = rows if isinstance(rows, list) else rows["models"]
    models[0] |= {"name": HOSTILE}
    custom = tmp_path / "models.json"
    custom.write_text(json.dumps(rows))
    monkeypatch.setenv("ONPAR_CATALOG", str(custom))

    status, headers, body = client("GET", "/api/catalog")
    assert status == 200 and headers["Content-Type"] == "application/json"
    assert HOSTILE in [m["name"] for m in json.loads(body)["models"]], "changed in transit"

    status, headers, body = client.post("/api/deploy", {"model": HOSTILE})
    assert status == 400 and headers["Content-Type"] == "application/json"
    assert HOSTILE in json.loads(body)["error"]


def test_the_page_has_no_way_to_turn_text_into_html_or_code():
    page = ui.ASSET.read_text()
    script = ui.ASSET.with_suffix(".js").read_text()
    for source in (page, script):
        for sink in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "createContextualFragment",
            "DOMParser",
            "srcdoc",
            "eval(",
            "Function(",
            "javascript:",
            "setTimeout('",
        ):
            assert sink not in source, sink
    # No inline script, style or handler for the policy to have to allow.
    assert re.findall(r"<script[^>]*>", page) == ['<script src="/workbench.js" defer>']
    assert "<style" not in page and " style=" not in page
    assert not re.search(r"\son[a-z]+\s*=", page)
    # Nothing is fetched from anywhere else, and the key is kept nowhere.
    assert "://" not in page.replace('placeholder="http://127.0.0.1:8787"', "")
    for store in ("localStorage", "sessionStorage", "document.cookie", "indexedDB"):
        assert store not in script, store
    # Strings enter the document through one function, as text.
    assert script.count("document.createElement") == 1
    assert "k instanceof Node ? k : String(k)" in script and "textContent" in script


# --- downloads stay in the cache ---------------------------------------------------


@pytest.mark.parametrize(
    "repo",
    ["../../etc", "org/..", "org/../../x", "/etc/passwd", "org", "a/b/c", "a\\b/c", "org/a\n", ""],
)
def test_a_repo_name_cannot_leave_the_cache(tmp_path, repo):
    with pytest.raises(ValueError, match="not a model repo name"):
        app.repo_dir(repo, tmp_path)


def test_a_linked_cache_entry_that_leads_elsewhere_is_refused(tmp_path):
    hub, outside = tmp_path / "hub", tmp_path / "outside"
    hub.mkdir()
    outside.mkdir()
    (hub / "models--org--name").symlink_to(outside)
    with pytest.raises(ValueError, match="outside the model cache"):
        app.repo_dir("org/name", hub)


def _listing(monkeypatch, *files: tuple[str, int]) -> None:
    from onpar import catalog_update

    doc = json.dumps({"siblings": [{"rfilename": n, "size": s} for n, s in files]})
    monkeypatch.setattr(catalog_update, "http_fetch", lambda url: doc)
    monkeypatch.setattr(launch, "hf_exists", lambda repo: True)
    monkeypatch.setattr(launch, "serve", lambda *a, **k: pytest.fail("an engine was started"))


WANTS = {"model": "qwen3.5-4b", "engine": "llama.cpp", "quant": "q4"}


@pytest.mark.parametrize("name", ["../../.ssh/authorized_keys", "/etc/cron.d/x", "a\\..\\b.gguf"])
def test_a_repo_that_lists_a_file_outside_itself_is_never_started(client, monkeypatch, name):
    _listing(monkeypatch, ("ok-Q4_K_M.gguf", 10), (name, 1))
    status, _, body = client.post("/api/deploy", WANTS | {"accept_download": True})
    assert status == 409 and "outside its own folder" in json.loads(body)["error"]


def test_a_download_is_shown_before_it_can_start(client, monkeypatch):
    _listing(monkeypatch, ("m-Q4_K_M.gguf", 3 * GB), ("m-Q8_0.gguf", 5 * GB), ("README.md", 9))
    status, _, body = client.post("/api/deploy", WANTS)
    doc = json.loads(body)
    assert status == 409 and doc["confirm_download"] is True
    w = doc["preview"]["weights"]
    # The one precision that would be loaded, not everything in the repo.
    assert w["total_bytes"] == w["to_fetch_bytes"] == 3 * GB and w["free_bytes"] > 0
    assert client.server.session.state == "stopped"


def test_a_download_of_unknown_size_or_too_big_is_refused(client, monkeypatch):
    yes = WANTS | {"accept_download": True}
    _listing(monkeypatch)
    status, _, body = client.post("/api/deploy", yes)
    assert status == 409 and "did not say how big" in json.loads(body)["error"]
    _listing(monkeypatch, ("m-Q4_K_M.gguf", 10**18))
    status, _, body = client.post("/api/deploy", yes)
    assert status == 409 and "is free" in json.loads(body)["error"]


@pytest.mark.parametrize("var", app.HUB_OVERRIDES)
def test_a_redirected_hub_is_refused(client, monkeypatch, var):
    _listing(monkeypatch, ("m-Q4_K_M.gguf", 10))
    monkeypatch.setenv(var, "https://mirror.example")
    status, _, body = client.post("/api/deploy", WANTS | {"accept_download": True})
    assert status == 409 and "mirror.example" in json.loads(body)["error"]


def test_every_outbound_request_is_in_the_ledger(client, monkeypatch):
    assert json.loads(client("GET", "/api/posture")[2])["outbound"] == []
    _listing(monkeypatch, ("m-Q4_K_M.gguf", 10))
    assert client.post("/api/plan", WANTS)[0] == 200
    out = json.loads(client("GET", "/api/posture")[2])["outbound"]
    assert [o["host"] for o in out] == ["huggingface.co", "huggingface.co"]
    client.post("/api/gateway", {"url": "http://user:hunter2@127.0.0.1:1/x"})
    out = json.loads(client("GET", "/api/posture")[2])["outbound"]
    assert out[-1]["host"] == "127.0.0.1" and "hunter2" not in json.dumps(out)


# --- untrusted values --------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        {"model": 7},
        {"model": "no-such-model"},
        {"context": "lots"},
        {"context": 0},
        {"context": True},
        {"concurrency": -1},
        {"concurrency": 1e400},
        {"quant": "q4; echo hi"},
        {"engine": "/bin/sh"},
    ],
)
def test_a_bad_setting_is_a_sentence_and_starts_nothing(client, bad):
    body = json.dumps(WANTS | bad).encode()
    status, _, answer = client("POST", "/api/deploy", body, Content_Type="application/json")
    assert status == 400 and json.loads(answer)["error"]
    assert client.server.session.run is None


def test_the_cli_refuses_to_widen_the_address(capsys):
    from onpar.cli import main

    assert main(["ui", "--host", "0.0.0.0", "--no-open"]) == 2
    assert "only on this machine" in capsys.readouterr().err
