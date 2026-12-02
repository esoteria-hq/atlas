"""Work held while an account it reads needs connecting again, with no card of its own: the
connection's own stuck card tells the user once (`api.stuck_connections`). Event work fenced only
because the provider stopped accepting the sign-in waits instead of stopping (`hold`); a routine's
run that can't go on until the user reconnects an account waits for it (`wait_for`), whether it
found so before it started (its event's account) or part way (an account its tools reached). Held
work is ready again once the user connects the account (the connection keeps its id, so the work's
admission still holds), told so when it had started; it stops once the account is removed
(`resume`)."""

import json
import sqlite3
from collections import defaultdict
from typing import Final

from atlas.store import connect_cards, connections, execution_cards, sessions, task_states, waits
from atlas.store.db import transaction

HELD: Final = waits.LOST_ACCESS


def hold(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """Hold unfinished event work, with no helpers still going, whose observed connection needs
    reconnecting; False when that isn't why it can't go on, so the caller stops it."""

    with transaction(database):
        return task_states.hold_for_access(database, task_id, HELD, now=now)


def wait_for(database: sqlite3.Connection, task_id: str, connector: str) -> bool:
    """Make the routine's run doing `task_id` wait for the user to reconnect `connector`: the
    accounts of it needing reconnecting that the run reads (its event's account, its
    observation's, those its tools reached), or every such account when it read none of them.
    The run's own end then waits (`waiting`). False, recording nothing, when the work isn't a
    routine's run (a brief's is not) or no account of `connector` needs reconnecting: the caller
    makes its card stuck as before."""
    root = _root(database, task_id)
    card_id = execution_cards.owning_card(database, task_id, discussions=False)
    card = execution_cards.find(database, card_id) if card_id else None
    if card is None or card.routine_id is None or card.routine_id.startswith("brief:"):
        return False
    lost = {
        account.id
        for account in connections.list_connections(database)
        if account.provider == connector and account.state == "needs_reconnect"
    }
    read = lost & _read(database, root, card)
    with transaction(database):
        database.executemany(
            "INSERT OR IGNORE INTO reconnect_waits(task_id,connection_id) VALUES(?,?)",
            [(root, account) for account in read or lost],
        )
    return bool(lost)


def waiting(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the run doing `task_id` waits for the user to reconnect an account."""
    return (
        database.execute("SELECT 1 FROM reconnect_waits WHERE task_id=?", (task_id,)).fetchone()
        is not None
    )


def forget(database: sqlite3.Connection, task_id: str) -> None:
    """The work goes on again some other way (the user's Continue): it waits for no account."""
    database.execute("DELETE FROM reconnect_waits WHERE task_id=?", (task_id,))


def resume(database: sqlite3.Connection, now: float) -> None:
    """Held work whose accounts are all connected again is ready to go on, a run that had started
    told so in the user's words; held work one of whose accounts was removed stops."""
    from atlas.store import tasks

    observed = database.execute(
        "SELECT t.id,c.state FROM tasks t JOIN proactive_observations o ON o.task_id=t.id "
        "LEFT JOIN connections c ON c.id=o.connection_id "
        "WHERE t.status='waiting' AND t.wait_reason=? "
        "AND t.id NOT IN (SELECT task_id FROM reconnect_waits)",
        (HELD,),
    ).fetchall()
    awaited: dict[str, list[tuple[str | None, connections.Connection | None]]] = defaultdict(list)
    for task_id, state, connection_id in database.execute(
        "SELECT w.task_id,c.state,c.id FROM reconnect_waits w JOIN tasks t ON t.id=w.task_id "
        "LEFT JOIN connections c ON c.id=w.connection_id "
        "WHERE t.status='waiting' AND t.wait_reason=?",
        (HELD,),
    ).fetchall():
        account = connections.find_connection(database, connection_id) if connection_id else None
        awaited[task_id].append((state, account))
    with transaction(database):
        for task_id, state in observed:
            if state is None:
                tasks.stop(database, task_id, now=now, cancel_routines=False)
            elif state == "connected":
                task_states.ready_again(database, task_id, HELD, now=now)
        for task_id, accounts in awaited.items():
            if any(state is None for state, _ in accounts):
                tasks.stop(database, task_id, now=now, cancel_routines=False)
            elif all(state == "connected" for state, _ in accounts):
                _carry_on(database, task_id, {a.app_name for _, a in accounts if a}, now)


def _carry_on(database: sqlite3.Connection, task_id: str, apps: set[str], now: float) -> None:
    forget(database, task_id)
    task_states.ready_again(database, task_id, HELD, now=now)
    started = database.execute(
        "SELECT t.session_id FROM tasks t JOIN routine_run_starts s ON s.task_id=t.id "
        "WHERE t.id=? AND s.built_at IS NOT NULL",
        (task_id,),
    ).fetchone()
    if started:
        words = " ".join(connect_cards.carry_on_words(each) for each in sorted(apps))
        sessions.add_message(
            database, started[0], sessions.Message("user", words), now=now, task_id=task_id
        )


def _root(database: sqlite3.Connection, task_id: str) -> str:
    row = database.execute(
        "WITH RECURSIVE up(id,parent_id) AS (SELECT id,parent_id FROM tasks WHERE id=? "
        "UNION ALL SELECT t.id,t.parent_id FROM tasks t JOIN up ON t.id=up.parent_id) "
        "SELECT id FROM up WHERE parent_id IS NULL",
        (task_id,),
    ).fetchone()
    return str(row[0]) if row else task_id


def _read(database: sqlite3.Connection, root: str, card: execution_cards.Card) -> set[str]:
    """The accounts the run reads: its routine's event account, the observation that started it
    and those its tool calls, its helpers' included, reached."""
    trigger: dict[str, object] = json.loads(card.definition_json or "{}").get("trigger") or {}
    watched = trigger.get("connection_id")
    reached = database.execute(
        "WITH RECURSIVE family(id) AS (SELECT ? UNION SELECT t.id FROM tasks t "
        "JOIN family f ON t.parent_id=f.id) "
        "SELECT o.connection_id FROM proactive_observations o WHERE o.task_id IN (?,?) "
        "UNION SELECT json_extract(r.value,'$.connection_id') FROM messages m "
        "JOIN tasks t ON t.session_id=m.session_id, "
        "json_each(CASE WHEN json_valid(m.source_refs) THEN m.source_refs ELSE '[]' END) r "
        "WHERE t.id IN family",
        (root, root, card.task_id),
    ).fetchall()
    accounts = {str(row[0]) for row in reached if row[0]}
    return accounts | {str(watched)} if watched else accounts


def held_by_connection(database: sqlite3.Connection) -> dict[str, frozenset[str]]:
    """Unique still-held runs, using the same explicit-wait precedence as resume."""
    held: dict[str, set[str]] = defaultdict(set)
    for connection_id, task_id in database.execute(
        "SELECT w.connection_id,t.id FROM reconnect_waits w JOIN tasks t ON t.id=w.task_id "
        "JOIN connections c ON c.id=w.connection_id "
        "WHERE t.status='waiting' AND t.wait_reason=? "
        "UNION SELECT o.connection_id,t.id FROM proactive_observations o "
        "JOIN tasks t ON t.id=o.task_id JOIN connections c ON c.id=o.connection_id "
        "WHERE t.status='waiting' AND t.wait_reason=? "
        "AND NOT EXISTS (SELECT 1 FROM reconnect_waits w WHERE w.task_id=t.id)",
        (HELD, HELD),
    ):
        held[connection_id].add(task_id)
    return {connection_id: frozenset(tasks) for connection_id, tasks in held.items()}
