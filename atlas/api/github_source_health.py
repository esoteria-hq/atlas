"""Whether GitHub tells Atlas of its changes: set up when the user connected (the route broker
routed the GitHub App's installations their sign-in reaches), so it says so before the first
delivery arrives."""

import sqlite3

from atlas.api.contracts.sources import SourceState
from atlas.api.source_health import Health
from atlas.store import connections, github_events


def describe(
    database: sqlite3.Connection, account: connections.Connection, _now: float
) -> Health | None:
    if account.provider != "github":
        return None
    routed = github_events.route_of(database, account.id)
    state: SourceState = "monitoring" if routed and routed.installations else "needs_setup"
    reason = (
        "GitHub tells Atlas the moment CI fails, a review is left or a comment is written on the "
        "pull request of one of Atlas's coding jobs, in the Repositories you picked."
        if state == "monitoring"
        else "GitHub tells Atlas of changes once Atlas's GitHub App is installed and set up on "
        "the server."
    )
    return Health(state, reason, github_events.last_received(database, account.id), 0)
