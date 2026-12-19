"""Finding runs for an Admin's `atlas trace list`: by when they started, their session, trigger
or toolset, whether they failed, and words their Trace holds."""

import sqlite3
from dataclasses import dataclass
from typing import Any

from atlas.store import run_marks, runs, trace_words
from atlas.store.usage import Usage

SHORTEST_SESSION_PREFIX = 8
_RUN_COLUMNS = (
    "id, session_id, task_id, trigger, toolset, surface, prompt_version, model, started_at,"
    " ended_at, ending, detail, parent_run_id, routine_id, occurrence, input_tokens,"
    " cached_tokens, cache_write_tokens, output_tokens, reasoning_tokens, cost_usd, outcome,"
    " outcome_reason"
)


@dataclass(frozen=True)
class Search:
    """What the runs must match; None or False matches any. `since` is inclusive, `until` not;
    `words` match case-insensitively."""

    trigger: str | None = None
    toolset: str | None = None
    since: float | None = None
    until: float | None = None
    session_id: str | None = None
    words: str | None = None
    failing: bool = False


def _row_to_run(row: tuple[Any, ...]) -> runs.Run:
    return runs.Run(*row[:15], usage=Usage(*row[15:21]), outcome=row[21], outcome_reason=row[22])


def found(
    database: sqlite3.Connection, search: Search, *, limit: int, from_start: bool
) -> list[runs.Run]:
    """Up to `limit` matching runs: the earliest, oldest first, with `from_start`; else the
    latest, newest first."""
    if search.words:
        trace_words.register(database)
    clauses, args = _clauses(search)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order = "ASC" if from_start else "DESC"
    rows = database.execute(
        f"SELECT {_RUN_COLUMNS} FROM runs {where} ORDER BY started_at {order}, rowid {order}"
        " LIMIT ?",
        (*args, limit),
    ).fetchall()
    return [_row_to_run(row) for row in rows]


def counted(database: sqlite3.Connection, search: Search) -> int:
    if search.words:
        trace_words.register(database)
    clauses, args = _clauses(search)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    (matching,) = database.execute(f"SELECT count(*) FROM runs {where}", args).fetchone()
    return int(matching)


def sessions_starting(database: sqlite3.Connection, prefix: str) -> list[str]:
    """The ids of the sessions with runs whose id starts with `prefix` (or is it), sorted."""
    rows = database.execute(
        "SELECT DISTINCT session_id FROM runs WHERE substr(session_id, 1, ?) = ?"
        " ORDER BY session_id",
        (len(prefix), prefix),
    ).fetchall()
    return [str(session_id) for (session_id,) in rows]


def _clauses(search: Search) -> tuple[list[str], list[object]]:
    clauses: list[str] = []
    args: list[object] = []
    for clause, value in (
        ("trigger = ?", search.trigger),
        ("toolset = ?", search.toolset),
        ("started_at >= ?", search.since),
        ("started_at < ?", search.until),
        ("session_id = ?", search.session_id),
    ):
        if value is not None:
            clauses.append(clause)
            args.append(value)
    if search.failing:
        clauses.append(
            "(ending IN ('failed', 'crashed') OR EXISTS (SELECT 1 FROM run_marks"
            " WHERE run_marks.run_id = runs.id AND ((name = ? AND value = 0)"
            " OR name IN ('model_error', 'tool_failure'))))"
        )
        args.append(run_marks.THUMBS)
    if search.words:
        clause, words_args = _holding(search.words)
        clauses.append(clause)
        args += words_args
    return clauses, args


def jobs_holding(database: sqlite3.Connection, words: str) -> set[int]:
    """The ids of the job runs whose model calls hold `words` in what they answered."""
    trace_words.register(database)
    held, args = trace_words.answer_holding("output", words)
    rows = database.execute(
        f"SELECT DISTINCT job_run_id FROM trace_calls WHERE job_run_id IS NOT NULL AND {held}",
        args,
    ).fetchall()
    return {int(job_run_id) for (job_run_id,) in rows}


def side_calls_holding(database: sqlite3.Connection, words: str) -> set[str]:
    """The ids of the side calls (made outside any run or job) whose answers hold `words`."""
    trace_words.register(database)
    held, args = trace_words.answer_holding("output", words)
    rows = database.execute(
        f"SELECT id FROM trace_calls WHERE run_id IS NULL AND job_run_id IS NULL AND {held}",
        args,
    ).fetchall()
    return {str(call_id) for (call_id,) in rows}


def _holding(words: str) -> tuple[str, list[object]]:
    said, said_args = trace_words.text_holding("messages.content", words)
    answered, answered_args = trace_words.answer_holding("trace_calls.output", words)
    called, called_args = trace_words.text_holding("trace_tool_calls.arguments", words)
    resulted, resulted_args = trace_words.text_holding("trace_tool_calls.output", words)
    clause = (
        "(EXISTS (SELECT 1 FROM messages WHERE messages.id = json_extract(runs.start,"
        f" '$.message_id') AND messages.role = 'user' AND {said})"
        " OR EXISTS (SELECT 1 FROM messages WHERE messages.session_id = runs.session_id"
        " AND messages.role = 'user' AND messages.created_at >= runs.started_at"
        " AND messages.created_at <= coalesce(runs.ended_at, 9e999)"
        f" AND {said})"
        " OR EXISTS (SELECT 1 FROM trace_calls WHERE trace_calls.run_id = runs.id"
        f" AND {answered})"
        " OR EXISTS (SELECT 1 FROM trace_tool_calls WHERE trace_tool_calls.run_id = runs.id"
        f" AND ({called} OR {resulted})))"
    )
    return clause, [*said_args, *said_args, *answered_args, *called_args, *resulted_args]
