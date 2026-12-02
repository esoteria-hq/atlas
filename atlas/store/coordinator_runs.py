"""The Coordinator's runs as its reports and notices share them: how many of each one run claims,
and which runs are going (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md). A run
is going while ready, running or in a wait that ends by itself; one waiting on the user, who never
sees a Coordinator run, has ended."""

import sqlite3

from atlas.store import waits
from atlas.store.forgetting import Sessions
from atlas.store.lifecycles import TASKS

# The most reports one Coordinator run claims, and the most notices: the rest wait for the next.
AT_ONCE = 20
# The waits that end by themselves: Atlas's own work, and a limit that passes by itself (the
# model held for everyone until it works among them).
_GOING_WAITS = sorted(waits.ENDS_BY_ITSELF)


def sessions(database: sqlite3.Connection) -> list[str]:
    """The Coordinator's private sessions, including runs still going, for Forget everything."""
    return [
        row[0]
        for row in database.execute(
            "SELECT DISTINCT session_id FROM tasks WHERE toolset='coordinator'"
        )
    ]


def going(database: sqlite3.Connection) -> set[str]:
    """The Coordinator runs going: only these may still decide what they claimed."""
    marks = ",".join("?" * len(_GOING_WAITS))
    return {
        row[0]
        for row in database.execute(
            f"SELECT id FROM tasks WHERE toolset='coordinator' AND (status IN {TASKS.sql('going')} "
            f"OR (status='waiting' AND wait_reason IN ({marks})))",
            _GOING_WAITS,
        )
    }


FORGETTING = (Sessions("Coordinator runs", sessions),)
