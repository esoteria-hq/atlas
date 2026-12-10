"""Teach a task: record the task's cloud computer screen, then Stop recording,
or the recording reaching its ten minutes, has Atlas learn the task from the video in the chat,
or Discard recording deletes it (`docs/specs/2026-11-03-teach-a-task.md`)."""

import sqlite3
from typing import Any, Protocol

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.teaching import (
    TeachingChangeParams,
    TeachingListParams,
    TeachingListResult,
    TeachingParams,
    TeachingStartParams,
    TeachingView,
)
from atlas.api.live_sessions import LiveSession, LiveSessions
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.teaching_processor import LIVE_STATES, TeachingProcessor
from atlas.harness.agent import Agent
from atlas.integrations.cloud_computer import Asker, CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.store import demonstrations, tasks
from atlas.store.lifecycles import TASKS


class TeachingAccounts(Protocol):
    @property
    def teaching(self) -> TeachingProcessor | None: ...


class Connection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> TeachingAccounts: ...
    @property
    def agent(self) -> Agent: ...
    @property
    def sessions(self) -> LiveSessions: ...
    def attach(self, session: LiveSession) -> None: ...


def _processor(connection: Connection) -> TeachingProcessor:
    processor = connection.accounts.teaching
    if processor is None:
        raise RpcError(RpcErrorCode.UNAVAILABLE, "Teaching is unavailable.")
    return processor


def _row(connection: Connection, identity: str) -> dict[str, Any]:
    row = demonstrations.find(connection.database, identity)
    if row is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "No such demonstration.")
    return row


def _view(row: dict[str, Any]) -> TeachingView:
    return TeachingView(
        id=row["id"],
        session_id=row["session_id"],
        goal=row["goal"],
        state=row["state"] if row["state"] in LIVE_STATES else "cancelled",
        started_at=row["started_at"],
        deadline=row["deadline"],
        detail=row["detail"],
        partial=bool(row["partial"]),
    )


async def start(connection: Connection, params: TeachingStartParams) -> TeachingView:
    """Starts recording the task's screen, once per id; the task must be idle."""
    task = tasks.current(connection.database, params.session_id)
    if task is None:
        raise RpcError(
            RpcErrorCode.SESSION_NOT_FOUND, "Open a task's cloud computer before teaching."
        )
    processor = _processor(connection)
    async with processor.lock(params.id):
        if previous := demonstrations.find(connection.database, params.id):
            if previous["session_id"] != params.session_id or previous["goal"] != params.goal:
                raise RpcError(
                    RpcErrorCode.INVALID_PARAMS, "This demonstration belongs to different work."
                )
            return _view(previous)
        if task.status not in TASKS.group("ran_to_an_end"):
            raise RpcError(RpcErrorCode.SESSION_BUSY, "Finish the current task before teaching.")
        computer = whole_cloud_computer(processor.computer)
        if computer is None:
            raise RpcError(RpcErrorCode.UNAVAILABLE, "This profile has no cloud computer.")
        if any(
            r["state"] == "recording" and r["task_id"] == task.id
            for r in demonstrations.listing(connection.database)
        ):
            raise RpcError(RpcErrorCode.SESSION_BUSY, "This computer already has a demonstration.")
        now = processor.clock().timestamp()
        demonstrations.create(
            connection.database,
            id=params.id,
            session_id=params.session_id,
            task_id=task.id,
            epoch=task.epoch,
            goal=params.goal,
            state="recording",
            started_at=now,
            deadline=now + 600,
        )
        try:
            await computer.claim_task(Asker(task.session_id, task.trigger, task.id, task.epoch))
            await computer.recordings.teaching(
                "start", task.id, task.epoch, {"id": params.id}, session_id=task.session_id
            )
        except CloudComputerError as error:
            demonstrations.change(
                connection.database,
                params.id,
                states=("recording",),
                state="failed",
                detail=str(error),
            )
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
        admitted = processor.clock().timestamp()
        demonstrations.change(
            connection.database,
            params.id,
            states=("recording",),
            started_at=admitted,
            deadline=admitted + 600,
        )
        return _view(_row(connection, params.id))


async def get(connection: Connection, params: TeachingParams) -> TeachingView:
    """Refresh retained state without waking or resuming a recording; a finished one whose chat
    is free starts Atlas learning, as the background loop would."""
    processor = _processor(connection)
    _row(connection, params.id)
    await processor.refresh(params.id)
    return _view(_row(connection, params.id))


async def listing(connection: Connection, params: TeachingListParams) -> TeachingListResult:
    """A session's demonstrations survive leaving the Screen and reconnecting the desktop."""
    return TeachingListResult(
        demonstrations=[
            _view(row) for row in demonstrations.listing(connection.database, params.session_id)
        ]
    )


async def finish(connection: Connection, params: TeachingParams) -> TeachingView:
    """Stop recording: the recording is published on the cloud computer, then the chat gets the
    user's message LEARN once and Atlas's turn starts there with the recording's folder for the
    model alone (under the message). An empty recording fails with no message; with the chat
    still working it waits, `captured`, and starts as soon as the chat is free
    (`TeachingProcessor.learn`)."""
    processor = _processor(connection)
    async with processor.lock(params.id):
        row = _row(connection, params.id)
        if row["state"] not in {"recording", "captured"}:
            return _view(row)
        try:
            chat = await processor.learn(row)
        except CloudComputerError as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
        if chat is not None:
            connection.attach(chat)
        return _view(_row(connection, params.id))


async def cancel(connection: Connection, params: TeachingParams) -> TeachingView:
    """Discard recording: the recording is deleted on the cloud computer; a deletion that fails
    is retried. One Atlas is learning from stays until that turn ends, however it ends."""
    processor = _processor(connection)
    async with processor.lock(params.id):
        row = _row(connection, params.id)
        if row["state"] == "learning" and not processor.learning_ended(row):
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS, "Atlas is already learning from this recording."
            )
        await processor.discard(row)
        return _view(_row(connection, params.id))


TEACHING_ANSWERS = (
    rpc("teaching.start", start, "Start an explicit cloud demonstration."),
    rpc("teaching.get", get, "Read a retained demonstration."),
    rpc("teaching.list", listing, "List retained demonstrations."),
    rpc(
        "teaching.finish",
        finish,
        ("Stop recording: Atlas learns the task from the video in the demonstration's chat."),
        params=TeachingChangeParams,
    ),
    rpc(
        "teaching.cancel",
        cancel,
        "Discard recording: the video is deleted.",
        params=TeachingChangeParams,
    ),
)
