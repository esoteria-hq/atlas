"""What an edit of a routine Atlas set up for its own goal does to that goal: any save of the user's
own (Routines, their chat, Compose or a card's discussion), a rename too, lets its runs read the
user's money apps when the Round set it up (`round_started.routine_adopted`) and changes nothing
else of it; their edit of what it does makes it theirs, replacing the goal while keeping its
origins readable; Atlas's own edit (a run's repair, the one-off rewrite of saved routines) keeps
it Atlas's, with its goal, origins and Open item."""

import json
import re
import sqlite3

from atlas.api.contracts.routines import RoutineSaveParams
from atlas.store import (
    open_item_routines,
    round_started,
    routine_automation,
    routine_states,
    routines,
)
from atlas.store.lifecycles import ROUTINE_AUTOMATION

# A routine Atlas makes for its own goal may end by what its instruction says.
_FINISHED_WHEN = re.compile(r"finished when\s*:", re.IGNORECASE)


def finished_when(instruction: str) -> str:
    """What the instruction's "Finished when:" line says ends the routine; '' when it has none."""
    parts = _FINISHED_WHEN.split(instruction, maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def synchronize(
    database: sqlite3.Connection,
    previous: routines.Routine | None,
    routine: routines.Routine,
    previous_scope: str | None,
    params: RoutineSaveParams,
    now: float,
    *,
    by_the_user: bool,
) -> None:
    """Reset material scope in the save transaction; cosmetic edits retain Stop ancestry. An edit
    not `by_the_user` keeps the goal Atlas's own (`_kept_atlas_s`)."""
    automated = routine_automation.find(database, routine.id)
    if previous is None or automated is None:
        return
    if not by_the_user:
        _kept_atlas_s(database, routine, automated)
        return
    round_started.routine_adopted(database, routine.id)
    material = previous_scope != routines.memory_scope(database, routine)
    renewed = automated.state in ROUTINE_AUTOMATION.group("over")
    if material or renewed:
        condition = _ending(previous, routine, automated)
        routine_automation.stop_children(database, routine.id, now)
        database.execute("UPDATE routine_origins SET active=0 WHERE routine_id=?", (routine.id,))
        open_item_routines.untie(database, routine.id)
        scope = json.dumps({"projects": []}, sort_keys=True)
        ROUTINE_AUTOMATION.move(
            database,
            routine.id,
            "active" if routine.enabled else "paused",
            sets={
                "subject": routine.name,
                "goal": routine.instruction,
                "reason": "The user saved a new goal.",
                "scope_json": scope,
                "match_key": _edited_key(routine),
                "completion_condition": condition,
                "unbounded": automated.unbounded and bool(routine.schedule),
                "explicit_timing": 1,
            },
        )
        routine_states.renewed(database, routine.id)
    else:
        if automated.state == "paused":
            database.execute("UPDATE routines SET enabled=0 WHERE id=?", (routine.id,))
        _pin_timing(database, previous, routine)


def _edited_key(routine: routines.Routine) -> str:
    """The match key a user's edit gives the goal, a stored value kept as it was."""
    return f"rep-edit:{routine.id}:{routine.revision}"  # allow-word: rep


def _pin_timing(
    database: sqlite3.Connection,
    previous: routines.Routine,
    routine: routines.Routine,
) -> None:
    if (
        previous.schedule != routine.schedule
        or previous.next_at != routine.next_at
        or previous.timezone != routine.timezone
        or previous.ends_at != routine.ends_at
    ):
        database.execute(
            "UPDATE routine_automation SET explicit_timing=1,match_key=? WHERE routine_id=?",
            (_edited_key(routine), routine.id),
        )


def _ending(
    previous: routines.Routine,
    routine: routines.Routine,
    automated: routine_automation.Automation,
) -> str:
    """What still ends the edited goal: its completion condition while the instruction is
    unchanged. A schedule needs that, an end date or an unbounded watch."""
    condition = (
        automated.completion_condition if previous.instruction == routine.instruction else ""
    )
    if routine.schedule and not (condition or routine.ends_at or automated.unbounded):
        raise ValueError("A changed temporary watch needs an ending; choose a one-off check first.")
    return condition


def _kept_atlas_s(
    database: sqlite3.Connection,
    routine: routines.Routine,
    automated: routine_automation.Automation,
) -> None:
    """Atlas changed its own follow-up within its goal: the goal, origins, Open item, timing
    ownership and state stay; its ending is the new instruction's "Finished when:" line, else the
    one it had. A schedule must still end."""
    condition = finished_when(routine.instruction) or automated.completion_condition
    if routine.schedule and not (condition or routine.ends_at or automated.unbounded):
        raise ValueError(
            "A routine for Atlas's own follow-up must end: keep its end date, or end its "
            "instruction with a line saying when it is finished (Finished when: …)."
        )
    database.execute(
        "UPDATE routine_automation SET completion_condition=? WHERE routine_id=?",
        (condition, routine.id),
    )
    if automated.state == "paused":
        database.execute("UPDATE routines SET enabled=0 WHERE id=?", (routine.id,))
