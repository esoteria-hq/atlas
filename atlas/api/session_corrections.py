"""Admit user direction into an active run."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from atlas.api import chat_approvals, message_files
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.sessions import PromptSubmitResult
from atlas.api.live_sessions import LiveSession
from atlas.api.rpc_errors import RpcError
from atlas.harness.control import Correction, CorrectionRefused
from atlas.store import sent_messages, task_directions, tasks
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def hand_over(
    connection: RpcConnection,
    session: LiveSession,
    text: str,
    told: str | None,
    files: message_files.FilesOnMessage,
    *,
    client_message_id: str | None = None,
) -> Correction:
    """Hand the run going the user's message, its files prepared (`message_files.carried`):
    named to the model, pictures shown with it, attached as the run stores it. `told` is what the
    model reads of it, when that isn't the words alone. Called holding `session.arriving`, so
    messages reach the run in the order their submits came. Raises CorrectionRefused when the
    run is stopping."""

    def stored(message_id: int) -> None:
        # Called by the run as it stores the message, in that transaction.
        message_files.attach(connection, files, message_id)
        if client_message_id is not None:
            sent = (session.id, client_message_id)
            sent_messages.record(connection.database, *sent, message_id, correction.status)

    correction = session.correct(
        text, files.model_text(told, text), pictures=files.pictures, on_recorded=stored
    )
    chat_approvals.cancel_waiting(connection.accounts.desk, connection.database, session.id)
    return correction


async def taken(
    connection: RpcConnection,
    session: LiveSession,
    correction: Correction,
    text: str,
    *,
    client_message_id: str | None = None,
    input_kind: task_directions.InputKind = "typed",
) -> PromptSubmitResult:
    """Answered once the run has stored the message handed over, which the loop lets happen
    before the run's next event. Sent under `client_message_id`, it stays being taken in
    (`sent_once.Landing`) until the run takes or refuses it, even when this submit's client
    leaves first."""
    if client_message_id is not None:
        connection.sessions.landing.hold((session.id, client_message_id), correction.taken)
    with transaction(connection.database):
        if task := tasks.current(connection.database, session.id):
            now = connection.accounts.clock().timestamp()
            task_directions.add_authority(
                connection.database, task.id, text, now=now, input_kind=input_kind
            )
            connection.accounts.desk.recheck_task(task.id)
    try:
        # Shielded: a client that leaves stops waiting, but the run still takes or refuses it.
        message_id = await asyncio.shield(correction.taken)
    except CorrectionRefused as refused:
        raise RpcError(RpcErrorCode.SESSION_BUSY, str(refused)) from refused
    connection.attach(session)
    return PromptSubmitResult(status=correction.status, message_id=message_id)
