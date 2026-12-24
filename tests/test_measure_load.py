"""`onpar measure --load`, against a fake streaming server on a free port.

The fake is the whole point: the timings it serves are known, so what the
report says about them can be checked without a GPU.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from onpar import measure as M
from onpar.cli import main

#: Far enough apart that a loaded CI runner cannot move a request across.
SLOW_TTFT = 1.0
SLO_MS = "700"
#: For tests that are not about the objective: no runner is slow enough to miss it.
LAX = ("--slo-ttft-ms", "60000", "--slo-itl-ms", "60000")


@contextmanager
def _server(
    *,
    status: int = 200,
    slow_every: int = 0,
    truncate: bool = False,
    error_frame: bool = False,
) -> Iterator[tuple[str, list[str]]]:
    """An OpenAI-compatible streaming endpoint. Yields its URL and the prompts seen."""
    prompts: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def do_POST(self) -> None:  # noqa: N802 - http.server's name
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            text = body["messages"][0]["content"]
            prompts.append(text)
            self.send_response(status)
            self.end_headers()
            if status != 200:
                return
            if slow_every and int(text[1 : text.index("]")]) % slow_every == 0:
                time.sleep(SLOW_TTFT)
            for i in range(4):
                self._frame({"choices": [{"delta": {"content": f"{i} "}}]})
                if error_frame:
                    self._frame({"error": {"message": "out of KV blocks"}})
                    break
                time.sleep(0.005)
            if truncate:
                return
            self._frame({"choices": [], "usage": {"completion_tokens": 4, "prompt_tokens": 9}})
            self.wfile.write(b"data: [DONE]\n\n")

        def _frame(self, event: dict) -> None:
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", prompts
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def _run(url: str, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, dict]:
    code = main(["measure", "--endpoint", url, "--served-model", "fake", "--json", *extra])
    return code, json.loads(capsys.readouterr().out)


@pytest.mark.parametrize(
    ("n", "q", "expected"),
    [(10, 50, 5), (9, 50, None), (100, 95, 95), (99, 95, None), (500, 99, 495), (20, 99, None)],
)
def test_nearest_rank_percentiles_and_their_minimum(n: int, q: int, expected: int | None) -> None:
    p = M.percentile(list(range(n, 0, -1)), q)
    assert (p.value, p.n) == (expected, n)


def test_gaps_are_not_independent_samples() -> None:
    assert M.percentile([1.0] * 5000, 95, requests=20).value is None


def test_a_run_against_a_live_fake(capsys: pytest.CaptureFixture[str]) -> None:
    with _server() as (url, prompts):
        # The fake's 5 ms pacing is at the mercy of the scheduler, so this
        # asserts counts and plumbing, not the steadiness verdict.
        _, out = _run(url, capsys, "--load", "1,4", "--requests", "20", "--warmup", "1", *LAX)
    assert [lv["concurrency"] for lv in out["levels"]] == [1, 4]
    for level in out["levels"]:
        assert (level["completed"], level["failed"], level["goodput"]) == (20, 0, 1.0)
        assert level["ttft_ms_p50"]["value"] > 0 and level["ttft_ms_p50"]["n"] == 20
        assert level["ttft_ms_p99"] == {
            "value": None,
            "n": 20,
            "requests": 20,
            "min_requests": 500,
        }
        assert level["itl_ms_p50"]["n"] == 60, "three gaps in each of 20 streams"
        assert level["output_tokens_per_sec"] > 0
    assert len(set(prompts)) == len(prompts) == 41, "no two requests may share a prompt"
    assert len({p.split("]")[0] for p in prompts}) == 41, "and they differ from the start"


def test_goodput_when_some_requests_miss_the_objective(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with _server(slow_every=5) as (url, _):
        _, out = _run(
            url, capsys, "--load", "4", "--requests", "20", *LAX[2:], "--slo-ttft-ms", SLO_MS
        )
    level = out["levels"][0]
    assert (level["met_slo"], level["goodput"]) == (16, 0.8)
    assert 0 < level["goodput_tokens_per_sec"] < level["output_tokens_per_sec"]


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"status": 500}, "HTTP Error 500"),
        ({"truncate": True}, "without [DONE]"),
        ({"error_frame": True}, "out of KV blocks"),
    ],
)
def test_a_failing_endpoint_is_not_a_measurement(
    kwargs: dict, reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with _server(**kwargs) as (url, prompts):
        code, out = _run(url, capsys, "--load", "2,4", "--requests", "16")
    assert code == 1 and out["measured"] is False
    assert len(out["levels"]) == 1 and len(prompts) == 16, "higher levels are not attempted"
    level = out["levels"][0]
    assert level["failed"] == 16 and reason in level["errors"][0]
    assert level["ttft_ms_p50"]["value"] is None


def test_an_unreachable_endpoint_exits_one(capsys: pytest.CaptureFixture[str]) -> None:
    with _server() as (url, _):
        pass  # closed again: nothing listens there
    assert main(["measure", "--endpoint", url, "--load", "1", "--requests", "10"]) == 1
    out = capsys.readouterr().out
    assert "NOT A MEASUREMENT" in out and "needs 10" in out


def test_too_few_samples_refuses_the_level(capsys: pytest.CaptureFixture[str]) -> None:
    with _server() as (url, _):
        code, out = _run(url, capsys, "--load", "1", "--requests", "8")
    assert code == 1
    assert "only 8 requests completed" in out["levels"][0]["refused"][0]


def test_out_writes_the_same_json(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "load.json"
    with _server() as (url, _):
        _, out = _run(url, capsys, "--load", "1", "--requests", "10", "--out", str(target))
    assert json.loads(target.read_text()) == out


@pytest.mark.parametrize(
    "extra",
    [
        ["--load", "0"],
        ["--load", "1,x"],
        ["--load", "4,4"],
        ["--load", "64"],  # 100 default requests is under 4 x 64
        ["--load", "1", "--max-tokens", "1"],
        ["--load", "1", "--slo-ttft-ms", "nan"],
        ["--load", "1", "--slo-itl-ms", "0"],
        ["--load", "1", "--quant", "q4"],
        ["--load", "1", "--concurrency", "4"],
        ["--load", "1", "--samples", "9"],
        ["--requests", "50"],
        ["--slo-ttft-ms", "100"],
    ],
)
def test_bad_invocations_exit_two(extra: list[str]) -> None:
    argv = ["measure", "--endpoint", "http://127.0.0.1:1/v1", *extra]
    try:
        code = main(argv)
    except SystemExit as e:  # argparse's own refusals
        code = e.code
    assert code == 2


def test_a_non_http_endpoint_is_a_bad_invocation() -> None:
    assert main(["measure", "--endpoint", "localhost", "--load", "1"]) == 2


def test_the_help_states_the_module_defaults(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["measure", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    for default in (M.DEFAULT_REQUESTS, M.DEFAULT_SLO_TTFT_MS, M.DEFAULT_SLO_ITL_MS):
        assert f"(default {default:g}" in text
