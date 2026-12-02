"""The end date an Open item's Next check keeps from the work writing it: that of the goal the work
serves, as a goal's routine inherits it (`routine_scheduling.inherit`), which no Next check may
pass (docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

import sqlite3

from atlas.api.contracts.routines import OnceTrigger, RoutineScheduleParams
from atlas.api.routine_scheduling import inherit
from atlas.proactive.event_messages import check_name, check_steps
from atlas.store import execution_cards, open_items, tasks


def ends_at(
    item: open_items.Item,
    database: sqlite3.Connection,
    task: tasks.Task,
    now: float,
    kept: float | None,
) -> float | None:
    """The end date of the goal `task`'s work serves, or the one the item `kept`, whichever is
    nearer; None for neither. ValueError when that goal changed, was switched off or ended since
    the work began (it can make no new standing work), or the item's Next check falls on or past
    the end date."""
    root = tasks.root(database, task)
    params = RoutineScheduleParams(
        name=check_name(item.text),
        subject="open_item:" + item.id,
        reason="Continue the pending outcome at its useful check time.",
        instruction=check_steps(item.id, item.done_when),
        trigger=OnceTrigger(kind="once", at=item.check_at or now),
        completion_condition=item.done_when,
    )
    inherit(database, params, root, execution_cards.find(database, root.id))
    nearest = min((at for at in (params.ends_at, kept) if at is not None), default=None)
    if nearest is not None and item.check_at is not None and item.check_at >= nearest:
        raise ValueError("The outcome check must precede its inherited deadline.")
    return nearest
