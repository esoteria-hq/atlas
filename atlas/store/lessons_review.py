"""The weekly Lessons review's records: its job, when its last run ended well, and its learned
line on What Atlas did."""

import sqlite3
from collections.abc import Sequence
from datetime import datetime

from atlas.memory.lessons import SECTIONS, Change
from atlas.store import jobs
from atlas.store.trail import Entry, Link

JOB = "lessons.review"

HEADING = "Atlas went over what it brought this week"
_ORIGIN = "lessons_review:"
_SAID = {"add": "added", "update": "updated", "remove": "removed"}


def ended_well_at(database: sqlite3.Connection) -> float | None:
    """None before a run ended well."""
    (at,) = database.execute(
        "SELECT MAX(finished_at) FROM job_runs WHERE job_id = ? AND status = 'ok'", (JOB,)
    ).fetchone()
    return None if at is None else float(at)


def cut_off(database: sqlite3.Connection, *, now: float, error: str) -> None:
    """A run going is cut off, so it writes nothing it read before the forgetting."""
    jobs.cut_off_run(database, JOB, now=now, error=error)


def said(changes: Sequence[Change]) -> str:
    counts = [(sum(change.op == op for change in changes), word) for op, word in _SAID.items()]
    made = [(count, word) for count, word in counts if count]
    nouns = ["lesson " if count == 1 else "lessons " for count, _ in made[:1]]
    return ", ".join(
        f"{count} {(nouns[0] if i == 0 else '')}{word}" for i, (count, word) in enumerate(made)
    )


def learned(changes: Sequence[Change]) -> list[Entry]:
    """One line per review, whose changes share the time it read the file at; the user's own
    changes get no line."""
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
