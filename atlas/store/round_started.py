"""Whether work is the hourly Round's, kept as a fact on the work itself as it is admitted and
carried forward from the work that started it, so it never depends on that work still being kept
(the Round's session goes 30 days after it ends, its observations after 90;
docs/adr/2026-11-18-the-round-never-reads-money-apps.md).

Work with the Round's trigger (the Round, the hourly tidy-up, the settle and the one-time items
cleanup) and its Subagents are the Round's by their root. Any other root task takes its fact from
what started it as it is admitted (`admitted`): a Wake-up the Round or the tidy-up started for an
Open item is the Round's unless the item is the user's; a Next check's Wake-up is as its item is; a
routine's run as its routine is, but a Run now; work carrying on a card (`item_cards.join`), and the
research on what a card is worth (`research_admitted`, from `api.financial`), as the card's work is.
An item takes the fact from its first writer (`next_check_authority.keep`) and a routine from the
work that set it up (`routine_automation`). The user makes it theirs: their direction on a task (an
answer, a correction, a Continue: `task_directions.add_authority`) and their Try again on its stuck
card (`task_methods._try_again`) make that work, and the item its card belongs to, theirs; Try
again, Resume or Bring back on an item's check makes the item theirs (`next_checks`); their edit of
a routine makes the routine theirs (`routine_edits`), changing nothing else about it. An item is the
user's, too, when their own work first wrote it (`next_check_authority`, origin
`task_continuation`)."""

import sqlite3

from atlas.store import execution_cards, round_wake_ups, tasks


def by_the_round(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """Whether `task`'s work is the Round's: its root has the Round's trigger, or was admitted as
    work the Round started that the user hasn't made theirs."""
    root = tasks.root(database, task)
    if root.trigger == "round":
        return True
    row = database.execute("SELECT round_work FROM tasks WHERE id=?", (root.id,)).fetchone()
    return bool(row and row[0])


def admitted(database: sqlite3.Connection, root_id: str) -> None:
    """In the caller's transaction, once the root task `root_id` and what started it are written
    (its Atlas card, its routine's run, the card it carries on): keep whether its work is the
    Round's."""
    if _started_by_the_round(database, root_id):
        database.execute("UPDATE tasks SET round_work=1 WHERE id=?", (root_id,))


def research_admitted(database: sqlite3.Connection, root_id: str, card: tasks.Task | None) -> None:
    """In the caller's transaction, once the root task `root_id` researching what a card is worth
    is written: its work is the Round's when the work behind the card (`card`) is."""
    if card is not None and by_the_round(database, card):
        database.execute("UPDATE tasks SET round_work=1 WHERE id=?", (root_id,))


def _started_by_the_round(database: sqlite3.Connection, root_id: str) -> bool:
    if card_id := execution_cards.carries_on_card(database, root_id):
        card = tasks.find(database, card_id)
        return card is not None and by_the_round(database, card)
    row = database.execute(
        "SELECT c.origin_kind,c.routine_id,c.open_item_id,o.source,m.round_work,r.occurrence "
        "FROM execution_cards c "
        "LEFT JOIN proactive_observations o ON o.id=c.origin_id AND c.routine_id IS NULL "
        "LEFT JOIN routines m ON m.id=c.routine_id "
        "LEFT JOIN routine_runs r ON r.task_id=c.task_id WHERE c.task_id=?",
        (root_id,),
    ).fetchone()
    if row is None:
        return False
    kind, routine_id, item_id, source, routine_round_work, occurrence = row
    if routine_id is not None:
        return bool(routine_round_work) and not str(occurrence or "").startswith("manual:")
    if item_id is None:
        return False
    if kind == "check":
        return _the_rounds_item(database, item_id)
    return source == round_wake_ups.SOURCE and not _the_users_item(database, item_id)


def _the_rounds_item(database: sqlite3.Connection, item_id: str) -> bool:
    """Whether the Round's work first wrote the item and the user hasn't made it theirs."""
    row = database.execute("SELECT round_work FROM open_items WHERE id=?", (item_id,)).fetchone()
    return bool(row and row[0]) and not _the_users_item(database, item_id)


def _the_users_item(database: sqlite3.Connection, item_id: str) -> bool:
    """Whether the user's own work first wrote the item, or they made it theirs since."""
    row = database.execute(
        "SELECT check_origin,taken_by_the_user FROM open_items WHERE id=?", (item_id,)
    ).fetchone()
    return row is not None and (row[0] == "task_continuation" or bool(row[1]))


def item_written(database: sqlite3.Connection, item_id: str, root: tasks.Task) -> None:
    """In the caller's transaction: `root`'s work is the first to write the item, so the item's
    checks are the Round's when that work is."""
    if by_the_round(database, root):
        database.execute("UPDATE open_items SET round_work=1 WHERE id=?", (item_id,))


def routine_set_up(database: sqlite3.Connection, routine_id: str, root_id: str) -> None:
    """In the caller's transaction: the work of the root task `root_id` set the routine up, so its
    runs are the Round's when that work is."""
    root = tasks.find(database, root_id)
    if root is not None and by_the_round(database, root):
        database.execute("UPDATE routines SET round_work=1 WHERE id=?", (routine_id,))


def directed_by_the_user(database: sqlite3.Connection, task_id: str) -> None:
    """In the caller's transaction: the user gave the task a direction of theirs, so its work is
    theirs, and so is the Open item its card belongs to."""
    task = tasks.find(database, task_id)
    if task is None:
        return
    root = tasks.root(database, task)
    database.execute("UPDATE tasks SET round_work=0 WHERE id=? AND round_work=1", (root.id,))
    database.execute(
        "UPDATE open_items SET taken_by_the_user=1 WHERE taken_by_the_user=0 AND id="
        "(SELECT open_item_id FROM execution_cards WHERE task_id=?)",
        (root.id,),
    )


def item_taken(database: sqlite3.Connection, item_id: str) -> None:
    """In the caller's transaction: the user pressed Try again, Resume or Bring back on the item's
    check, so its checks are theirs from now on."""
    database.execute("UPDATE open_items SET taken_by_the_user=1 WHERE id=?", (item_id,))


def routine_adopted(database: sqlite3.Connection, routine_id: str) -> None:
    """In the caller's transaction: the user saved their own edit of the routine, so its runs are
    no longer the Round's. Nothing else about it changes: its origin, the task it continues and
    its Open item stay as Atlas made them."""
    database.execute("UPDATE routines SET round_work=0 WHERE id=?", (routine_id,))
