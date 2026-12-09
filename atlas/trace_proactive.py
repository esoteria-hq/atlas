"""`atlas trace proactive`: one user's proactivity over a span, in time order, as an Admin reads
it: the notices each app's receivers refused, what readers passed over, Gaps, the changes kept and
what became of each, every Round slot and the other runs Atlas started itself."""

import sqlite3
from dataclasses import replace

from atlas import trace_why
from atlas.store import (
    card_dismissals,
    gaps,
    observations,
    passed_over,
    rounds,
    runs,
    tasks,
    waits,
    wake_up_ends,
)
from atlas.trace_view import came_to, when


def proactive(
    database: sqlite3.Connection, *, since: float, until: float, source: str | None = None
) -> str:
    """One line per thing that happened in [since, until), oldest first."""
    lines: list[tuple[float, str]] = trace_why.refusal_lines(database, source, since)
    lines += [
        (recorded.item.happened_at, trace_why.passed_line(recorded.item))
        for recorded in passed_over.matching(database, source=source, since=since)
    ]
    lines += [
        (gap.recorded_at, trace_why.gap_line(gap))
        for gap in gaps.listed(
            database,
            sources=observations.SOURCES_OF.get(source or "") if source else None,
            since=since,
        )
    ]
    kept = observations.kept(
        database,
        sources=observations.SOURCES_OF.get(source) if source else None,
        since=since,
    )
    ends = wake_up_ends.of(database, [each.id for each in kept], now=until)
    lines += [
        (each.received_at, trace_why.kept_line(each, _check_end(database, each, end)))
        for each in kept
        if (end := ends.get(each.id)) is not None
    ]
    if source is None:
        lines += _rounds(database, since, until) + _own_runs(database, since)
    lines = [(at, line) for at, line in lines if since <= at < until]
    lines.sort(key=lambda each: each[0])
    return "".join(line for _, line in lines) or "Nothing Atlas did on its own in that time.\n"


def _check_end(
    database: sqlite3.Connection, kept: observations.KeptMail, end: wake_up_ends.End
) -> wake_up_ends.End:
    if kept.source != "atlas.check" or end.task_id is None:
        return end
    task = tasks.find(database, end.task_id)
    if task is None:
        return end
    if task.status == "waiting" and task.wait_reason == waits.ANSWER:
        return replace(end, ending="waiting", why=waits.ANSWER, how=None)
    if task.status == "stopped" and end.ending == "waiting" and end.why == waits.ANSWER:
        dismissal = card_dismissals.find(database, task.id)
        why = "withdrawn" if dismissal is not None and dismissal.withdrawn_reason else "stopped"
        return replace(end, ending="dropped", why=why)
    return end


def _rounds(database: sqlite3.Connection, since: float, until: float) -> list[tuple[float, str]]:
    lines: list[tuple[float, str]] = []
    for done in rounds.ran(database, since=since, until=until):
        ran = runs.of_task(database, done.task_id) if done.task_id else []
        ended = _ended(ran[-1]) if ran else " (its run hasn't started)"
        note = "" if done.note else ", no note left"
        lines.append(
            (done.slot_at, f"{when(done.slot_at)}  Round {done.occurrence} ran{note}{ended}\n")
        )
    for slot in rounds.slots(database, since=since, until=until):
        lines.append(
            (
                slot.slot_at,
                f"{when(slot.slot_at)}  Round {slot.occurrence} {slot.state}: {slot.reason}\n",
            )
        )
    return lines


def _own_runs(database: sqlite3.Connection, since: float) -> list[tuple[float, str]]:
    return [
        (run.started_at, f"{when(run.started_at)}  {run.toolset} run {run.id}{_ended(run)}\n")
        for run in runs.recent(database, limit=10_000, trigger="job", since=since)
        if run.toolset != "child"
    ]


def _ended(run: runs.Run) -> str:
    if run.ending is None:
        return " (running)"
    return f" {came_to(run, run.ending)}"
