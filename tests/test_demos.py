"""The published recordings and the claims ledger: whole, private-safe and in step.

A page that asks to be checked is worse than no page when its evidence is missing, so
each of these fails on the state that would make a reader's check fail.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

if sys.platform == "win32":  # tools/demos.py drives a pseudo-terminal
    pytest.skip("the recorder runs on macOS and Linux", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import demos  # noqa: E402
import trust  # noqa: E402

CLAIMS = json.loads(trust.CLAIMS.read_text())


def test_every_recording_named_is_there_and_shows_nothing_private(capsys):
    assert demos.check() == 0, capsys.readouterr().out


def test_every_claim_points_at_evidence_that_exists():
    missing = [e for c in CLAIMS["claims"] for e in c["evidence"] if not (ROOT / e).exists()]
    assert not missing, missing


def test_every_claim_states_its_status_its_evidence_and_its_limit():
    # One test for all of them: the published test count should not move with the ledger.
    for claim in CLAIMS["claims"]:
        assert claim["status"] in CLAIMS["statuses"], claim["claim"]
        assert claim["evidence"] and claim["limit"], claim["claim"]
        if claim["status"] == "measured":
            assert claim["hardware"] not in ("", "none"), f"measured on what? {claim['claim']}"


def test_the_pages_are_what_their_sources_say():
    stale = [str(p.relative_to(ROOT)) for p, text in trust.build().items() if p.read_text() != text]
    assert not stale, f"run python3 tools/trust.py: {stale}"


def test_both_folders_reach_the_published_site():
    copied = (ROOT / "site/scripts/postbuild.mjs").read_text()
    assert "'demos', 'trust'" in copied


def test_a_home_folder_or_a_key_stops_a_recording():
    for bad in ("see /Users/someone/x", "http://127.0.0.1:1/#token=abc", "sk-" + "a" * 20):
        with pytest.raises(SystemExit):
            demos.refuse_private(bad, "a test")
    demos.refuse_private("Qwen3.5 9B on MLX, ~/.onpar/captures.log", "a test")


def test_only_the_marked_stretch_is_sped_up():
    fast = [(10.0, 30.0, 4)]
    assert demos.retime(5, fast) == 5
    assert demos.retime(30, fast) == pytest.approx(15)
    assert demos.retime(40, fast) == pytest.approx(25)


def test_the_terminal_keeps_what_was_cleared_in_its_transcript():
    s = demos.Screen(cols=10, rows=4)
    s.feed("first\r\n\x1b[H\x1b[2Jsecond\r\n\x1b[38;2;0;255;0mgreen\x1b[0m")
    assert s.text().split() == ["first", "second", "green"]
