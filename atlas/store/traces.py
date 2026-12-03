"""Traces: each model call exactly as sent and what came back, under the run it served.

A request is kept as the body the SDK sent, its instructions, each input item and the tools as
fingerprints of texts stored once, scrubbed of secrets first (nothing else is masked). A
picture's data becomes its media type, size and fingerprint: pictures are never stored. Writing
a Trace never fails a call: a write that fails is logged and the call goes on.
"""

import hashlib
import json
import logging
import re
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, cast

from atlas.store import runs, trace_outbox, trace_texts, traced_call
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
    """What a call answered: its text and function calls, how many reasoning items came with
    them and the summaries of that reasoning. A function call's arguments are the model's text as
    written, read back parsed when they are JSON."""

    text: str = ""
    tool_calls: list[tuple[str, str, Any]] = field(default_factory=list[tuple[str, str, Any]])
    reasoning_items: int = 0
    # What the model thought: the summaries of its reasoning OpenAI streamed, or the reasoning
    # text DeepSeek streams; none were asked for, or OpenAI refused them for the process
    # (`reasoning_unavailable`).
    reasoning: list[str] = field(default_factory=list[str])
    reasoning_unavailable: bool = False


@dataclass(frozen=True)
class Call:
    """One traced model call. `kind` is None until its caller records its usage; `status` is
    `going` while it streams, `cut` when a Stop or a correction cut it short, or the engine died
    during it (`settle_interrupted`, with no `ended_at`)."""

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
    """A call being traced, for `ended`."""

    database: sqlite3.Connection
    id: str


def begin(
    database: sqlite3.Connection | None,
    body: Json,
    *,
    model: str,
    now: float,
    coding_job_id: str | None = None,
) -> Begun | None:
    """Record a call about to be sent with `body` (the SDK's keyword arguments) under the run the
    code is in, else the job run, else none (a side call the API makes for the user, such as
    reading a Compose press, or a coding job's through the model relay, which names
    `coding_job_id`); with none of them and no `database`, nothing is recorded (None)."""
    running, in_job = runs.current.get(), runs.job.get()
    database = running.database if running else in_job.database if in_job else database
    if database is None:
        return None
    call_id = uuid.uuid4().hex
    try:
        with transaction(database):
            request, named = _kept(database, body)
            database.execute(
                "INSERT INTO trace_calls (id, run_id, job_run_id, model, request, status,"
                " started_at, coding_job_id) VALUES (?, ?, ?, ?, ?, 'going', ?, ?)",
                (
                    call_id,
                    running.id if running else None,
                    in_job.job_run_id if in_job and not running else None,
                    model,
                    json.dumps(request),
                    now,
                    coding_job_id,
                ),
            )
            database.executemany(
                "INSERT OR IGNORE INTO trace_call_texts (call_id, fingerprint) VALUES (?, ?)",
                [(call_id, fingerprint) for fingerprint in named],
            )
    except sqlite3.Error:
        logger.exception("Could not trace a %s call", model)
        return None
    traced_call.last.set(call_id)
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
    answered = {
        "text": trace_texts.scrubbed(output.text),
        "tool_calls": [
            [call_id, name, trace_texts.scrubbed(str(arguments))]
            for call_id, name, arguments in output.tool_calls
        ],
        "reasoning_items": output.reasoning_items,
        "reasoning": [trace_texts.scrubbed(thought) for thought in output.reasoning],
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
                    "error_message": error_message and trace_texts.scrubbed(error_message),
                    **asdict(usage),
                },
            )
    except sqlite3.Error:
        logger.exception("Could not finish tracing call %s", begun.id)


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
                    trace_texts.scrubbed(arguments),
                    trace_texts.scrubbed(output),
                    ok,
                    ok and _failed_inside(output),
                    trace_texts.scrubbed(summary),
                    started_at,
                    now,
                    ends_run,
                ),
            )
    except sqlite3.Error:
        logger.exception("Could not trace tool call %s", call_id)
    if (kind := _failure_kind(output, ok)) is not None:
        _log_failure(database, running.id, name, kind)


def _log_failure(database: sqlite3.Connection, run_id: str, name: str, kind: str) -> None:
    """Name a failed tool call in the engine log as the run's `tool_failure` mark counts it: the
    tool, the error's kind and the run's, never its arguments or words, which may be the user's.
    Like writing the Trace, it never fails the call: a run it can't read is `unknown`."""
    try:
        row = database.execute("SELECT toolset,trigger FROM runs WHERE id=?", (run_id,)).fetchone()
    except sqlite3.Error:
        row = None
    toolset, trigger = row if row else ("unknown", "unknown")
    logger.warning("tool %s failed (%s) in a %s run started by %s", name, kind, toolset, trigger)


# The registry's words for a tool that raised (`registry.dispatch`): only the exception's type is
# logged, never its message.
_RAISED = re.compile(r"Tool execution failed: (\w+):")


def _failure_kind(output: str, ok: bool) -> str | None:
    """What kind of failure a call's result is, in words that carry none of its content: the
    category the tool gave it, the exception the tool raised, or how it said it failed; None when
    it didn't fail."""
    if ok and not _failed_inside(output):
        return None
    if not ok:
        try:
            said: object = json.loads(output)
        except json.JSONDecodeError:
            return "failed"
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
    return "failed in its result"


# A card's press, carried out outside any run, kept as a tool call of the run that proposed the card
# (`api.card_press_traces`): `card:<card id>:<when it was decided>`, one per execution.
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
                trace_texts.scrubbed(arguments),
                trace_texts.scrubbed(json.dumps({**json.loads(output), "final": final})),
                ok,
                trace_texts.scrubbed(summary),
                started_at,
                now,
            ),
        )
    # Logged once, when final, and only when it ran: a proposal turned down or expired didn't fail
    # (`never_ran`), as the run's `tool_failure` mark counts it.
    if final and not ok and json.loads(output).get("ran") is not False:
        _log_failure(database, run_id, name, _failure_kind(output, ok) or "failed")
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
    """Whether a result says it failed: an `error`, `ok` or `success` false, or a failed status."""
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
    " error_status, error_code, error_message"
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
    """Delete every text no traced call or run's start names any more (its runs went with their
    session); with `among`, only those of these fingerprints, so a session's delete reads only
    the texts its own runs named (`texts_of_runs`), never the whole table."""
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
    """How much the profile's Traces hold: runs, model and tool calls, and the bytes of their
    texts, requests, outputs and tool results."""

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
    """About how many characters the run's whole Trace takes written out as JSON: each call's
    request with its texts put back, its answer, and each tool call. Summed from the lengths the
    store keeps, so a Trace can be sized in a millisecond before it is read."""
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


def drop_job_calls_before(database: sqlite3.Connection, before: float) -> None:
    """Delete the model calls job runs and side calls (a coding job's among them) made before
    `before` (Unix seconds): having no session, they last 90 days, as their copies in Langfuse
    do."""
    with transaction(database):
        changed = database.execute(
            "DELETE FROM trace_calls WHERE run_id IS NULL AND started_at < ?", (before,)
        ).rowcount
    if changed:
        drop_unused_texts(database)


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
    queue their traces' deletion from Langfuse. A coding job's calls go with the chat that launched
    it, as a run's Trace goes with its session; an export of them in flight finds its calls gone
    and deletes its trace (`trace_outbox.after_side_export`)."""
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
    """A job run that made model calls: when it started, and how many and what they cost."""

    job_run_id: int
    job_id: str
    started_at: float
    calls: int
    cost_usd: float


def side_calls(
    database: sqlite3.Connection, *, limit: int = 50, call_id: str | None = None
) -> list[Call]:
    """The newest model calls made outside any run or job (a side call the API makes for the
    user, such as reading a meeting's write-up into parts), newest first; with `call_id`, that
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
                (call, name, _parsed(arguments))
                for call, name, arguments in answered.get("tool_calls", [])
            ],
            answered.get("reasoning_items", 0),
            answered.get("reasoning", []),
            answered.get("reasoning_unavailable", False),
        ),
        Usage(*row[10:16]),
        *row[16:],
    )


def _parsed(arguments: str) -> Any:
    try:
        return json.loads(arguments)
    except json.JSONDecodeError:
        return arguments


def _kept(database: sqlite3.Connection, body: Json) -> tuple[Json, set[str]]:
    """`body` with its instructions, input items and tools stored as texts and named by them, and
    the fingerprints it names."""
    keep = trace_texts.Keeper(database)
    kept = dict(body)
    if isinstance(body.get("instructions"), str):
        kept["instructions"] = keep.text(body["instructions"])
    if isinstance(body.get("input"), list):
        kept["input"] = [keep.item(item) for item in body["input"]]
    if body.get("tools"):
        kept["tools"] = keep.text(
            json.dumps(body["tools"], ensure_ascii=False),
            scrub=False,
            prepare=lambda: json.dumps(
                _scrubbed_schema(body["tools"], trace_texts.secrets()), ensure_ascii=False
            ),
        )
    return kept, keep.named


def _restored(database: sqlite3.Connection, kept: Json) -> Json:
    body = dict(kept)
    if isinstance(kept.get("instructions"), dict):
        body["instructions"] = trace_texts.text_of(database, kept["instructions"][_REF])
    if isinstance(kept.get("input"), list):
        body["input"] = [
            json.loads(trace_texts.text_of(database, ref[_REF])) for ref in kept["input"]
        ]
    if isinstance(kept.get("tools"), dict):
        body["tools"] = json.loads(trace_texts.text_of(database, kept["tools"][_REF]))
    return body


def _scrubbed_schema(value: Any, known: list[str]) -> Any:
    """Scrub schema text without mistaking a field named password for a password's value; `known`
    is the key file's secrets, read once for the whole schema."""
    if isinstance(value, str):
        return trace_texts.scrubbed(value, known)
    if isinstance(value, dict):
        return {key: _scrubbed_schema(part, known) for key, part in cast(Json, value).items()}
    if isinstance(value, list):
        return [_scrubbed_schema(part, known) for part in cast(list[Any], value)]
    return value


FORGETTING = (
    Step(
        "Traces",
        Phase.AFTER_EVERY_RUN,
        lambda forgetting: forget_all(
            forgetting.database, profile=forgetting.profile, now=forgetting.now
        ),
    ),
)
