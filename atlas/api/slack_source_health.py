"""Whether Slack tells Atlas of new messages: set up when the user connected (the route broker), so
a change routine can rely on it before the first message arrives."""

import sqlite3

from atlas.api.contracts.sources import SourceState
from atlas.api.source_health import Health
from atlas.integrations.slack_events import for_connection
from atlas.store import connections, source_positions
from atlas.store.proactive_lifecycles import WAKE_UPS


def describe(
    database: sqlite3.Connection, account: connections.Connection, now: float
) -> Health | None:
    if account.provider != "slack":
        return None
    bindings = [
        (route, binding)
        for route, binding in for_connection(account.id)
        if account.workspace and binding.workspace_id == account.workspace.id
    ]
    row = database.execute(
        "SELECT MAX(received_at),"
        f"SUM(CASE WHEN stage IN {WAKE_UPS.sql('unadmitted')} THEN 1 ELSE 0 END) "
        "FROM proactive_observations WHERE source='slack.thread' AND connection_id=?",
        (account.id,),
    ).fetchone()
    position = source_positions.find(database, account.id, "slack")
    observed, pending = row[0], row[1] or 0
    state: SourceState = "monitoring" if bindings else "needs_setup"
    count = len({channel for _route, binding in bindings for channel in binding.channel_ids})
    where = (
        "the one conversation you're in"
        if count == 1
        else f"the {count} DMs and channels you're in"
    )
    reason = (
        f"Slack tells Atlas of new messages as they arrive, in {where}."
        if bindings
        else "Slack tells Atlas of new messages once it's set up on the server."
    )
    problems = [found.problem for found in [position] if found is not None and found.problem]
    problems.extend(
        row[0]
        for row in database.execute(
            "SELECT problem FROM source_positions WHERE connection_id=? AND problem IS NOT NULL "
            "AND (product LIKE 'startup:slack:%' OR product='collector:slack-startup')",
            (account.id,),
        )
    )
    if problems:
        state, reason = "interrupted", "; ".join(problems)[:1000]
    return Health(state, reason, observed, pending)
