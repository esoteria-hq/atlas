"""Secret request cards over the socket: `secret_request.list`, `.submit` and
`.dismiss`, and the `secret_request.card` event.

Submit carries the user's value on its own request, never in the chat's messages: it is saved at
once (`store.cloud_secrets`), for every later command of every task, and the chat carries on
told only that NAME is saved, as the user's answer. Dismiss carries it on as declined. The chat's
run resumes when nothing runs there; otherwise the answer is its task's next direction, as a
Secure Form's is (`api.secure_forms`)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import TYPE_CHECKING

from atlas.api import onepassword_broker
from atlas.api.contracts.cloud_secrets import (
    SecretRequest,
    SecretRequestListParams,
    SecretRequestListResult,
    SecretRequestParams,
    SecretRequestPayload,
    SecretRequestResult,
    SecretRequestSubmitParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.live_sessions import LiveSession
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.sign_in_answers import waiting_on
from atlas.api.task_admission import resume_answer
from atlas.harness.agent import Run
from atlas.store import cloud_secrets, secret_requests, task_directions, tasks
from atlas.store.cloud_secrets import SecretRefused
from atlas.store.db import transaction
from atlas.store.secret_requests import State
from atlas.store.sessions import Message, add_message
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    from atlas.api.task_methods import TaskConnection
    from atlas.api.ws import RpcConnection

_NO_LONGER = "This card no longer waits."


def view(request: secret_requests.SecretRequest) -> SecretRequest:
    return SecretRequest(
        id=request.id,
        session_id=request.session_id,
        tool_call_id=request.tool_call_id,
        name=request.name,
        label=request.label,
        description=request.description,
        state=request.state,
        asked_at=request.asked_at,
        settled_at=request.settled_at,
    )


def asked_by(database: sqlite3.Connection) -> Callable[[str, str], SecretRequest | None]:
    """The Secret request a tool call made, by session and call id, as live runs publish it."""

    def asked(session_id: str, call_id: str) -> SecretRequest | None:
        request = secret_requests.of_call(database, session_id, call_id)
        return view(request) if request else None

    return asked


async def list_requests(
    connection: RpcConnection, params: SecretRequestListParams
) -> SecretRequestListResult:
    return SecretRequestListResult(
        requests=[
            view(each)
            for each in secret_requests.of_session(connection.database, params.session_id)
        ]
    )


async def submit(
    connection: RpcConnection, params: SecretRequestSubmitParams
) -> SecretRequestResult:
    request, task = _waiting(connection, params.request_id)
    now = connection.accounts.clock().timestamp()
    told = (
        f"The user saved {request.name} ({request.label}). Every command on the cloud computer "
        f"now has it as ${request.name}; you never see its value. Carry on with the work, using "
        f"${request.name} in commands; never print, copy or send it."
    )
    session = connection.sessions.open(request.session_id)
    try:
        with transaction(connection.database):
            cloud_secrets.save(connection.database, request.name, params.value, now=now)
            settled = _settled(connection, request, "saved", now)
            run = _carry_on(connection, session, task, "Saved.", told, now)
    except SecretRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return _publish_answer(session, settled, "Saved.", run)


async def dismiss(connection: RpcConnection, params: SecretRequestParams) -> SecretRequestResult:
    request, task = _waiting(connection, params.request_id)
    now = connection.accounts.clock().timestamp()
    told = (
        f"The user dismissed the request for {request.name} ({request.label}): they declined. "
        "Don't ask for it again now; carry on with what can be done without it, or say what's "
        "left."
    )
    session = connection.sessions.open(request.session_id)
    with transaction(connection.database):
        settled = _settled(connection, request, "declined", now)
        run = _carry_on(connection, session, task, "Not now.", told, now)
    return _publish_answer(session, settled, "Not now.", run)


def _publish_answer(
    session: LiveSession, request: secret_requests.SecretRequest, shown: str, run: Run | None
) -> SecretRequestResult:
    result = view(request)
    session.publish(SecretRequestPayload(request=result))
    if run is not None:
        session.start_run(shown, run)
    return SecretRequestResult(request=result)


def end_waiting(
    connection: TaskConnection, session_id: str, *, task_ids: set[str] | None = None
) -> None:
    """The chat moved on or stopped: each Secret request still waiting there ends, published."""
    now = connection.accounts.clock().timestamp()
    for request in secret_requests.of_session(connection.database, session_id):
        if task_ids is not None and request.task_id not in task_ids:
            continue
        if request.state == "waiting" and secret_requests.settle(
            connection.database, request.id, "ended", now
        ):
            settled = secret_requests.find(connection.database, request.id)
            if settled is not None:
                connection.sessions.publish(session_id, SecretRequestPayload(request=view(settled)))
    onepassword_broker.end_waiting(connection, session_id, task_ids=task_ids)


def _waiting(
    connection: RpcConnection, request_id: str
) -> tuple[secret_requests.SecretRequest, tasks.Task]:
    request = secret_requests.find(connection.database, request_id)
    if request is None or request.state != "waiting":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    task = waiting_on(connection.database, request.task_id, request.tool_call_id)
    if task is None:
        settled = _settled(connection, request, "ended", connection.accounts.clock().timestamp())
        _publish_answer(connection.sessions.open(request.session_id), settled, "", None)
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    return request, task


def _settled(
    connection: RpcConnection, request: secret_requests.SecretRequest, state: State, now: float
) -> secret_requests.SecretRequest:
    if not secret_requests.settle(connection.database, request.id, state, now):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    settled = secret_requests.find(connection.database, request.id)
    assert settled is not None
    return settled


def _carry_on(
    connection: RpcConnection,
    session: LiveSession,
    task: tasks.Task,
    shown: str,
    told: str,
    now: float,
) -> Run | None:
    database = connection.database
    if task.parent_id is None and task.trigger == "chat" and not session.running:
        claimed = resume_answer(connection, session.id)
        if claimed is None:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
        return connection.agent.run(
            session.id,
            shown,
            trigger="chat",
            toolset=task.toolset,
            resume_task=claimed,
            answer_text=shown,
            model_text=told,
        )
    task_directions.add_authority(database, tasks.root(database, task).id, told, now=now)
    add_message(
        database,
        task.session_id,
        Message("user", shown, api_content=told),
        now=now,
        task_id=task.id,
    )
    tasks.continue_task(database, task.id, now=now)
    return None


SECRET_REQUEST_ANSWERS = (
    rpc(
        "secret_request.list",
        list_requests,
        (
            "The chat's Secret request cards, oldest first, each under the reply whose"
            " request_secret step asked: waiting, saved, declined or ended. Never a value."
        ),
    ),
    rpc(
        "secret_request.submit",
        submit,
        (
            "The secret the user pasted into a waiting card: saved for every later command and"
            " the chat carried on, told only its name. Never answered back or logged. Refused"
            " (invalid params) for a card no longer waiting or a name or size the cloud"
            " computer refuses."
        ),
    ),
    rpc(
        "secret_request.dismiss",
        dismiss,
        (
            "The user's Dismiss on a waiting Secret request card: declined, and the chat"
            " carries on without it. Refused (invalid params) for a card no longer waiting."
        ),
    ),
)
