"""The suite is often run by a coding agent, and onpar answers an agent differently.

Taken out before any test starts, so a run from inside one and a run in CI are the same.
"""

import os

from onpar import clients

for _name in ("CLAUDECODE", *(v for v, _ in clients.AGENT_VARIABLES)):
    os.environ.pop(_name, None)
