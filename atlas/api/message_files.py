"""The files the rep sends with a chat message over the socket (`message_file.*`), and what a
message carrying them tells the model: their names, kinds and `message_file_id`s, which every
tool that takes a file takes, the pictures themselves for that message's run (as the model takes
them, `atlas.pictures`), and `ReadMessageFile` and `CopyToCloudComputer` for anything
later. The side pane reads one's bytes back here (`message_file.read`), its words and sheets in
file_reads.py."""

import asyncio
import base64
import binascii
import sqlite3
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol

from atlas import pictures
from atlas.api.contracts.message_files import (
    MessageFileFinishParams,
    MessageFileFinishResult,
    MessageFileReadParams,
    MessageFileReadResult,
    MessageFileReceivedParams,
    MessageFileRemoveParams,
    MessageFileRemoveResult,
    MessageFileStartParams,
    MessageFileStartResult,
    MessageFileView,
    MessageFileWriteParams,
    MessageFileWriteResult,
)
from atlas.api.contracts.registry_chat import (
    MESSAGE_FILE_FINISH,
    MESSAGE_FILE_READ,
    MESSAGE_FILE_RECEIVED,
    MESSAGE_FILE_REMOVE,
    MESSAGE_FILE_START,
    MESSAGE_FILE_WRITE,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.stored_sessions import HistoryCorrection, HistoryMessage
from atlas.api.live_sessions import LiveSessions
from atlas.api.method_answers import answered_by
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.pictures import Picture
from atlas.store import message_files, task_inputs
from atlas.store import sessions as stored_sessions
from atlas.store.db import transaction
from atlas.tools.message_files import cant_read, reads_itself


class FilesConnection(Connection, Protocol):
    @property
    def sessions(self) -> LiveSessions: ...


@dataclass(frozen=True)
class FilesOnMessage:
    """What a message's files add to it: words for the model and the pictures for its run."""

    ids: tuple[str, ...]
    note: str
    pictures: tuple[Picture, ...]

    def model_text(self, told: str | None, text: str) -> str | None:
        """What the model reads of the message, when it differs from the rep's words. `told` is
        what it reads in place of the words before any files (the on-screen record, the engine's
        routine confirmation note), or None when that is the words alone."""
        return (told or text) + self.note if self.ids else told


NO_FILES = FilesOnMessage((), "", ())


@contextmanager
def _refusals() -> Generator[None]:
    """A file the store refuses, as the request's error, in the store's words."""
    try:
        yield
    except message_files.Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from refused


async def start(
    connection: FilesConnection, params: MessageFileStartParams
) -> MessageFileStartResult:
    with _refusals(), transaction(connection.database):
        question = (
            task_inputs.pending(connection.database, params.task_id, params.question_id)
            if params.task_id
            else None
        )
        if question and question.session_id != params.session_id:
            raise message_files.Refused("This input belongs to another task session.")
        stored = stored_sessions.find_session(connection.database, params.session_id)
        if question is None and stored and stored.source != "chat":
            raise message_files.Refused("Upload this input through its current card question.")
        if question is None and connection.sessions.get(params.session_id) is None:
            raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, "No open chat session for that upload.")
        file = message_files.start(
            connection.database,
            params.session_id,
            params.name,
            params.media_type,
            params.size,
            now=connection.accounts.clock().timestamp(),
        )
        if question:
            task_inputs.bind(connection.database, file.id, question)
    return MessageFileStartResult(file_id=file.id)


async def write(
    connection: FilesConnection, params: MessageFileWriteParams
) -> MessageFileWriteResult:
    try:
        data = base64.b64decode(params.data, validate=True)
    except binascii.Error as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That chunk isn't base64.") from error
    with _refusals():
        task_inputs.check_file(connection.database, params.file_id)
        received = message_files.write(connection.database, params.file_id, params.offset, data)
    return MessageFileWriteResult(received=received)


async def received(
    connection: FilesConnection, params: MessageFileReceivedParams
) -> MessageFileWriteResult:
    with _refusals():
        task_inputs.check_file(connection.database, params.file_id)
        arrived = message_files.received(connection.database, params.file_id)
    return MessageFileWriteResult(received=arrived)


async def finish(
    connection: FilesConnection, params: MessageFileFinishParams
) -> MessageFileFinishResult:
    with _refusals():
        task_inputs.check_file(connection.database, params.file_id)
        # A 500 MB video is hashed off the event loop; the database stays on it.
        on_disk = await asyncio.to_thread(message_files.arrived, params.file_id)
        file = message_files.finish(connection.database, params.file_id, params.sha256, on_disk)
    return MessageFileFinishResult(file=MessageFileView.model_validate(file))


async def remove(
    connection: FilesConnection, params: MessageFileRemoveParams
) -> MessageFileRemoveResult:
    with _refusals(), transaction(connection.database):
        removed = task_inputs.unbind(
            connection.database, params.task_id, params.question_id, params.file_id
        )
    return MessageFileRemoveResult(removed=removed)


# The most one read gives back, as a chunk sent the other way.
_CHUNK = 1024 * 1024


def sent_in(
    database: sqlite3.Connection, session_id: str, file_id: str
) -> message_files.MessageFile:
    """A file the rep sent in that session, wholly arrived: with a message, or with an answer to
    the question of the session's task (`task_inputs`). Raises RpcError for any other."""
    file = message_files.in_session(database, session_id, file_id)
    if file is None or file.digest is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That file wasn't sent in this chat.")
    return file


async def read(connection: FilesConnection, params: MessageFileReadParams) -> MessageFileReadResult:
    """A chunk of a file the rep sent in that chat, for the chat to show it (a 200 MB recording
    is read a chunk at a time, never whole)."""
    file = sent_in(connection.database, params.session_id, params.file_id)
    assert file.digest is not None
    chunk = await asyncio.to_thread(message_files.read, file, params.offset, _CHUNK)
    following = params.offset + len(chunk)
    return MessageFileReadResult(
        data=base64.b64encode(chunk).decode(),
        next_offset=following,
        eof=following >= file.size,
        digest=file.digest,
    )


async def carried(
    connection: FilesConnection, session_id: str, file_ids: Sequence[str]
) -> FilesOnMessage:
    """What the files named add to the rep's message, its pictures as the model takes them (the
    rep's files stay as sent). Raises RpcError when one can't go, a picture Atlas can't open
    included."""
    if not file_ids:
        return NO_FILES
    with _refusals():
        files = message_files.for_message(connection.database, session_id, file_ids)
    shown = tuple([await _for_model(file) for file in files if file.is_picture])
    listed = "; ".join(
        f"{f.name} ({f.kind}, {_size(f.size)}, message_file_id {f.id})" for f in files
    )
    computer = cloud_computer_configured()
    code = "; CopyToCloudComputer puts it where code runs" if computer else ""
    unread = " ".join(
        cant_read(f.name, cloud_computer=computer) for f in files if not reads_itself(f)
    )
    note = (
        f"\n\n[The user sent files with this message: {listed}. Pictures are shown with this "
        "message. Use each file by its message_file_id anywhere a file is taken, now or later in "
        "this chat: read it with ReadMessageFile, edit a copy, attach it, or save it to the "
        f"Mac or Drive{code}. The user's original never changes.{' ' + unread if unread else ''}]"
    )
    return FilesOnMessage(tuple(f.id for f in files), note, shown)


async def _for_model(file: message_files.MessageFile) -> Picture:
    """A picture the rep sent, as the model takes it. Raises RpcError when it can't be opened."""
    content = await asyncio.to_thread(message_files.content, file)
    try:
        return await pictures.prepared(content)
    except pictures.Unreadable as unreadable:
        message = f"Atlas can't open {file.name}: {unreadable}."
        raise RpcError(RpcErrorCode.INVALID_PARAMS, message) from unreadable


def with_files(connection: FilesConnection, shown: list[HistoryMessage]) -> list[HistoryMessage]:
    """The history with each of the rep's messages carrying the files sent with it."""
    ids = [m.id for m in shown if m.role == "rep"]
    ids.extend(p.message_id for m in shown for p in m.parts if isinstance(p, HistoryCorrection))
    sent = message_files.on_messages(connection.database, ids)
    files = {mid: [MessageFileView.model_validate(f) for f in fs] for mid, fs in sent.items()}
    return [
        m.model_copy(
            update={
                "files": files.get(m.id, m.files),
                "parts": [
                    p.model_copy(update={"files": files.get(p.message_id, [])})
                    if isinstance(p, HistoryCorrection)
                    else p
                    for p in m.parts
                ],
            }
        )
        for m in shown
    ]


def _size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    return f"{max(1, round(size / 1024))} KB"


def attach(connection: FilesConnection, files: FilesOnMessage, message_id: int) -> None:
    if files.ids:
        message_files.attach(connection.database, files.ids, message_id)


MESSAGE_FILE_ANSWERS = (
    answered_by(MESSAGE_FILE_START, start),
    answered_by(MESSAGE_FILE_WRITE, write),
    answered_by(MESSAGE_FILE_READ, read),
    answered_by(MESSAGE_FILE_REMOVE, remove),
    answered_by(MESSAGE_FILE_RECEIVED, received),
    answered_by(MESSAGE_FILE_FINISH, finish),
)
