"""A Subagent's assignment, closing its prompt (`subagent_prompt`): the prompt its parent wrote;
where the task came from, labelled by origin (the user's own words, a routine the user accepted,
or Atlas's own look at a change) as context and never as a new request; the parent task's
accepted Sales quote from the server's records, when it has one; and the Subagent's rules."""

import sqlite3
from datetime import UTC, datetime

from atlas.config import rep_timezone
from atlas.store import routines, sales_quotes, task_directions, tasks
from atlas.text_security import redact

_WITHIN_THE_QUOTE = (
    "You may perform the assigned lookups within the parent task's accepted quote and its "
    "remaining limits. You can't accept a quote, increase its budget, buy another service or "
    "authorize sending. Return the results and any exact drafts to Atlas."
)


def instructions(database: sqlite3.Connection, parent: tasks.Task, prompt: str) -> str:
    """The Subagent's assignment from `parent`. The accepted-quote paragraph appears only while
    the parent's task family has a paid quote still covering lookups (`sales_quotes.accepted`)."""
    lines = [
        f"Your assignment: {prompt}",
        f"Where this comes from: {origin(database, parent)}. This is context for your part, not a "
        "new request.",
    ]
    if quotes := quote_lines(database, parent):
        lines += [_WITHIN_THE_QUOTE, *quotes]
    return "\n".join(lines)


def origin(database: sqlite3.Connection, task: tasks.Task) -> str:
    """Where `task`'s root came from: the routine the user accepted behind a routine's run,
    Atlas's own look at a change behind an event, Atlas's own round, or else the user's own
    words, oldest first."""
    root = tasks.root(database, task)
    if routine := routines.of_task(database, root.id):
        return f"A routine the user accepted: {redact(routine.instruction)}"
    if root.trigger == "event":
        return f"Atlas's own look at a change: {_change(database, root)}"
    if root.trigger == "round":
        return f"Atlas's own round over what the user has going on ({_when(root.created_at)})"
    said = [f"“{redact(text)}”" for text in task_directions.rep_instructions(database, root)]
    return "The user asked: " + ", then ".join(said)


def quote_lines(database: sqlite3.Connection, task: tasks.Task) -> list[str]:
    """One line per paid quote of the task's family still covering lookups: what it covers and
    what is left of each; [] when there is none."""
    return [
        f"Accepted quote {quote.quote_id} for {quote.who}: "
        + "; ".join(f"{each.step} up to {each.most}, {each.left} left" for each in quote.covers)
        + "."
        for quote in sales_quotes.accepted(database, task)
    ]


def _change(database: sqlite3.Connection, root: tasks.Task) -> str:
    """The change behind Atlas's own run: the source observation it was started for, with its
    source and when it was seen; else what the run was started with, and when."""
    row = database.execute(
        "SELECT source, resource, occurred_at FROM proactive_observations WHERE task_id=?"
        " ORDER BY received_at DESC LIMIT 1",
        (root.id,),
    ).fetchone()
    if row is None:
        return f"{redact(root.instruction)} ({_when(root.created_at)})"
    source, resource, seen = row
    return f"{source} {resource}, seen {_when(seen)}"


def _when(moment: float) -> str:
    zone = rep_timezone()
    local = datetime.fromtimestamp(moment, zone or UTC)
    return f"{local:%Y-%m-%d %H:%M} ({zone.key if zone else 'UTC'})"
