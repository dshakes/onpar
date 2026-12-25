"""Read the gateway's stage and health for `onpar migrate` (ADR-0030).

Two GETs and nothing else: this can read what production is doing and cannot
change it. It lives outside `migrate` so that module stays free of any network
client (invariant 8).

The bodies come from a network peer, so every field used is type-checked and a
bad one is refused by name. A missing count read as zero would be a healthy
candidate nobody measured.
"""

from __future__ import annotations

import http.client
import json
import urllib.request
from dataclasses import dataclass
from typing import Any

from .prove.collect import OPENER
from .prove.gate import Health, Stage

__all__ = ["Reading", "parse", "read_gateway"]


@dataclass(frozen=True, slots=True)
class Reading:
    """What the gateway said: its default route's stage, and the health window."""

    stage: Stage
    health: Health
    auto_rollback: bool


def _object(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"gateway field {name} must be an object, got {value!r:.80}")
    return value


def _count(obj: dict[str, Any], key: str, name: str) -> int:
    value = obj.get(key)
    # `bool` is an `int` to Python, and `true` is not a request count.
    if type(value) is not int or value < 0:
        raise ValueError(
            f"gateway field {name}.{key} must be a non-negative integer, got {value!r:.80}"
        )
    return value


def _side(body: dict[str, Any], key: str) -> tuple[int, int, int | None]:
    """One backend's `(requests, errors, p95_ms)`."""
    name = f"health.{key}"
    side = _object(body.get(key), name)
    requests, errors = _count(side, "requests", name), _count(side, "errors", name)
    if errors > requests:
        raise ValueError(f"gateway field {name}.errors is {errors}, over {requests} requests")
    # Present and null is "not measured". Absent is a different protocol.
    if "p95_ms" in side and side["p95_ms"] is None:
        return requests, errors, None
    return requests, errors, _count(side, "p95_ms", name)


def _stage(body: Any) -> Stage:
    routes = _object(body, "phase").get("routes")
    if not isinstance(routes, list):
        raise ValueError(f"gateway field phase.routes must be a list, got {routes!r:.80}")
    default = [
        r for i, r in enumerate(routes) if _object(r, f"phase.routes[{i}]").get("cluster") is None
    ]
    if len(default) != 1:
        raise ValueError(
            f"gateway field phase.routes must hold one default route (cluster null), "
            f"got {len(default)}"
        )
    route = default[0]
    name = _object(route.get("phase"), "phase.routes[].phase").get("phase")
    if name in ("off", "split"):
        raise ValueError(
            f"the gateway's default route is in the {name!r} phase; "
            "migrate has nothing to decide there"
        )
    if name not in ("shadow", "canary", "cut"):
        raise ValueError(f"gateway field phase.routes[].phase.phase is unknown: {name!r:.80}")
    percent = _count(route, "candidate_percent", "phase.routes[]")
    low, high = {"shadow": (0, 0), "canary": (0, 100), "cut": (100, 100)}[name]
    if not low <= percent <= high:
        raise ValueError(
            f"gateway field phase.routes[].candidate_percent is {percent} in the {name!r} phase"
        )
    return Stage(name, percent)


def parse(phase: Any, health: Any) -> Reading:
    """Validate the two decoded bodies. Raises `ValueError` naming the bad field."""
    stage = _stage(phase)
    body = _object(health, "health")
    _count(body, "since", "health")
    if body.get("source") not in ("served", "mirrored"):
        raise ValueError(
            f"gateway field health.source must be 'served' or 'mirrored', "
            f"got {body.get('source')!r:.80}"
        )
    auto = body.get("auto_rollback")
    if not isinstance(auto, bool):
        raise ValueError(f"gateway field health.auto_rollback must be a boolean, got {auto!r:.80}")
    requests, errors, p95 = _side(body, "candidate")
    _count(body["candidate"], "shed", "health.candidate")
    base_requests, base_errors, base_p95 = _side(body, "incumbent")
    return Reading(
        stage=stage,
        health=Health(
            requests=requests,
            errors=errors,
            baseline_p95_ms=base_p95,
            candidate_p95_ms=p95,
            baseline_requests=base_requests,
            baseline_errors=base_errors,
        ),
        auto_rollback=auto,
    )


def _get(url: str, timeout: float) -> Any:
    try:
        # The shared opener follows no redirect: the answer is from the host named.
        with OPENER.open(urllib.request.Request(url), timeout=timeout) as resp:  # noqa: S310
            return json.loads(resp.read(1 << 20))
    except (OSError, http.client.HTTPException) as e:
        raise ValueError(f"could not read the gateway at {url}: {e}") from e
    except (ValueError, RecursionError) as e:
        raise ValueError(f"the gateway at {url} did not answer with JSON: {e}") from e


def read_gateway(url: str, *, timeout: float = 10.0) -> Reading:
    """GET `/control/phase` and `/control/health` under `url`."""
    if not url.startswith(("http://", "https://")):
        raise ValueError(f"the gateway URL must be http:// or https://, got {url!r}")
    base = url.rstrip("/")
    return parse(
        _get(f"{base}/control/phase", timeout),
        _get(f"{base}/control/health", timeout),
    )


def demo() -> None:
    """Self-check: a good pair parses, and a bad field is named."""
    phase = {
        "routes": [{"cluster": None, "phase": {"phase": "canary"}, "candidate_percent": 25}],
    }
    health: dict[str, Any] = {
        "since": 0,
        "source": "served",
        "candidate": {"requests": 40, "errors": 2, "p95_ms": 300, "shed": 0},
        "incumbent": {"requests": 120, "errors": 1, "p95_ms": None},
        "auto_rollback": True,
    }
    got = parse(phase, health)
    assert got.stage == Stage("canary", 25), got
    assert got.health == Health(40, 2, None, 300, 120, 1), got

    health["candidate"]["errors"] = "2"
    try:
        parse(phase, health)
    except ValueError as e:
        assert "health.candidate.errors" in str(e), e
    else:  # pragma: no cover
        raise AssertionError("a string count must be refused")
    print("gateway_read: ok")


if __name__ == "__main__":  # pragma: no cover
    demo()
