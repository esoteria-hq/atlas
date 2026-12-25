"""Traces: each model call exactly as sent and what came back, under the run it served."""

import hashlib
import json
import logging
import re
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, NamedTuple, cast

from atlas.store import runs, trace_outbox, trace_texts
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.store.lifecycles import TRACE_CALLS
from atlas.store.usage import Usage

logger = logging.getLogger(__name__)

type Json = dict[str, Any]
type CallStatus = Literal["going", "answered", "failed", "cut"]

_REF = trace_texts.REF


@dataclass(frozen=True)
class Output:
    """What a call answered. A function call's arguments are the model's text as written, read
    back parsed when they are JSON."""

    text: str = ""
    tool_calls: list[tuple[str, str, Any]] = field(default_factory=list[tuple[str, str, Any]])
    reasoning_items: int = 0
    # OpenAI's streamed reasoning summaries or DeepSeek's reasoning text; OpenAI may refuse them.
    reasoning: list[str] = field(default_factory=list[str])
    reasoning_unavailable: bool = False


class StoredToolCall(NamedTuple):
    """A tool call the model asked for, as a call's stored output keeps it: a list of these three,
    the arguments scrubbed text."""

    call_id: str
    name: str
    arguments: str


def stored_tool_calls(answered: Mapping[str, Any]) -> list[StoredToolCall]:
    calls = cast(list[object], answered.get("tool_calls") or [])
    return [
        StoredToolCall(*(str(part) for part in cast(list[object], call)))
        for call in calls
        if isinstance(call, list) and len(cast(list[object], call)) == len(StoredToolCall._fields)
    ]


@dataclass(frozen=True)
class Call:
    """One traced model call. `kind` is None until its caller records its usage; `status` is
    `going` while it streams, `cut` when a Stop or a correction cut it short, or the engine died
    during it (`settle_interrupted`, with no `ended_at`). `runs_own`: its run's loop made it, not
    a side call beside it; `redirected`: the user's correction cut it short."""

    id: str
    run_id: str | None
    kind: str | None
    message_id: int | None
    model: str
    status: CallStatus
    started_at: float
    first_token_at: float | None
    ended_at: float | None
    output: Output
    usage: Usage
    error_status: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    runs_own: bool = False
    redirected: bool = False


@dataclass(frozen=True)
class TracedTool:
    """One tool call as its run's Trace keeps it: `arguments` parsed when they are JSON, `output`
    exactly as the model was sent it. `failed_in_its_result`: the tool said it worked, but its
    result says it failed."""

    call_id: str
    name: str
    arguments: Any
    output: str
    ok: bool
    failed_in_its_result: bool
    summary: str
    started_at: float
    ended_at: float
    ends_run: bool = False


@dataclass(frozen=True)
class Begun:
    database: sqlite3.Connection
    id: str


def begin(
    database: sqlite3.Connection | None,
    body: Json,
    *,
    model: str,
    now: float,
    runs_own: bool = False,
    coding_job_id: str | None = None,
) -> Begun | None:
    """Record a call about to be sent with `body` (the SDK's keyword arguments) under the run the
    code is in, else the job run, else none (a side call); with none of them and no `database`,
    nothing is recorded (None)."""
    running, in_job = runs.current.get(), runs.job.get()
    database = running.database if running else in_job.database if in_job else database
    if database is None:
        return None
    call_id = uuid.uuid4().hex
    try:
        with transaction(database):
            request, named = trace_texts.keep_body(database, body)
            database.execute(
                "INSERT INTO trace_calls (id, run_id, job_run_id, model, request, status,"
                " started_at, coding_job_id, runs_own) VALUES (?, ?, ?, ?, ?, 'going', ?, ?, ?)",
                (
                    call_id,
                    running.id if running else None,
                    in_job.job_run_id if in_job and not running else None,
                    model,
                    json.dumps(request),
                    now,
                    coding_job_id,
                    runs_own,
                ),
            )
            trace_texts.link_call_texts(database, call_id, named)
    except sqlite3.Error:
        logger.exception("Could not trace a %s call", model)
        return None
    return Begun(database, call_id)


def ended(
    begun: Begun | None,
    *,
    status: CallStatus,
    output: Output,
    usage: Usage,
    first_token_at: float | None,
    now: float,
    error: tuple[int | None, str | None, str] | None = None,
) -> None:
    """Record how the call ended: what it answered, what it used, and OpenAI's status, code and
    message when it failed."""
    if begun is None:
        return
    error_status, error_code, error_message = error or (None, None, None)
    known = trace_texts.secrets()
    answered = {
        "text": trace_texts.scrubbed(output.text, known),
        "tool_calls": [
            list(StoredToolCall(call_id, name, trace_texts.scrubbed(str(arguments), known)))
            for call_id, name, arguments in output.tool_calls
        ],
        "reasoning_items": output.reasoning_items,
        "reasoning": [trace_texts.scrubbed(thought, known) for thought in output.reasoning],
        "reasoning_unavailable": output.reasoning_unavailable,
    }
    try:
        with transaction(begun.database):
            TRACE_CALLS.move(
                begun.database,
                begun.id,
                status,
                sets={
                    "output": json.dumps(answered),
                    "first_token_at": first_token_at,
                    "ended_at": now,
                    "error_status": error_status,
                    "error_code": error_code,
                    "error_message": error_message and trace_texts.scrubbed(error_message, known),
                    **asdict(usage),
                },
            )
    except sqlite3.Error:
        logger.exception("Could not finish tracing call %s", begun.id)


def redirected(database: sqlite3.Connection, call_id: str) -> None:
    """Record that the user's correction cut short the traced call `call_id`, when it ended cut."""
    try:
        with transaction(database):
            database.execute(
                "UPDATE trace_calls SET redirected = 1 WHERE id = ? AND status = 'cut'", (call_id,)
            )
    except sqlite3.Error:
        logger.exception("Could not record the correction that cut short call %s", call_id)


def settle_interrupted(database: sqlite3.Connection) -> None:
    """At start, before any call: each call the last process left going (killed mid-stream) is
    `cut`, as a call a Stop cuts short; when it ended isn't known, so it has no end time."""
    with transaction(database):
        left = database.execute("SELECT id FROM trace_calls WHERE status = 'going'").fetchall()
        for (call_id,) in left:
            TRACE_CALLS.move(database, call_id, "cut")


def tool_called(
    database: sqlite3.Connection,
    *,
    call_id: str,
    name: str,
    arguments: str,
    output: str,
    ok: bool,
    summary: str,
    started_at: float,
    now: float,
    ends_run: bool = False,
) -> None:
    """Record a tool call of the run the code is in (none: nothing is recorded), its result as the
    model is sent it. A call recorded again (a resumed run answering it) keeps its first record."""
    running = runs.current.get()
    if running is None:
        return
    known = trace_texts.secrets()
    failed_inside = ok and _failed_inside(output)
    try:
        with transaction(database):
            database.execute(
                "INSERT OR IGNORE INTO trace_tool_calls (run_id, call_id, name, arguments, output,"
                " ok, failed_in_its_result, summary, started_at, ended_at, ends_run)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    running.id,
                    call_id,
                    name,
                    trace_texts.scrubbed(arguments, known),
                    trace_texts.scrubbed(output, known),
                    ok,
                    failed_inside,
                    trace_texts.scrubbed(summary, known),
                    started_at,
                    now,
                    ends_run,
                ),
            )
    except sqlite3.Error:
        logger.exception("Could not trace tool call %s", call_id)
    kind = (
        ("failed in its result" if failed_inside else None)
        if ok
        else _failure_kind(output, ok=False)
    )
    if kind is not None:
        _log_failure(database, running.id, name, kind)


def _log_failure(database: sqlite3.Connection, run_id: str, name: str, kind: str) -> None:
    try:
        row = database.execute("SELECT toolset,trigger FROM runs WHERE id=?", (run_id,)).fetchone()
    except sqlite3.Error:
        row = None
    toolset, trigger = row if row else ("unknown", "unknown")
    logger.warning("tool %s failed (%s) in a %s run started by %s", name, kind, toolset, trigger)


_RAISED = re.compile(r"Tool execution failed: (\w+):")


def _failure_kind(output: str, ok: bool) -> str | None:
    if ok and not _failed_inside(output):
        return None
    if not ok:
        try:
            said: object = json.loads(output)
        except json.JSONDecodeError:
            return "failed"
        return _failure_kind_parsed(said)
    return "failed in its result"


def _failure_kind_parsed(said: object) -> str:
    error = cast(Json, said).get("error") if isinstance(said, dict) else None
    category = cast(Json, said).get("category") if isinstance(said, dict) else None
    if isinstance(category, str) and category.isidentifier():
        return category
    if not isinstance(error, str):
        return "failed"
    if raised := _RAISED.match(error):
        return f"raised {raised[1]}"
    if error == "Invalid tool arguments":
        return "invalid arguments"
    if error.startswith("Tool '") and " does not exist." in error:
        return "unknown tool"
    return "error result"


CARD_PRESS = "card:"


def card_pressed(
    database: sqlite3.Connection,
    run_id: str,
    *,
    call_id: str,
    name: str,
    arguments: str,
    output: str,
    ok: bool,
    summary: str,
    started_at: float,
    now: float,
    final: bool,
) -> bool:
    """Record what a card's press carried out as a tool call of `run_id`, the run that proposed
    it; `output` is a JSON object, which gains `final`. A final record is kept as first written;
    one not final (Atlas can't tell yet whether it went) is replaced by the next. True when this
    made the record final; a run gone with its session records nothing. Raises sqlite3.Error."""
    parsed_output = json.loads(output)
    known = trace_texts.secrets()
    with transaction(database):
        if database.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone() is None:
            return False
        kept = database.execute(
            "SELECT json_extract(output, '$.final') FROM trace_tool_calls"
            " WHERE run_id = ? AND call_id = ?",
            (run_id, call_id),
        ).fetchone()
        if kept is not None and kept[0]:
            return False
        database.execute(
            "INSERT OR REPLACE INTO trace_tool_calls (run_id, call_id, name, arguments, output,"
            " ok, failed_in_its_result, summary, started_at, ended_at, ends_run)"
            " VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 0)",
            (
                run_id,
                call_id,
                name,
                trace_texts.scrubbed(arguments, known),
                trace_texts.scrubbed(json.dumps({**parsed_output, "final": final}), known),
                ok,
                trace_texts.scrubbed(summary, known),
                started_at,
                now,
            ),
        )
    if final and not ok and parsed_output.get("ran") is not False:
        _log_failure(database, run_id, name, _failure_kind_parsed(parsed_output))
    return final


_TOOL_COLUMNS = (
    "call_id, name, arguments, output, ok, failed_in_its_result, summary, started_at, ended_at,"
    " ends_run"
)


def tool_calls(database: sqlite3.Connection, run_id: str) -> list[TracedTool]:
    """The run's tool calls in the order they ended."""
    rows = database.execute(
        f"SELECT {_TOOL_COLUMNS} FROM trace_tool_calls WHERE run_id = ? ORDER BY ended_at, rowid",
        (run_id,),
    ).fetchall()
    return [_traced(row) for row in rows]


def never_ran(tool: TracedTool) -> bool:
    """Whether the tool call is a card's proposal that ended without running: denied, expired or
    cancelled (its record's `ran` false, `card_pressed`)."""
    if not tool.call_id.startswith(CARD_PRESS):
        return False
    try:
        said = json.loads(tool.output)
    except json.JSONDecodeError:
        return False
    return isinstance(said, dict) and cast(Json, said).get("ran") is False


def tool_call(database: sqlite3.Connection, run_id: str, call_id: str) -> TracedTool | None:
    """One tool call of the run, as `tool_calls` reads it; None when it has none of that id."""
    row = database.execute(
        f"SELECT {_TOOL_COLUMNS} FROM trace_tool_calls WHERE run_id = ? AND call_id = ?",
        (run_id, call_id),
    ).fetchone()
    return None if row is None else _traced(row)


def _traced(row: tuple[Any, ...]) -> TracedTool:
    call_id, name, arguments, output, ok, failed, summary, started_at, ended_at, ends_run = row
    return TracedTool(
        call_id,
        name,
        _parsed(arguments),
        output,
        bool(ok),
        bool(failed),
        summary,
        started_at,
        ended_at,
        bool(ends_run),
    )


def _failed_inside(output: str) -> bool:
    if not output or not output.lstrip().startswith("{"):
        return False
    try:
        result = json.loads(output)
    except json.JSONDecodeError:
        return False
    if not isinstance(result, dict):
        return False
    said = cast(Json, result)
    return bool(
        said.get("error")
        or said.get("ok") is False
        or said.get("success") is False
        or said.get("status") in ("error", "failed")
    )


_CALL_COLUMNS = (
    "id, run_id, kind, message_id, model, status, started_at, first_token_at, ended_at, output,"
    " input_tokens, cached_tokens, cache_write_tokens, output_tokens, reasoning_tokens, cost_usd,"
    " error_status, error_code, error_message, runs_own, redirected"
)


def calls(database: sqlite3.Connection, run_id: str) -> list[Call]:
    """The run's traced calls, its side calls among them, in the order they began."""
    rows = database.execute(
        f"SELECT {_CALL_COLUMNS} FROM trace_calls WHERE run_id = ? ORDER BY started_at, rowid",
        (run_id,),
    ).fetchall()
    return [_call(row) for row in rows]


_UNUSED = (
    "NOT EXISTS (SELECT 1 FROM trace_call_texts WHERE trace_call_texts.fingerprint ="
    " trace_texts.fingerprint) AND NOT EXISTS (SELECT 1 FROM run_texts"
    " WHERE run_texts.fingerprint = trace_texts.fingerprint)"
)
# Fingerprints one statement names, well under SQLite's limit on bound values.
_AT_ONCE = 500


def drop_unused_texts(database: sqlite3.Connection, among: Sequence[str] | None = None) -> None:
    """Delete every text no traced call or run's start names any more; with `among`, only those
    of these fingerprints."""
    with transaction(database):
        if among is None:
            database.execute(f"DELETE FROM trace_texts WHERE {_UNUSED}")
            return
        for start in range(0, len(among), _AT_ONCE):
            chunk = among[start : start + _AT_ONCE]
            database.execute(
                f"DELETE FROM trace_texts WHERE fingerprint IN ({','.join('?' * len(chunk))})"
                f" AND {_UNUSED}",
                chunk,
            )


def drop_unused_texts_batch(database: sqlite3.Connection, *, limit: int = _AT_ONCE) -> int:
    """Delete at most `limit` orphaned `trace_texts` rows in one short write transaction."""
    sql = f"SELECT fingerprint FROM trace_texts WHERE {_UNUSED} LIMIT ?"
    candidates = [fp for (fp,) in database.execute(sql, (int(limit),))]
    if not candidates:
        return 0
    deleted = 0
    with transaction(database):
        for start in range(0, len(candidates), _AT_ONCE):
            chunk = candidates[start : start + _AT_ONCE]
            marks = ",".join("?" * len(chunk))
            deleted += database.execute(
                f"DELETE FROM trace_texts WHERE fingerprint IN ({marks}) AND {_UNUSED}", chunk
            ).rowcount
    return deleted


def forget_starts(database: sqlite3.Connection, run_ids: Sequence[str]) -> None:
    """Forget what the runs began from (`runs.start_of` then says None) and each text only their
    starts named; their model and tool calls stay."""
    with transaction(database):
        named: set[str] = set()
        for start in range(0, len(run_ids), _AT_ONCE):
            chunk = run_ids[start : start + _AT_ONCE]
            marks = ",".join("?" * len(chunk))
            named.update(
                fingerprint
                for (fingerprint,) in database.execute(
                    f"SELECT fingerprint FROM run_texts WHERE run_id IN ({marks})", chunk
                )
            )
            database.execute(f"DELETE FROM run_texts WHERE run_id IN ({marks})", chunk)
            database.execute(f"UPDATE runs SET start = NULL WHERE id IN ({marks})", chunk)
        drop_unused_texts(database, sorted(named))


def texts_of_runs(database: sqlite3.Connection, run_ids: Sequence[str]) -> list[str]:
    """The fingerprints of every text the runs' calls and starts name."""
    named: set[str] = set()
    for start in range(0, len(run_ids), _AT_ONCE):
        chunk = run_ids[start : start + _AT_ONCE]
        marks = ",".join("?" * len(chunk))
        named.update(
            fingerprint
            for (fingerprint,) in database.execute(
                "SELECT fingerprint FROM trace_call_texts WHERE call_id IN"
                f" (SELECT id FROM trace_calls WHERE run_id IN ({marks}))"
                f" UNION SELECT fingerprint FROM run_texts WHERE run_id IN ({marks})",
                [*chunk, *chunk],
            )
        )
    return sorted(named)


@dataclass(frozen=True)
class Size:
    runs: int
    calls: int
    tool_calls: int
    bytes: int


def size(database: sqlite3.Connection) -> Size:
    (runs_held,) = database.execute("SELECT count(*) FROM runs").fetchone()
    calls_held, call_bytes = database.execute(
        "SELECT count(*), coalesce(sum(length(request) + length(output)), 0) FROM trace_calls"
    ).fetchone()
    tools_held, tool_bytes = database.execute(
        "SELECT count(*), coalesce(sum(length(arguments) + length(output)), 0)"
        " FROM trace_tool_calls"
    ).fetchone()
    (text_bytes,) = database.execute(
        "SELECT coalesce(sum(length(text)), 0) FROM trace_texts"
    ).fetchone()
    return Size(runs_held, calls_held, tools_held, call_bytes + tool_bytes + text_bytes)


def run_size(database: sqlite3.Connection, run_id: str) -> int:
    """About how many characters the run's whole Trace takes written out as JSON, summed from the
    lengths the store keeps."""
    (held,) = database.execute(
        "SELECT (SELECT coalesce(sum(length(request) + length(output)), 0) FROM trace_calls"
        " WHERE run_id = ?)"
        " + (SELECT coalesce(sum(length(trace_texts.text)), 0) FROM trace_calls"
        " JOIN trace_call_texts ON trace_call_texts.call_id = trace_calls.id"
        " JOIN trace_texts ON trace_texts.fingerprint = trace_call_texts.fingerprint"
        " WHERE trace_calls.run_id = ?)"
        " + (SELECT coalesce(sum(length(arguments) + length(output)), 0) FROM trace_tool_calls"
        " WHERE run_id = ?)",
        (run_id, run_id, run_id),
    ).fetchone()
    return int(held)


def forget_all(database: sqlite3.Connection, *, profile: str, now: float) -> None:
    """Delete every Trace: each run, every call (a job's and the API's among them) and text, and
    queue their copies' deletion from Langfuse."""
    with transaction(database):
        sent = [run_id for (run_id,) in database.execute("SELECT id FROM runs")]
        sent += [
            job_trace_id(profile, job_run_id)
            for (job_run_id,) in database.execute(
                "SELECT DISTINCT job_run_id FROM trace_calls WHERE job_run_id IS NOT NULL"
            )
        ]
        sent += [trace_id for (trace_id,) in database.execute("SELECT trace_id FROM trace_copies")]
        trace_outbox.queue_deletion(database, sorted(set(sent)), now=now)
        database.execute(
            "DELETE FROM trace_outbox WHERE what IN ('run', 'job', 'coding_job', 'side')"
        )
        database.execute("DELETE FROM trace_calls")
        database.execute("DELETE FROM runs")
        database.execute("DELETE FROM trace_texts")
        database.execute("DELETE FROM desktop_beats")


def drop_job_calls_before(database: sqlite3.Connection, before: float) -> int:
    """Delete job and side model calls before `before` (Unix seconds) and their orphaned texts."""
    sql = "SELECT id FROM trace_calls WHERE run_id IS NULL AND started_at < ?"
    due = [call_id for (call_id,) in database.execute(sql, (before,))]
    if not due:
        return 0
    changed, named = 0, set[str]()
    with transaction(database):
        for start in range(0, len(due), _AT_ONCE):
            chunk = due[start : start + _AT_ONCE]
            marks = ",".join("?" * len(chunk))
            text_sql = (
                f"SELECT DISTINCT fingerprint FROM trace_call_texts WHERE call_id IN ({marks})"
            )
            named.update(fp for (fp,) in database.execute(text_sql, chunk))
            changed += database.execute(
                f"DELETE FROM trace_calls WHERE id IN ({marks})", chunk
            ).rowcount
            database.execute(
                f"DELETE FROM trace_outbox WHERE what = 'side' AND call_id IN ({marks})", chunk
            )
        if named:
            drop_unused_texts(database, sorted(named))
    return changed


def job_trace_id(profile: str, job_run_id: int) -> str:
    """The Langfuse trace a job run's model calls are copied as."""
    return hashlib.sha256(f"job:{profile}:{job_run_id}".encode()).hexdigest()[:32]


def coding_job_trace_id(profile: str, coding_job_id: str) -> str:
    """The Langfuse trace a coding job's model calls are copied as."""
    return hashlib.sha256(f"coding_job:{profile}:{coding_job_id}".encode()).hexdigest()[:32]


def forget_coding_jobs_of(
    database: sqlite3.Connection, session_id: str, *, profile: str, now: float
) -> None:
    """Before a session goes: delete the model calls of every coding job its tasks launched, its
    Subagents' tasks' too, with each text only they named and their copies still waiting, and
    queue their traces' deletion from Langfuse."""
    with transaction(database):
        launched = [
            job_id
            for (job_id,) in database.execute(
                "WITH RECURSIVE family(id) AS (SELECT id FROM tasks WHERE session_id = ?"
                " UNION SELECT tasks.id FROM tasks JOIN family ON tasks.parent_id = family.id)"
                " SELECT job_id FROM coding_jobs WHERE task_id IN family",
                (session_id,),
            )
        ]
        if not launched:
            return
        marks = ",".join("?" * len(launched))
        named = [
            fingerprint
            for (fingerprint,) in database.execute(
                "SELECT DISTINCT fingerprint FROM trace_call_texts WHERE call_id IN"
                f" (SELECT id FROM trace_calls WHERE coding_job_id IN ({marks}))",
                launched,
            )
        ]
        database.execute(f"DELETE FROM trace_calls WHERE coding_job_id IN ({marks})", launched)
        database.execute(
            f"DELETE FROM trace_outbox WHERE what = 'coding_job' AND coding_job_id IN ({marks})",
            launched,
        )
        trace_outbox.queue_deletion(
            database, [coding_job_trace_id(profile, job_id) for job_id in launched], now=now
        )
        drop_unused_texts(database, named)


@dataclass(frozen=True)
class JobWithCalls:
    job_run_id: int
    job_id: str
    started_at: float
    calls: int
    cost_usd: float


def side_calls(
    database: sqlite3.Connection, *, limit: int = 50, call_id: str | None = None
) -> list[Call]:
    """The newest model calls made outside any run or job, newest first; with `call_id`, that
    one."""
    where, args = ("AND id = ?", (call_id,)) if call_id is not None else ("", ())
    rows = database.execute(
        f"SELECT {_CALL_COLUMNS} FROM trace_calls WHERE run_id IS NULL AND job_run_id IS NULL"
        f" {where} ORDER BY started_at DESC, rowid DESC LIMIT ?",
        (*args, limit),
    ).fetchall()
    return [_call(row) for row in rows]


def coding_job_calls(database: sqlite3.Connection, coding_job_id: str) -> list[Call]:
    """The model calls a coding job made through the model relay, in the order they began."""
    rows = database.execute(
        f"SELECT {_CALL_COLUMNS} FROM trace_calls WHERE coding_job_id = ?"
        " ORDER BY started_at, rowid",
        (coding_job_id,),
    ).fetchall()
    return [_call(row) for row in rows]


def job_calls(database: sqlite3.Connection, job_run_id: int) -> list[Call]:
    """The model calls a job run made outside any run, in the order they began."""
    rows = database.execute(
        f"SELECT {_CALL_COLUMNS} FROM trace_calls WHERE job_run_id = ? ORDER BY started_at, rowid",
        (job_run_id,),
    ).fetchall()
    return [_call(row) for row in rows]


def jobs_with_calls(
    database: sqlite3.Connection, *, limit: int = 50, job_run_id: int | None = None
) -> list[JobWithCalls]:
    """The newest job runs that made model calls, newest first; with `job_run_id`, that one."""
    where, args = ("WHERE job_runs.id = ?", (job_run_id,)) if job_run_id is not None else ("", ())
    rows = database.execute(
        "SELECT job_runs.id, job_runs.job_id, job_runs.started_at, count(*),"
        " sum(trace_calls.cost_usd) FROM trace_calls JOIN job_runs"
        f" ON job_runs.id = trace_calls.job_run_id {where} GROUP BY job_runs.id"
        " ORDER BY job_runs.started_at DESC, job_runs.id DESC LIMIT ?",
        (*args, limit),
    ).fetchall()
    return [JobWithCalls(*row) for row in rows]


def sent(database: sqlite3.Connection, call_id: str) -> Json:
    """The call's request body as it was sent, its texts put back (scrubbed, pictures as their
    fingerprints)."""
    (request,) = database.execute(
        "SELECT request FROM trace_calls WHERE id = ?", (call_id,)
    ).fetchone()
    return _restored(database, json.loads(request))


def _call(row: tuple[Any, ...]) -> Call:
    (call_id, run_id, kind, message_id, model, status, started, first, ended_at, output) = row[:10]
    answered = json.loads(output)
    return Call(
        call_id,
        run_id,
        kind,
        message_id,
        model,
        status,
        started,
        first,
        ended_at,
        Output(
            answered.get("text", ""),
            [
                (call.call_id, call.name, _parsed(call.arguments))
                for call in stored_tool_calls(answered)
            ],
            answered.get("reasoning_items", 0),
            answered.get("reasoning", []),
            answered.get("reasoning_unavailable", False),
        ),
        Usage(*row[10:16]),
        error_status=row[16],
        error_code=row[17],
        error_message=row[18],
        runs_own=bool(row[19]),
        redirected=bool(row[20]),
    )


def _parsed(arguments: str) -> Any:
    try:
        return json.loads(arguments)
    except json.JSONDecodeError:
        return arguments


def _restored(database: sqlite3.Connection, kept: Json) -> Json:
    body = dict(kept)
    if isinstance(kept.get("instructions"), dict):
        body["instructions"] = trace_texts.text_of(database, kept["instructions"][_REF])
    for key in ("input", "messages", "contents"):
        if isinstance(kept.get(key), list):
            body[key] = [
                json.loads(trace_texts.text_of(database, str(cast(Json, ref)[_REF])))
                if isinstance(ref, dict) and _REF in ref
                else ref
                for ref in kept[key]
            ]
    if isinstance(kept.get("tools"), dict):
        body["tools"] = json.loads(trace_texts.text_of(database, kept["tools"][_REF]))
    return body


FORGETTING = (
    Step(
        "Traces",
        Phase.AFTER_EVERY_RUN,
        lambda forgetting: forget_all(
            forgetting.database, profile=forgetting.profile, now=forgetting.now
        ),
    ),
)
