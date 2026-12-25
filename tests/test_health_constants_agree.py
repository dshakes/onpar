"""The gateway rolls back on the gate's health rule, written twice (ADR-0030).

A missing Rust constant fails rather than skips: a skip would read as agreement.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from onpar.prove import gate

GATEWAY_SRC = Path(__file__).resolve().parents[1] / "onpar-gateway" / "src"


@pytest.mark.parametrize(
    "name, kind",
    [
        ("MIN_HEALTH_SAMPLES", "u64"),
        ("ERROR_RATE_MARGIN", "f64"),
        ("LATENCY_REGRESSION_RATIO", "f64"),
    ],
)
def test_the_gateway_and_the_gate_agree(name: str, kind: str):
    src = "\n".join(p.read_text() for p in sorted(GATEWAY_SRC.glob("*.rs")))
    found = re.findall(rf"^\s*pub const {name}: {kind} = ([0-9_.]+);", src, re.M)
    assert found, f"no `pub const {name}: {kind}` in onpar-gateway/src/*.rs"
    for value in found:
        assert float(value) == getattr(gate, name), f"{name}: Rust {value}"
