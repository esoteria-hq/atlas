"""Fence an event-derived review when a later distinct observation changes its exact source."""

import sqlite3

from atlas.authority import AuthorityChanged
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS

_FAMILY = (
    "WITH RECURSIVE family(id) AS (SELECT ? UNION "
    "SELECT t.parent_id FROM tasks t JOIN family f ON t.id=f.id WHERE t.parent_id IS NOT NULL "
    "UNION SELECT t.id FROM tasks t JOIN family f ON t.parent_id=f.id "
    "UNION SELECT e.execution_id FROM execution_followups e JOIN family f ON e.task_id=f.id "
    "UNION SELECT e.task_id FROM execution_followups e JOIN family f ON e.execution_id=f.id) "
)


def current(database: sqlite3.Connection) -> int:
    """The committed observation sequence; distinct receipts advance it even at the same time."""
    return database.execute("SELECT sequence FROM source_observation_clock").fetchone()[0]


def snapshot(
    database: sqlite3.Connection,
    task_id: str,
    *,
    refresh: bool = False,
    before: int | None = None,
) -> None:
    """Pin before evidence preparation, never on restart alone. Helpers inherit their parent's
    snapshot. Only a new actual source read may refresh it; earlier saved cards keep their fence.
    `before` pins a new rep follow-up before its awaited retained-evidence extraction."""
    with transaction(database):
        parent = database.execute(
            "SELECT s.sequence FROM tasks t JOIN task_source_snapshots s ON s.task_id=t.parent_id "
            "WHERE t.id=?",
            (task_id,),
        ).fetchone()
        sequence = parent[0] if parent else current(database)
        if before is not None and sequence is not None:
            sequence = min(sequence, before)
        database.execute(
            "INSERT OR IGNORE INTO task_source_snapshots VALUES(?,?)", (task_id, sequence)
        )
        if refresh:
            database.execute(
                "UPDATE task_source_snapshots SET sequence=? WHERE task_id=?", (sequence, task_id)
            )
        elif before is not None:
            database.execute(
                "UPDATE task_source_snapshots SET sequence=MIN(sequence,?) WHERE task_id=?",
                (before, task_id),
            )


def bind(database: sqlite3.Connection, card_id: str, task_id: str) -> None:
    """Pin originating observations across helpers and rep follow-ups without copying contents."""
    with transaction(database):
        database.execute(
            _FAMILY + ", origins AS (SELECT source,connection_id,resource,MAX(sequence) sequence "
            "FROM task_source_origins WHERE task_id IN (SELECT id FROM family) "
            "GROUP BY source,connection_id,resource) "
            "INSERT OR IGNORE INTO review_source_guards"
            "(card_id,source,connection_id,resource,invalidated) "
            "SELECT ?,o.source,o.connection_id,o.resource,"
            "(SELECT n.sequence FROM source_observation_watermarks n WHERE n.source=o.source "
            "AND n.connection_id=o.connection_id AND n.resource=o.resource)>"
            "COALESCE((SELECT sequence FROM task_source_snapshots WHERE task_id=?),o.sequence) "
            "FROM origins o",
            (task_id, card_id, task_id),
        )


def changed(database: sqlite3.Connection, source: str, connection_id: str, resource: str) -> None:
    """A newly verified distinct observation invalidates pending and in-flight exact reviews."""
    with transaction(database):
        database.execute(
            "UPDATE review_source_guards SET invalidated=1 "
            "WHERE source=? AND connection_id=? AND resource=? "
            f"AND card_id IN (SELECT id FROM approvals WHERE status IN {APPROVALS.sql('in_play')})",
            (source, connection_id, resource),
        )


def check(database: sqlite3.Connection, card_id: str) -> None:
    """Require a fresh draft after a source change, including before dispatch and retries."""
    owner = database.execute(
        "SELECT task_id FROM action_reviews WHERE card_id=?", (card_id,)
    ).fetchone()
    if (
        owner
        and database.execute(
            _FAMILY + "SELECT 1 FROM family f LEFT JOIN execution_cards c ON c.task_id=f.id "
            "WHERE (c.origin_kind='event' OR EXISTS(SELECT 1 FROM routine_runs r "
            "WHERE r.task_id=f.id AND r.occurrence LIKE 'observation:%')) "
            "AND NOT EXISTS(SELECT 1 FROM task_source_origins "
            "WHERE task_id IN (SELECT id FROM family)) LIMIT 1",
            (owner[0],),
        ).fetchone()
    ):
        raise AuthorityChanged(
            "The originating source identity is no longer retained. Start a new request naming "
            "the current source so Atlas can recheck it and prepare a fresh action."
        )
    if database.execute(
        "SELECT 1 FROM review_source_guards WHERE card_id=? AND invalidated=1 LIMIT 1",
        (card_id,),
    ).fetchone():
        raise AuthorityChanged(
            "The source changed after this action was prepared. Dismiss this draft so Atlas "
            "can recheck the current source and prepare a fresh one."
        )


def not_an_origin(database: sqlite3.Connection, task_id: str, source: str) -> None:
    """The task's rows of `source` are a timer firing, not something its cards are prepared from:
    no card of its is fenced on them, so the same timer firing again leaves those cards
    decidable. Its other origins fence as before."""
    with transaction(database):
        database.execute(
            "DELETE FROM task_source_origins WHERE task_id=? AND source=?", (task_id, source)
        )
