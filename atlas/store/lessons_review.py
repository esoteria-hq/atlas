"""The weekly Lessons review's records (`atlas.api.lessons_review`): its job (`lessons.review`,
weekly, which the engine runs), when its last run ended well, and its learned line on What Atlas
did. The review keeps nothing else: what it changed is LESSONS.md's own change log
(`memory.lessons.history`), which What Atlas did reads its line from, so a run that wrote and then
died is told by its changes, once."""

import sqlite3
from collections.abc import Sequence
from datetime import datetime

from atlas.memory.lessons import SECTIONS, Change
from atlas.store import jobs
from atlas.store.trail import Entry, Link

# The review's job: a built-in one, its id its kind.
JOB = "lessons.review"

HEADING = "Atlas went over what it brought this week"
# A learned line's id: this, then the id of the first change it tells of.
_ORIGIN = "lessons_review:"
_SAID = {"add": "added", "update": "updated", "remove": "removed"}


def ended_well_at(database: sqlite3.Connection) -> float | None:
    """When the review's last run that ended well finished; None before one did. The lessons the
    review changed after it were changed by a run that hasn't told of them yet."""
    (at,) = database.execute(
        "SELECT MAX(finished_at) FROM job_runs WHERE job_id = ? AND status = 'ok'", (JOB,)
    ).fetchone()
    return None if at is None else float(at)


def cut_off(database: sqlite3.Connection, *, now: float, error: str) -> None:
    """Forget everything's part for the review: a run going is cut off, so it writes nothing it
    read before the forgetting (`jobs.still_running`)."""
    jobs.cut_off_run(database, JOB, now=now, error=error)


def said(changes: Sequence[Change]) -> str:
    """What `changes` did in a few words: "1 lesson added, 2 removed"."""
    counts = [(sum(change.op == op for change in changes), word) for op, word in _SAID.items()]
    made = [(count, word) for count, word in counts if count]
    nouns = ["lesson " if count == 1 else "lessons " for count, _ in made[:1]]
    return ", ".join(
        f"{count} {(nouns[0] if i == 0 else '')}{word}" for i, (count, word) in enumerate(made)
    )


def learned(changes: Sequence[Change]) -> list[Entry]:
    """What Atlas did's learned line for each review in `changes` (LESSONS.md's log, as
    `memory.lessons.history` reads it): one review's changes share the time it read the file at,
    so each line sums one review, opening Settings' What Atlas brings you, where the lessons and
    their Undo are. Learned, never an action: the review changed only what Atlas knows of how
    much to bring. The user's own changes are no line here."""
    by_review: dict[datetime, list[Change]] = {}
    for change in changes:
        if change.by == "review":
            by_review.setdefault(change.at, []).append(change)
    return [
        Entry(
            id=_ORIGIN + one[0].id,
            kind="learned",
            at=at.timestamp(),
            text=f"{HEADING}: {said(one)}",
            detail="; ".join(_line(change) for change in one),
            origin="lessons",
            link=Link("settings", tab="bringing"),
        )
        for at, one in by_review.items()
    ]


def _line(change: Change) -> str:
    if change.op == "remove" and change.was is not None:
        return f"Removed: {change.was.words} ({change.why})"
    if change.line is None:
        return change.op.title()
    line = change.line
    return f"{_SAID[change.op].title()} under {SECTIONS[line.section]}: {line.words}"
