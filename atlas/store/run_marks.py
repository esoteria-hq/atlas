"""What each run was marked: the user's thumbs on its reply and the flags its Trace raised as it
ended. Each mark is queued to reach Langfuse as a score; a changed thumb replaces it there."""

import sqlite3
from typing import Literal

from atlas.store import runs, trace_outbox, traces
from atlas.store.db import transaction

# The flags a run's Trace raises as it ends, each a mark of 1.
type Flag = Literal[
    "model_error", "tool_failure", "stopped", "corrected", "stalled", "budget", "length"
]

THUMBS = "thumbs"
# An Admin saved the run in a test set (`trace_sets.save`), the set's name its comment.
TEST_SET = "test_set"


def mark(
    database: sqlite3.Connection,
    run_id: str,
    name: str,
    value: float,
    *,
    now: float,
    comment: str | None = None,
) -> None:
    """Mark the run, replacing its mark of that name, and queue it for Langfuse."""
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO run_marks (run_id, name, value, comment) VALUES (?, ?, ?, ?)",
            (run_id, name, value, comment),
        )
        trace_outbox.queue_score(database, run_id, name, now=now)


def unmark(database: sqlite3.Connection, run_id: str, name: str, *, now: float) -> None:
    """Take the mark off; its score in Langfuse goes too."""
    with transaction(database):
        database.execute("DELETE FROM run_marks WHERE run_id = ? AND name = ?", (run_id, name))
        trace_outbox.queue_score(database, run_id, name, now=now)


def thumbs(
    database: sqlite3.Connection,
    session_id: str,
    message_id: int,
    rating: str | None,
    *,
    now: float,
) -> None:
    """The user's thumbs on the reply to their message `message_id`, as a mark on the run that
    answered it (its newest): 1 up, 0 down; None takes it off."""
    row = database.execute(
        "SELECT id FROM runs WHERE session_id = ? AND json_extract(start, '$.message_id') = ?"
        " ORDER BY started_at DESC, rowid DESC LIMIT 1",
        (session_id, message_id),
    ).fetchone()
    if row is None:
        return
    if rating is None:
        unmark(database, row[0], THUMBS, now=now)
    else:
        mark(database, row[0], THUMBS, 1 if rating == "up" else 0, now=now)


def marks_of(database: sqlite3.Connection, run_id: str) -> dict[str, float]:
    rows = database.execute("SELECT name, value FROM run_marks WHERE run_id = ?", (run_id,))
    return dict(rows.fetchall())


def flag(database: sqlite3.Connection, run: runs.Run, *, now: float) -> None:
    """Mark the flags the ended run's Trace raises."""
    calls = traces.calls(database, run.id)
    tools = traces.tool_calls(database, run.id)
    raised: dict[Flag, bool] = {
        "model_error": any(
            call.status == "failed" and _the_runs_own(database, call, run) for call in calls
        ),
        "tool_failure": _a_tool_failed(tools),
        "stopped": run.ending == "stopped",
        # A call cut short in a run the user didn't stop: their correction redirected it.
        "corrected": run.ending != "stopped" and any(call.status == "cut" for call in calls),
        "stalled": run.detail == "stalled",
        "budget": run.detail in ("budget", "quota", "iterations", "check-in"),
        # OpenAI stopped one of its own replies at the output limit.
        "length": any(
            call.error_code == "incomplete:max_output_tokens" and _the_runs_own(database, call, run)
            for call in calls
        ),
    }
    for name, up in raised.items():
        if up:
            mark(database, run.id, name, 1, now=now)


def flag_tool_failure(database: sqlite3.Connection, run_id: str, *, now: float) -> None:
    """Mark `tool_failure` on an ended run whose Trace gained a failed tool call after it ended (a
    card's press carried out and refused); nothing when it had the mark or has no failure."""
    if "tool_failure" in marks_of(database, run_id):
        return
    if _a_tool_failed(traces.tool_calls(database, run_id)):
        mark(database, run_id, "tool_failure", 1, now=now)


def _a_tool_failed(tools: list[traces.TracedTool]) -> bool:
    """A tool call failed, or its result says it failed; a card's proposal the user turned down,
    or that expired, never ran, so it didn't fail."""
    return any(
        (not tool.ok or tool.failed_in_its_result) and not traces.never_ran(tool) for tool in tools
    )


def _the_runs_own(database: sqlite3.Connection, call: traces.Call, run: runs.Run) -> bool:
    """Whether a call was the run's own, not a side call beside it (a title's): its prompt cache
    is the session's (`ModelRequest.cache_scope`), which a Gemini call's Trace keeps as its `scope`
    (`gemini_transport`). A failed call is never labelled by its usage."""
    body = traces.sent(database, call.id)
    key = body.get("prompt_cache_key") or body.get("scope", "")
    return isinstance(key, str) and key.endswith(f":{run.session_id}")


def failing(
    database: sqlite3.Connection,
    *,
    since: float | None = None,
    limit: int = 50,
    tool_failures: bool = True,
) -> list[runs.Run]:
    """Runs that failed, crashed, raised a model or tool failure, or got a thumbs-down, oldest
    first: a reply that worked but was wrong counts. With `tool_failures` off, a run whose only
    trouble was a tool failure doesn't: the model usually recovered and answered."""
    flags: tuple[Flag, ...] = ("model_error", "tool_failure") if tool_failures else ("model_error",)
    rows = database.execute(
        "SELECT id FROM runs WHERE started_at >= ? AND (ending IN ('failed', 'crashed')"
        " OR EXISTS (SELECT 1 FROM run_marks WHERE run_marks.run_id = runs.id AND"
        f" ((name = ? AND value = 0) OR name IN ({', '.join('?' * len(flags))}))))"
        " ORDER BY started_at, rowid LIMIT ?",
        (since or 0, THUMBS, *flags, limit),
    ).fetchall()
    found = [runs.find(database, run_id) for (run_id,) in rows]
    return [run for run in found if run is not None]
