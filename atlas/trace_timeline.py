"""One profile's evening as it happened, for an Admin: its runs starting and ending, the job runs
that failed or called the model, the cards Atlas made (approvals, each decided and its press ended,
with its problem, and proactive cards shown or held) and the desktop's timings, in time order."""

import sqlite3

from atlas import trace_view
from atlas.store import desktop_beats, execution_cards, paid_calls, runs, traces


def timeline(database: sqlite3.Connection, *, since: float, until: float | None = None) -> str:
    """Every event from `since` (Unix seconds) on, and before `until` when given, oldest first,
    one per line."""
    events: list[tuple[float, str]] = []
    for run in runs.recent(database, limit=10_000, since=since, until=until):
        events.append((run.started_at, f"run {run.id} {run.trigger} session {run.session_id}"))
        if run.ended_at is not None:
            detail = f" ({run.detail})" if run.detail else ""
            events.append((run.ended_at, f"ended {run.id} {run.ending}{detail}"))
            if run.outcome in ("card shown", "card held") and run.task_id:
                # The proactive card the run brought, shown or held, beside approvals.
                card = execution_cards.find(
                    database, execution_cards.owning_card(database, run.task_id) or run.task_id
                )
                title = card.title if card else ""
                reason = f" ({run.outcome_reason})" if run.outcome_reason else ""
                events.append((run.ended_at, f"{run.outcome} {title}{reason}"))
    # Its model calls alone: a picture or speech it paid for isn't one.
    paid = sorted(paid_calls.KINDS)
    jobs = database.execute(
        "SELECT job_runs.started_at, job_runs.job_id, job_runs.status, job_runs.error,"
        " (SELECT count(*) FROM trace_calls WHERE trace_calls.job_run_id = job_runs.id"
        f"  AND coalesce(trace_calls.kind, '') NOT IN ({', '.join('?' * len(paid))}))"
        " FROM job_runs WHERE job_runs.started_at >= ?",
        (*paid, since),
    ).fetchall()
    for started, job_id, status, error, calls in jobs:
        if status != "ok" or calls:
            said = f": {error}" if error else ""
            events.append((started, f"job {job_id} {status}, {calls} model call(s){said}"))
    cards = database.execute(
        "SELECT created_at, kind, summary, status FROM approvals WHERE created_at >= ?", (since,)
    ).fetchall()
    events += [(at, f"card {kind} {summary} ({status})") for at, kind, summary, status in cards]
    events += _card_presses(database, since)
    events += [
        (beat.at, f"desktop {beat.kind}" + (f": {beat.detail}" if beat.detail else ""))
        for beat in desktop_beats.since(database, since)
    ]
    events.sort(key=lambda event: event[0])
    if until is not None:
        events = [event for event in events if event[0] < until]
    return "".join(f"{trace_view.when(at)}  {said}\n" for at, said in events) or "Nothing yet.\n"


def _card_presses(database: sqlite3.Connection, since: float) -> list[tuple[float, str]]:
    """Each card decided from `since` on, when, and how its press ended and when, with its
    problem, as its proposing run's Trace keeps it (`api.card_press_traces`)."""
    events: list[tuple[float, str]] = []
    for at, kind, summary, by in database.execute(
        "SELECT decided_at, kind, summary, decided_by FROM approvals"
        " WHERE decided_at >= ? AND decided_by IS NOT NULL",
        (since,),
    ):
        events.append((at, f"card {kind} decided ({by}): {summary}"))
    for ended, kind, status, problem in database.execute(
        "SELECT ended_at, name, json_extract(output, '$.status'),"
        " json_extract(output, '$.problem') FROM trace_tool_calls"
        " WHERE call_id LIKE ? AND ended_at >= ?",
        (f"{traces.CARD_PRESS}%", since),
    ):
        said = f": {problem}" if problem else ""
        events.append((ended, f"card {kind} ended {status}{said}"))
    return events
