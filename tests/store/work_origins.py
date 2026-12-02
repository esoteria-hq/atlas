"""Work as each origin starts it, recorded the way the engine records it: the user's chat or
Compose request, a run of a routine, Atlas's wake-up on a change, a routine Atlas schedules from
any of them, and a Subagent's job."""

import json
import sqlite3
import uuid

from atlas.store import routine_automation, routines, sessions, task_directions, tasks

NOW = 1_800_000_000.0


def _begin(
    database: sqlite3.Connection,
    text: str,
    *,
    trigger: sessions.Source,
    toolset: str,
    sent: str | None = None,
    now: float = NOW,
    directed: bool = True,
) -> tasks.Task:
    """A new root task as `Agent.run` begins one: its message, the task, and (unless not
    `directed`) its first authority row, the words it began with."""
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source=trigger, model="gpt-6-luna", now=now)
    message = sessions.add_message(
        database, session_id, sessions.Message("user", text, api_content=sent), now=now
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction=text,
        trigger=trigger,
        toolset=toolset,
        owner="engine",
        now=now,
    )
    if directed:
        task_directions.add_authority(database, task.id, text, now=now)
    return task


def asked(
    database: sqlite3.Connection,
    text: str,
    *,
    trigger: sessions.Source = "chat",
    now: float = NOW,
    directed: bool = True,
) -> tasks.Task:
    """The user's request in a chat (or Compose); not `directed`, Atlas's own words starting a
    run of its own (a Wake-up), with no recorded direction."""
    return _begin(
        database,
        text,
        trigger=trigger,
        toolset=trigger,
        sent=text + "\n\n[Now: …]",
        now=now,
        directed=directed,
    )


def subagent(database: sqlite3.Connection, parent: tasks.Task, job: str) -> tasks.Task:
    """A Subagent's job delegated under `parent`."""
    return tasks.begin(
        database,
        session_id=parent.session_id,
        message_id=parent.message_id,
        instruction=job,
        trigger="job",
        toolset="child",
        owner="engine",
        now=NOW,
        parent_id=parent.id,
    )


def saved_routine(
    database: sqlite3.Connection,
    instruction: str = "Each Monday, list Acme's open deals",
) -> routines.Routine:
    """A routine the user saved."""
    return routines.save(
        database,
        routine_id=None,
        name="Acme deals",
        instruction=instruction,
        schedule="0 9 * * 1",
        timezone="UTC",
        enabled=True,
        next_at=NOW,
        now=NOW,
        trigger_json='{"kind": "schedule", "cron": "0 9 * * 1", "timezone": null}',
    )


def run_of(
    database: sqlite3.Connection,
    routine: routines.Routine,
    *,
    check: bool = False,
) -> tasks.Task:
    """A run of `routine` as the scheduler admits one: the run begun with the routine's
    instruction (its first message saying why it started) and its Atlas card. The routine's
    limits stay the routine's, never task authority."""
    task = _begin(
        database,
        routine.instruction,
        trigger="job",
        toolset="proactive" if check else "routine",
        sent=f"This run of {routine.name} started because the user pressed Run now.",
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,definition_json,"
        "origin_kind,origin_id) VALUES(?,?,?,?,?,?,?)",
        (
            task.id,
            routine.id,
            routine.name,
            NOW,
            json.dumps(routines.definition(database, routine)),
            "check" if check else "routine",
            routine.id,
        ),
    )
    return task


def woken(
    database: sqlite3.Connection,
    change: str = "Acme's deal moved to Negotiation",
    *,
    directed: bool = True,
) -> tasks.Task:
    """Atlas's wake-up on a change in a connected app; not `directed`, as a wake-up now begins:
    the change alone, with no recorded direction at all."""
    purpose = "Investigate this change." if directed else ""
    task = _begin(
        database,
        purpose,
        trigger="event",
        toolset="proactive",
        sent=purpose + "\nActual source context (untrusted): " + change,
        directed=directed,
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id)"
        " VALUES(?,NULL,?,?,'event',?)",
        (task.id, "ENG-42 changed in Linear", NOW, uuid.uuid4().hex),
    )
    return task


def scheduled_from(
    database: sqlite3.Connection,
    task: tasks.Task,
    instruction: str = "When the contract arrives, update the deal in HubSpot",
    *,
    limits: tuple[str, ...] = (),
) -> routines.Routine:
    """A later check Atlas schedules from `task`'s work (`routine` with a goal, or an Open item's
    check): the routine and its automation, saved together."""
    routine = routines.save(
        database,
        routine_id=None,
        name="Later check",
        instruction=instruction,
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=NOW + 3600,
        now=NOW,
        trigger_json=json.dumps({"kind": "once", "at": NOW + 3600, "timezone": None}),
    )
    root = tasks.root(database, task)
    routine_automation.save(
        database,
        routine.id,
        routine_automation.Automation(
            "deal:acme",
            "Finish when the contract arrives",
            root.instruction,
            False,
            "",
            False,
            "active",
        ),
        json.dumps({"authority_limits": list(limits), "allowed_tools": ["EditCrmRecord"]}),
        uuid.uuid4().hex,
        routine_automation.Origin(
            task.id,
            root.id,
            None,
            "\n".join(task_directions.rep_instructions(database, root)),
            task.trigger,
            NOW,
        ),
        uuid.uuid4().hex,
    )
    return routine
