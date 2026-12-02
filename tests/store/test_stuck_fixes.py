"""Reconnecting a lost custom connection carries its stuck work on in the user's words, naming the
connection as the user named it on Connectors, never as "Custom MCP"."""

import sqlite3
from contextlib import closing

from atlas.store import connections, custom_mcp, stuck_cards, stuck_fixes, tasks
from atlas.store.db import connect
from tests.store.test_notifications import card_work


def _lost_then_reconnected(database: sqlite3.Connection) -> None:
    saved = custom_mcp.save(
        database, name="Company CRM", url="https://crm.example/mcp", auth="oauth", tools=[], now=1
    )
    crm = connections.find_connection(database, saved.id)
    assert crm is not None
    connections.mark_needs_reconnect(database, crm, "Sign in again.")
    custom_mcp.save(
        database,
        name="Company CRM",
        url=saved.url,
        auth="oauth",
        tools=[],
        now=5,
        connection_id=saved.id,
        expected_generation=saved.generation,
    )


def _stuck_on_custom(database: sqlite3.Connection) -> tasks.Task:
    work = card_work(database)
    tasks.finish(database, work, "waiting", now=2, wait_reason="blocked")
    stuck_cards.stuck(
        database,
        work.id,
        "Reconnect Company CRM so Atlas can read the accounts.",
        fix="connect",
        connector="custom_mcp",
        now=2,
    )
    return work


def test_reconnecting_a_custom_connection_carries_its_work_on_naming_it() -> None:
    with closing(connect()) as database:
        work = _stuck_on_custom(database)
        _lost_then_reconnected(database)

        assert stuck_fixes.connected(database, now=6) == [work.id]
        said = database.execute(
            "SELECT content FROM messages WHERE session_id=? ORDER BY rowid DESC LIMIT 1",
            (work.session_id,),
        ).fetchone()[0]
        assert said == "I connected Company CRM: carry on."


def test_work_that_cant_carry_on_after_a_reconnect_names_the_custom_connection() -> None:
    with closing(connect()) as database:
        work = _stuck_on_custom(database)
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (work.id,))
        _lost_then_reconnected(database)

        assert stuck_fixes.connected(database, now=6) == []
        stuck = stuck_cards.find(database, work.id)
        assert stuck is not None
        assert stuck.reason.startswith("Company CRM is connected now,")
