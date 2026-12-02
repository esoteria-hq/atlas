"""The check routines of the release before, one per Open item, switched off since an item's Next
check started its Wake-up itself (docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md): what
a run of one still in flight reads (its item, `of_routine`, `source_context`, `allowed`), the
Resume on one (`untracked_item`), its goal kept in step with its item (`align_controls`), and
Forget everything's deletes. The table and the routines go in a later release."""

import sqlite3

from atlas.home_paths import ROUTINES
from atlas.store import next_checks, open_items
from atlas.store.db import transaction
from atlas.store.forgetting import Forgetting, Phase, Step
from atlas.store.lifecycles import ROUTINE_AUTOMATION

# What a check's deleted routine is called once Forget everything forgot its item.
_FORGOTTEN_CHECK = "A forgotten Open item's check"


def untracked_item(database: sqlite3.Connection, routine_id: str) -> str | None:
    """The open item whose check `routine_id` is, while a Pause or Stop leaves it untracked: the
    check's Resume is then the item's (`resume`). None for any other routine."""
    row = database.execute(
        "SELECT i.id FROM open_item_checks c JOIN open_items i ON i.id=c.item_id "
        "WHERE c.routine_id=? AND i.status='open' AND i.monitoring!='active'",
        (routine_id,),
    ).fetchone()
    return str(row[0]) if row else None


def of_routine(database: sqlite3.Connection, routine_id: str) -> tuple[str, str | None] | None:
    """The Open item a check routine follows and the work that last set its check going."""
    row = database.execute(
        "SELECT item_id, set_by_task FROM open_item_checks WHERE routine_id=?", (routine_id,)
    ).fetchone()
    return (str(row[0]), row[1]) if row else None


def check_routines(database: sqlite3.Connection) -> list[str]:
    """The routine of every Open item's check."""
    rows = database.execute("SELECT routine_id FROM open_item_checks ORDER BY routine_id")
    return [str(row[0]) for row in rows]


def allowed(database: sqlite3.Connection, task_id: str, tool: str) -> bool:
    from atlas.store import tasks

    task = tasks.find(database, task_id)
    if task is None:
        return False
    root = tasks.root(database, task)
    row = database.execute(
        "SELECT i.id,i.status,i.monitoring FROM open_item_checks c "
        "JOIN routine_runs r ON r.routine_id=c.routine_id JOIN open_items i ON i.id=c.item_id "
        "WHERE r.task_id=?",
        (root.id,),
    ).fetchone()
    if row is None or row[1] == "open" and row[2] == "active":
        return True
    return tool == "PublishResultCard" and open_items.changed_last_by(database, row[0], root.id)


def align_controls(database: sqlite3.Connection, now: float) -> None:
    rows = database.execute(
        "SELECT i.id,a.state FROM open_item_checks c JOIN open_items i ON i.id=c.item_id "
        "JOIN routine_automation a ON a.routine_id=c.routine_id "
        "WHERE i.status='open' AND i.monitoring='active' "
        f"AND a.state IN {ROUTINE_AUTOMATION.sql('held')}",
    ).fetchall()
    with transaction(database):
        for identifier, state in rows:
            item = open_items.get(database, identifier)
            assert item is not None
            updated = open_items.change(
                database,
                item.id,
                item.revision,
                {
                    "monitoring": "paused" if state == "expired" else state,
                    "inactive_reason": "The inherited goal horizon has ended."
                    if state == "expired"
                    else "The owning goal was " + state + ".",
                    "check_at": None,
                },
                evidence=(
                    "The goal deadline prevents further checks; the outcome remains pending."
                    if state == "expired"
                    else "An explicit control on the owning goal fenced its automatic continuation."
                ),
                task_id=item.origin_task_id or "",
                now=now,
            )
            database.execute(
                "UPDATE open_item_checks SET item_revision=? WHERE item_id=?",
                (updated.revision, item.id),
            )
            if state == "expired":
                next_checks.deadline_passed(database, item, item.origin_task_id or "", now)


def source_context(database: sqlite3.Connection, routine_id: str, *, now: float) -> str:
    """The lines a check routine's run's first message carries about the Open item it follows up
    (`next_checks.context`); "" for a routine that follows up none."""
    row = database.execute(
        "SELECT item_id FROM open_item_checks WHERE routine_id=?", (routine_id,)
    ).fetchone()
    return next_checks.context(database, row[0], now=now) if row else ""


async def _forget_open_items(forgetting: Forgetting) -> None:
    """Each check's routine deleted as `routine.delete` does, then every Open item. A deleted
    check and its runs are kept as routines and their runs are, but with none of its item's words
    (`_without_its_items_words`)."""
    database = forgetting.database
    checks = check_routines(database)
    for routine_id in checks:
        await forgetting.stopping.delete_routine(routine_id)
    with transaction(database):
        for routine_id in checks:
            _without_its_items_words(database, routine_id)
    open_items.forget_all(database)


def _without_its_items_words(database: sqlite3.Connection, routine_id: str) -> None:
    """The check's name, instruction and folder, and what it served, came from its item; so did
    each of its runs' task, card and routine block. What a run delivered stays, as a routine run's
    does (`routines.forget_finished_runs`)."""
    database.execute(
        "UPDATE routines SET name=?,instruction='',converted_instruction=NULL,"
        "description='' WHERE id=?",
        (_FORGOTTEN_CHECK, routine_id),
    )
    database.execute(
        "UPDATE routine_automation SET goal='',completion_condition='',"
        "scope_json='{}' WHERE routine_id=?",
        (routine_id,),
    )
    database.execute("UPDATE routine_origins SET request='' WHERE routine_id=?", (routine_id,))
    # The folder's row only: a folder already made on the cloud computer keeps its name.
    database.execute(
        "UPDATE routine_folders SET folder=? WHERE routine_id=?",
        (f"{ROUTINES}/forgotten-check-{routine_id}", routine_id),
    )
    runs = "SELECT task_id FROM routine_runs WHERE routine_id=?"
    database.execute(
        f"UPDATE tasks SET instruction='',description=? WHERE id IN ({runs})",
        (_FORGOTTEN_CHECK, routine_id),
    )
    # A run's routine block; its frozen prompt is built again without it after every step.
    database.execute(
        "UPDATE sessions SET instructions=NULL WHERE id IN "
        f"(SELECT session_id FROM tasks WHERE id IN ({runs}))",
        (routine_id,),
    )
    database.execute(
        "UPDATE execution_cards SET title=?,"
        "definition_json=json_set(definition_json,'$.name',?,'$.instruction','') "
        "WHERE routine_id=?",
        (_FORGOTTEN_CHECK, _FORGOTTEN_CHECK, routine_id),
    )


FORGETTING = (Step("open items", Phase.AFTER_THE_SESSIONS, _forget_open_items),)
