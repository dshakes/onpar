"""The suite is often run by a coding agent, and onpar answers an agent differently.

Taken out before any test starts, so a run from inside one and a run in CI are the same.
"""

import os
import sys

import pytest

from onpar import clients

for _name in ("CLAUDECODE", *(v for v, _ in clients.AGENT_VARIABLES)):
    os.environ.pop(_name, None)

#: For tests that start a real process as the engine.
needs_engine_start = pytest.mark.skipif(
    sys.platform == "win32",
    reason="onpar cannot start a model on Windows; stopping one needs POSIX process groups",
)


def bare_env(**extra: str) -> dict[str, str]:
    """An environment holding only what a child Python needs, plus `extra`."""
    keep = ("SYSTEMROOT", "USERPROFILE")  # Windows cannot start or find home without them
    env = {"PATH": "/usr/bin:/bin"} | {k: os.environ[k] for k in keep if k in os.environ}
    return env | extra
