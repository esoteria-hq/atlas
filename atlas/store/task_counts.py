"""How much of the profile's work is running or ready."""

import sqlite3

from atlas import host_load


def human_priority_sql(alias: str = "tasks") -> str:
    """SQL predicate for root tasks carrying direct user-wake priority: chat/compose turns,
    answered execution cards, follow-up user directions, or tasks woken by a user card decision."""
    return (
        f"({alias}.parent_id IS NULL AND ("
        f"{alias}.trigger IN ('chat','compose') "
        f"OR EXISTS (SELECT 1 FROM execution_answers ea WHERE ea.task_id={alias}.id) "
        f"OR EXISTS (SELECT 1 FROM task_authority ta "
        f"WHERE ta.task_id={alias}.id AND ta.created_at>{alias}.created_at) "
        f"OR EXISTS (SELECT 1 FROM action_reviews ar JOIN approvals a ON a.id=ar.card_id "
        f"WHERE ar.task_id={alias}.id AND a.decided_by IS NOT NULL "
        f"AND a.decided_at>={alias}.created_at)))"
    )


def is_human_priority(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether `task_id` is a root task with direct user-wake priority."""
    return (
        database.execute(
            f"SELECT 1 FROM tasks WHERE id=? AND {human_priority_sql('tasks')} LIMIT 1",
            (task_id,),
        ).fetchone()
        is not None
    )


def root_is_human_priority(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the root ancestor of `task_id` (or `task_id` itself) has user-wake priority."""
    row = database.execute(
        "WITH RECURSIVE up(id,parent_id) AS ("
        "SELECT id,parent_id FROM tasks WHERE id=? "
        "UNION ALL SELECT p.id,p.parent_id FROM up u JOIN tasks p ON p.id=u.parent_id"
        ") SELECT 1 FROM up u JOIN tasks root ON root.id=u.id "
        f"WHERE u.parent_id IS NULL AND {human_priority_sql('root')} LIMIT 1",
        (task_id,),
    ).fetchone()
    return row is not None


def ready_order_sql() -> str:
    """ORDER BY clause for `tasks.ready`: user-priority wakes first, then aged background work,
    then fresh background work."""
    if host_load.HUMAN_WAKE_PRIORITY_ENABLED:
        return (
            f"CASE WHEN {human_priority_sql('tasks')} THEN 0 "
            "WHEN created_at<? THEN 1 ELSE 2 END,queue_order,created_at,rowid"
        )
    return (
        "CASE WHEN created_at<? OR trigger IN ('chat','compose') "
        "THEN 0 ELSE 1 END,queue_order,created_at,rowid"
    )


def running_human_priority(
    database: sqlite3.Connection, *, now: float, excluding: str | None = None
) -> int:
    """Running root tasks with direct user-wake priority whose lease still holds at `now`."""
    if host_load.HUMAN_WAKE_PRIORITY_ENABLED:
        return database.execute(
            "SELECT COUNT(*) FROM tasks WHERE status='running' AND lease_until>? "
            f"AND id IS NOT ? AND {human_priority_sql('tasks')}",
            (now, excluding),
        ).fetchone()[0]
    return database.execute(
        "SELECT COUNT(*) FROM tasks WHERE status='running' AND lease_until>? "
        "AND id IS NOT ? AND parent_id IS NULL AND trigger IN ('chat','compose')",
        (now, excluding),
    ).fetchone()[0]


def running(
    database: sqlite3.Connection,
    *,
    now: float,
    excluding: str | None = None,
    subagents: bool = False,
    background: bool = False,
) -> int:
    """Running tasks whose lease still holds at `now`; with `subagents`, only delegated ones;
    with `background`, non-interactive tasks (including background subagents when user-wake
    priority is enabled)."""
    if background and host_load.HUMAN_WAKE_PRIORITY_ENABLED:
        return database.execute(
            "WITH RECURSIVE live(id,cur,parent_id) AS ("
            "SELECT id,id,parent_id FROM tasks "
            "WHERE status='running' AND lease_until>? AND id IS NOT ? "
            "AND (NOT ? OR parent_id IS NOT NULL) "
            "UNION ALL SELECT l.id,p.id,p.parent_id FROM live l JOIN tasks p ON p.id=l.parent_id"
            ") SELECT COUNT(*) FROM live l JOIN tasks root ON root.id=l.cur "
            f"WHERE l.parent_id IS NULL AND NOT {human_priority_sql('root')}",
            (now, excluding, subagents),
        ).fetchone()[0]
    return database.execute(
        "SELECT COUNT(*) FROM tasks WHERE status='running' AND lease_until>? AND id IS NOT ? "
        "AND (NOT ? OR parent_id IS NOT NULL) "
        "AND (NOT ? OR (parent_id IS NULL AND trigger NOT IN ('chat','compose')))",
        (now, excluding, subagents, background),
    ).fetchone()[0]


def ready(database: sqlite3.Connection) -> int:
    return database.execute("SELECT COUNT(*) FROM tasks WHERE status='ready'").fetchone()[0]


def release_unread(database: sqlite3.Connection, *task_ids: str) -> None:
    """Release unread joined observations for stopped or failed tasks that never began a run."""
    from atlas.store import observations

    for task_id in task_ids:
        observations.release_unread(database, task_id)
