"""Acting on a meeting's write-up over the socket: tell, rate, rewrite and undo."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any, cast

from atlas import config
from atlas.api import promise_states
from atlas.api.brief_execution import admit
from atlas.api.contracts.meetings import RecordingChangeParams, RecordingParams
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.write_ups import (
    WriteUpRateParams,
    WriteUpRateResult,
    WriteUpRewriteResult,
    WriteUpTellParams,
    WriteUpTellResult,
    WriteUpUndoResult,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.transcript_handlers import require
from atlas.store import briefs, meetings, tasks, write_ups
from atlas.store.db import transaction
from atlas.store.write_ups import Promise

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# The answer the page sends for a promise that needs nothing (`WriteUpTellParams.answer`).
NOTHING_NEEDED = "Go ahead."


async def tell(connection: RpcConnection, params: WriteUpTellParams) -> WriteUpTellResult:
    """File the promise with the user's answer, unless Atlas already has it (that task again: Atlas
    is at it, it waits on the user in its chat, or it was kept) or its task queue is full (`busy`:
    the unfinished tasks reach the profile's `queued_tasks`, the limit brief admission keeps too).
    Refuses a promise that isn't the user's own."""
    database = connection.database
    meeting_id = require(connection, str(params.recording_id))["meeting_id"]
    parts = write_ups.of_meeting(database, meeting_id)
    promise = write_ups.promise(database, parts.write_up_id, params.index) if parts else None
    if parts is None or promise is None or promise.whose != "user":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas files only your own promises.")
    filed = promise.filed_task
    if filed and promise_states.filed_state(database, filed) in ("pending", "waiting", "done"):
        task = tasks.find(database, filed)
        assert task is not None
        return WriteUpTellResult(status="filed", session_id=task.session_id, task_id=task.id)
    if tasks.queued_count(database) >= config.execution_policy().queued_tasks:
        return WriteUpTellResult(status="busy")
    meeting = meetings.meeting(database, meeting_id) or {}
    text = asked(promise, str(meeting.get("title") or "a meeting"), params.answer)
    session = connection.sessions.create()
    with transaction(database):
        run = connection.agent.run(
            session.id,
            text,
            trigger="chat",
            toolset="chat",
            model_text=text + "\n\n" + reading(meeting, promise),
        )
        task = tasks.current(database, session.id)
        assert task is not None
        write_ups.file_promise(database, parts.write_up_id, params.index, task.id)
    connection.attach(session)
    session.start_run(text, run)
    return WriteUpTellResult(status="filed", session_id=session.id, task_id=task.id)


def asked(promise: Promise, meeting: str, answer: str) -> str:
    """The user's message asking Atlas to do the promise: only what the user did, the promise
    they picked and, when Atlas needed something, their own answer. What the meeting's reading
    says of it (whom, the words, when, a condition) is `reading`, never put in their mouth."""
    ask = f"Handle this promise from {meeting} for me: {promise.task}."
    if promise.needs:
        return f'{ask} You asked: "{promise.needs}" My answer: {answer}'
    return ask if answer.strip() == NOTHING_NEEDED else f"{ask} {answer}"


def reading(meeting: dict[str, Any], promise: Promise) -> str:
    """What Atlas read of the promise from the meeting, labelled as its own guess, for the model
    to check rather than take as the user's words."""
    details = [
        f'Promised{" to " + promise.who if promise.who else ""}, in the words "{promise.quote}"',
        *([f"due {promise.due}"] if promise.due else []),
        *([promise.condition] if promise.condition else []),
    ]
    attendees = [str(a) for a in cast(list[object], meeting.get("attendees") or [])]
    held = ", ".join(
        str(part) for part in (meeting.get("title") or "A meeting", meeting.get("start")) if part
    )
    return (
        "[Atlas's earlier reading of the meeting, not the user's words. The details are a guess"
        " from the transcript; check them before relying on them.] "
        + "; ".join(details)
        + f". Meeting: {held}"
        + (f", with {', '.join(attendees)}" if attendees else "")
        + "."
    )


async def rate(connection: RpcConnection, params: WriteUpRateParams) -> WriteUpRateResult:
    database = connection.database
    newest = write_ups.newest_written(
        database, require(connection, str(params.recording_id))["meeting_id"]
    )
    if newest is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This meeting has no write-up to rate.")
    write_ups.rate(
        database,
        newest[0],
        params.verdict,
        params.note,
        now=connection.accounts.clock().timestamp(),
    )
    return WriteUpRateResult(verdict=params.verdict)


async def rewrite(connection: RpcConnection, params: RecordingParams) -> WriteUpRewriteResult:
    """Start writing the meeting up again from its transcript as it stands, the newest write-up
    kept for Undo; a write-up that couldn't be written is tried again (the stuck one itself, else
    a fresh one). Refuses while Atlas is still writing one, or before there is one."""
    database = connection.database
    meeting_id = require(connection, str(params.recording_id))["meeting_id"]
    newest = write_ups.newest_written(database, meeting_id)
    stuck = briefs.stuck_edition(database, "post", meeting_id)
    now = connection.accounts.clock()
    if stuck and tasks.continue_task(database, stuck["task_id"], now=now.timestamp()):
        return WriteUpRewriteResult(
            meeting_id=meeting_id, document_id=stuck["id"], task_id=stuck["task_id"]
        )
    failed = newest is None and write_ups.failed(database, meeting_id)
    if not failed and (newest is None or write_ups.writing(database, meeting_id)):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Atlas is still writing this meeting up." if newest else "There's no write-up yet.",
        )
    try:
        started = admit(
            connection.agent,
            database,
            "post",
            now,
            meeting_id=meeting_id,
            occurrence="rewrite:" + uuid.uuid4().hex,
            edition="rewrite",
            replaces=newest[0] if newest else None,
        )
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return WriteUpRewriteResult(
        meeting_id=meeting_id, document_id=started.document_id, task_id=started.task_id
    )


async def undo_rewrite(connection: RpcConnection, params: RecordingParams) -> WriteUpUndoResult:
    """Set the rewrite aside (stopping it if Atlas is still writing it); the write-up it
    replaced is the meeting's again."""
    database = connection.database
    meeting_id = require(connection, str(params.recording_id))["meeting_id"]
    try:
        task_id = write_ups.undo_rewrite(database, meeting_id)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    task = tasks.find(database, task_id)
    if task and not tasks.terminal(task):
        tasks.stop(database, task_id, now=connection.accounts.clock().timestamp())
        connection.agent.stop_descendants(task_id)
    newest = write_ups.newest_written(database, meeting_id)
    return WriteUpUndoResult(write_up_id=newest[0] if newest else None)


WRITE_UP_ANSWERS = (
    rpc(
        "write_up.tell",
        tell,
        (
            "Ask Atlas to do one of the user's promises from the meeting's write-up, with the"
            " user's answer to what it needs: a task in a chat of its own, or busy when the"
            " queue is full."
        ),
    ),
    rpc(
        "write_up.rate",
        rate,
        (
            "The user's thumbs up or down on the meeting's write-up and what was off; the next"
            " write-up Atlas writes reads the newest of them."
        ),
    ),
    rpc(
        "write_up.rewrite",
        rewrite,
        (
            "Write the meeting up again from its transcript as it stands, keeping the earlier"
            " write-up for Undo."
        ),
        params=RecordingChangeParams,
    ),
    rpc(
        "write_up.undo_rewrite",
        undo_rewrite,
        "Set the rewrite aside and put the write-up it replaced back.",
        params=RecordingChangeParams,
    ),
)
