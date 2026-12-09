"""WebSocket /ws: JSON-RPC 2.0 methods dispatched from a table, and session events pushed back."""

import asyncio
import contextlib
import json
import sqlite3
from dataclasses import dataclass, field

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError
from starlette.datastructures import URL

from atlas import sign_in_return
from atlas.api import (
    card_attention,
    coding_job_cards,
    coding_job_stops,
    executions,
    mac_shell_stops,
    message_files,
    request_keys,
    secure_forms,
    sent_once,
    session_corrections,
)
from atlas.api.admin_links import AdminLinks
from atlas.api.approval_cards import ApprovalDesk
from atlas.api.area_handlers import AREA_ANSWERS
from atlas.api.auth import accept_with_bearer
from atlas.api.background_loops import BackgroundLoops
from atlas.api.canvas_selections import as_selected
from atlas.api.card_decisions import decide as _approval_decide
from atlas.api.card_decisions import decide_all as _approval_decide_all
from atlas.api.card_decisions import status as _approval_decision_status
from atlas.api.card_lists import cards_waiting
from atlas.api.connection_keys import SettingRefused, add_key, update_settings
from atlas.api.connections import (
    NoSuchConnection,
    OnlyGoogleForgets,
    connection_list,
    remove_connection,
)
from atlas.api.connectors import connector_list
from atlas.api.contracts.approval_email import (
    ApprovalOriginalParams,
    ApprovalOriginalResult,
    ApprovalThreadParams,
    ApprovalThreadResult,
    CardFileReadParams,
    CardFileReadResult,
)
from atlas.api.contracts.approvals import (
    ApprovalListParams,
    ApprovalListResult,
    ApprovalPictureParams,
    ApprovalPictureResult,
)
from atlas.api.contracts.connection import PingParams, PingResult
from atlas.api.contracts.connections import (
    ConnectionAddKeyParams,
    ConnectionAddKeyResult,
    ConnectionListParams,
    ConnectionListResult,
    ConnectionRemoveParams,
    ConnectionRemoveResult,
    ConnectionStartParams,
    ConnectionStartResult,
    ConnectionUpdateParams,
    ConnectionUpdateResult,
)
from atlas.api.contracts.connectors import ConnectorListParams, ConnectorListResult
from atlas.api.contracts.registry import METHODS
from atlas.api.contracts.registry_approvals import (
    APPROVAL_CARD_FILE,
    APPROVAL_DECIDE,
    APPROVAL_DECIDE_ALL,
    APPROVAL_DECISION_STATUS,
    APPROVAL_LIST,
    APPROVAL_ORIGINAL,
    APPROVAL_PICTURE,
    APPROVAL_THREAD,
)
from atlas.api.contracts.registry_chat import REPLY_RATE
from atlas.api.contracts.registry_connections import (
    CONNECTION_ADD_KEY,
    CONNECTION_LIST,
    CONNECTION_REMOVE,
    CONNECTION_START,
    CONNECTION_UPDATE,
    CONNECTOR_LIST,
)
from atlas.api.contracts.registry_sessions import (
    PING,
    PROMPT_SUBMIT,
    SESSION_DELETE,
    SESSION_HISTORY,
    SESSION_INTERRUPT,
    SESSION_LIST,
    SESSION_RENAME,
    SESSION_SEARCH,
)
from atlas.api.contracts.rpc import (
    RpcErrorBody,
    RpcErrorCode,
    RpcFailure,
    RpcRequest,
    RpcSuccess,
    SpokenConfirmationData,
)
from atlas.api.contracts.sessions import (
    PromptSubmitParams,
    PromptSubmitResult,
    SessionInterruptParams,
    SessionInterruptResult,
)
from atlas.api.contracts.stored_sessions import (
    NextLook,
    ReplyRateParams,
    ReplyRateResult,
    SessionDeleteParams,
    SessionDeleteResult,
    SessionHistoryParams,
    SessionHistoryResult,
    SessionListEntry,
    SessionListParams,
    SessionListResult,
    SessionRenameParams,
    SessionRenameResult,
    SessionSearchHit,
    SessionSearchParams,
    SessionSearchResult,
    SessionTitlePayload,
)
from atlas.api.custom_mcp import HostedMcp
from atlas.api.drive_reads import Views
from atlas.api.event_buffers import Outbox
from atlas.api.history import chat_grouping, history_comebacks
from atlas.api.live_sessions import LiveSession, LiveSessions
from atlas.api.method_answers import answered_by, answered_by_name, answering
from atlas.api.on_screen import as_heard
from atlas.api.recordings import RecordingProcessor
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.api.rpc_errors import RpcError, invalid_params_message
from atlas.api.session_follow import FOLLOW_ANSWERS, observable_session
from atlas.api.sign_ins import CantStart, NotSetUp, Refused, SignIns, return_address
from atlas.api.task_admission import take_in_message
from atlas.api.task_cleanup import forget_session, revoke_stopped
from atlas.api.teaching_processor import TeachingProcessor
from atlas.approvals.approvals import CardRefused
from atlas.bearer import named_device
from atlas.compose.compose import Composer
from atlas.connections.instant_sources import InstantSources
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent, Clock
from atlas.harness.control import CorrectionRefused
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.integrations.relay_broker import RelayBroker
from atlas.integrations.webhook_config import WebhookSettings
from atlas.local_models import LocalModels
from atlas.side_model import SideModel
from atlas.store import (
    action_reviews,
    chat_areas,
    chat_list,
    comebacks,
    display_metadata,
    mac_shell_jobs,
    run_marks,
    sent_messages,
    tasks,
)
from atlas.store import sessions as stored
from atlas.store.approvals import card_picture
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.your_voice.learn import YourVoice


@dataclass(frozen=True)
class Accounts:
    """Providers, sign-ins, legacy cards, cloud computer, Rolodex model and meeting recordings."""

    providers: Providers
    sign_ins: SignIns
    admin_links: AdminLinks
    desk: ApprovalDesk
    clock: Clock
    # None on a server with no model key: the Fix box then says it couldn't read the words.
    side_model: SideModel | None
    recordings: RecordingProcessor
    # The user's cloud computer, for screen.open (None when the profile has none).
    cloud_computer: CloudComputer | None = None
    teaching: TeachingProcessor | None = None
    # The apps that tell Atlas of a change; None where nothing is set up (tests, a Mac).
    instant: InstantSources | None = None
    custom_mcp: HostedMcp | None = None
    relay_broker: RelayBroker | None = None
    startup_webhooks: WebhookSettings | None = None
    # This engine's local speech model downloads, shared with voice routes and the model loop.
    speech_downloads: LocalModels = field(default_factory=LocalModels)


@dataclass
class RpcConnection:
    agent: Agent
    composer: Composer
    your_voice: YourVoice
    sessions: LiveSessions
    database: sqlite3.Connection
    accounts: Accounts
    # The user's Macs on the device line: the LLM wiki's reading line says which it waits for.
    devices: Devices
    followers: RolodexFollowers
    # The engine's background loops, which Forget everything stops while it runs.
    loops: BackgroundLoops
    # Where the user's browser reaches this engine: the sign-in's return address starts with it.
    public_url: str
    outbox: Outbox
    attached: set[LiveSession] = field(default_factory=set[LiveSession])
    # The chunked reads of Drive files this socket has open (drive_reads.py).
    views: Views = field(default_factory=Views)
    # The website Device this socket came from, as only the gateway names it; None elsewhere.
    website: str | None = None
    # Where people other than the user reach this engine, which a share's link starts with: the
    # server's public address the gateway was reached at; None when the app reached its engine
    # directly (a self-hosted Atlas, a developer's), at an address nobody else can open.
    public_address: str | None = None

    def now(self) -> float:
        """The engine's time in Unix seconds, which a handler stamps what it writes with."""
        return self.accounts.clock().timestamp()

    def attach(self, session: LiveSession) -> None:
        session.attach(self.outbox)
        self.attached.add(session)

    def detach_all(self) -> None:
        for session in self.attached:
            session.detach(self.outbox)


async def _ping(_connection: RpcConnection, _: PingParams) -> PingResult:
    return PingResult()


async def _prompt_submit(
    connection: RpcConnection, params: PromptSubmitParams
) -> PromptSubmitResult:
    return await sent_once.submit_once(connection, params, _submit)


def _model_words(
    connection: RpcConnection,
    params: PromptSubmitParams,
    card_context: executions.ChatCardContext | None = None,
) -> str | None:
    heard = as_heard(connection.database, params.text, params.on_screen)
    selected = as_selected(connection.database, heard or params.text, params.canvas_selection)
    base = selected or heard
    if card_context is None:
        return base
    return f"{base or params.text}\n\n{card_context.model_block}"


async def _submit(connection: RpcConnection, params: PromptSubmitParams) -> PromptSubmitResult:
    session = connection.sessions.get(params.session_id)
    if session is None:
        raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, f"No open session {params.session_id!r}.")
    _refuse_other_sources(connection, session.id)
    async with session.arrival_order:
        files = await message_files.carried(connection, session.id, params.file_ids)
        card_context = (
            await executions.chat_context(connection, params.execution_id)
            if params.execution_id is not None
            else None
        )
        if not session.running:
            return _start_run(connection, session, params, files, card_context)
        if params.truncate_before_message_id is not None:
            raise RpcError(RpcErrorCode.SESSION_BUSY, "Atlas is still answering in this session.")
        try:
            correction = session_corrections.hand_over(
                connection,
                session,
                params.text,
                _model_words(connection, params, card_context),
                files,
                client_message_id=params.client_message_id,
            )
        except CorrectionRefused as refused:
            raise RpcError(RpcErrorCode.SESSION_BUSY, str(refused)) from refused
    result = await session_corrections.taken(
        connection,
        session,
        correction,
        params.text,
        client_message_id=params.client_message_id,
        input_kind="spoken" if params.on_screen is not None else "typed",
    )
    if card_context is not None:
        display_metadata.attach_card(
            connection.database, result.message_id, card_context.execution_id
        )
        with transaction(connection.database):
            connection.database.execute(
                "UPDATE execution_cards SET discussion_session_id = ? WHERE task_id = ?",
                (session.id, card_context.execution_id),
            )
    return result


def _start_run(
    connection: RpcConnection,
    session: LiveSession,
    params: PromptSubmitParams,
    files: message_files.FilesOnMessage,
    card_context: executions.ChatCardContext | None = None,
) -> PromptSubmitResult:
    if params.truncate_before_message_id is not None:
        comebacks.cut_away(
            connection.database,
            session.id,
            params.truncate_before_message_id,
            now=connection.accounts.clock().timestamp(),
        )
    intake = take_in_message(
        connection.database,
        connection.accounts.desk,
        session.id,
        owner=connection.agent.owner,
        now=connection.accounts.clock,
        close_forms=lambda: secure_forms.end_waiting(connection, session.id),
    )
    instead, answer_task = intake.instead, intake.carries_on
    told = _model_words(connection, params, card_context)
    try:
        with transaction(connection.database):
            run = connection.agent.run(
                session.id,
                params.text,
                trigger="chat",
                toolset="chat",
                truncate_before=params.truncate_before_message_id,
                model_text=(
                    f"{instead}\n{files.model_text(told, params.text) or params.text}"
                    if instead
                    else files.model_text(told, params.text)
                ),
                pictures=files.pictures,
                resume_task=answer_task,
                answer_text=params.text if answer_task else None,
                input_kind="spoken" if params.on_screen is not None else "typed",
            )
            chat_areas.started_from(
                connection.database, session.id, area=session.area, starter=session.starter
            )
            if card_context is not None:
                display_metadata.attach_card(
                    connection.database, run.message_id, card_context.execution_id
                )
                connection.database.execute(
                    "UPDATE execution_cards SET discussion_session_id = ? WHERE task_id = ?",
                    (session.id, card_context.execution_id),
                )
                if session.area is None and card_context.area is not None:
                    chat_areas.place(connection.database, session.id, card_context.area)
            if params.client_message_id is not None:
                sent_messages.record(
                    connection.database,
                    session.id,
                    params.client_message_id,
                    run.message_id,
                    "streaming",
                )
    except stored.NotARepMessage as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    message_files.attach(connection, files, run.message_id)
    connection.your_voice.refresh_if_due()
    connection.attach(session)
    session.start_run(params.text, run)
    return PromptSubmitResult(status="streaming", message_id=run.message_id)


async def _session_interrupt(
    connection: RpcConnection, params: SessionInterruptParams
) -> SessionInterruptResult:
    session = connection.sessions.get(params.session_id)
    if session is None:
        observable_session(connection, params.session_id)
    interrupted = session.interrupt() if session else False
    actions_stopped = connection.accounts.desk.stop_session(params.session_id)
    jobs_stopped = coding_job_cards.stop_the_chats(connection, params.session_id)
    shell_stopped = mac_shell_jobs.drop_session(connection.database, params.session_id)
    task = tasks.current(connection.database, params.session_id)
    stopping = task is not None and task.status in TASKS.group("unfinished")
    if task and stopping:
        action_reviews.keep_own_cards(connection.database, task.id)
        tasks.stop(
            connection.database,
            task.id,
            now=connection.accounts.clock().timestamp(),
            keeping_hand_overs=True,
        )
        connection.agent.stop_descendants(task.id)
        if computer := connection.accounts.cloud_computer:
            for descendant in tasks.with_subagents(connection.database, task.id):
                if descendant.stop_requested:
                    await revoke_stopped(computer, connection.database, descendant)
    await coding_job_stops.send(
        connection.database,
        connection.accounts.cloud_computer,
        connection.devices,
        connection.accounts.clock().timestamp(),
    )
    await mac_shell_stops.send(connection.database, connection.devices)
    connection.sessions.tell_turn(params.session_id, fresh=not interrupted)
    return SessionInterruptResult(
        status="interrupted"
        if interrupted or actions_stopped or stopping or jobs_stopped or shell_stopped
        else "not_running"
    )


async def _session_list(connection: RpcConnection, params: SessionListParams) -> SessionListResult:
    entries = chat_list.list_chat_sessions(connection.database, limit=params.limit)
    return SessionListResult(
        sessions=[SessionListEntry.model_validate(entry, from_attributes=True) for entry in entries]
    )


async def _session_history(
    connection: RpcConnection, params: SessionHistoryParams
) -> SessionHistoryResult:
    _stored_chat_session(connection, params.session_id)
    start, older = (
        stored.page_start(
            connection.database, params.session_id, turns=params.turns, before=params.before
        )
        if params.turns is not None
        else (0, None)
    )
    messages = stored.display_history(
        connection.database, params.session_id, from_id=start, before=params.before
    )
    now = connection.accounts.clock().timestamp()
    grouped = chat_grouping(connection.database, params.session_id, now=now)
    came = history_comebacks(connection.database, params.session_id, grouped, now=now)
    shown = grouped(messages, comebacks=came)
    attached = {
        message.id: card
        for message in messages
        if message.role == "user"
        and message.display_metadata.execution_id
        and (
            card := executions.attached_card(
                connection.database, message.display_metadata.execution_id
            )
        )
    }
    if attached:
        shown = [
            entry.model_copy(update={"card": attached[entry.id]})
            if entry.role == "rep" and entry.id in attached
            else entry
            for entry in shown
        ]
    return SessionHistoryResult(
        messages=message_files.with_files(connection, shown),
        older=older,
        next_looks=[
            NextLook(reply_id=wake, at=c.next_check_at)
            for wake, c in came.items()
            if c.next_check_at is not None
        ],
    )


async def _session_rename(
    connection: RpcConnection, params: SessionRenameParams
) -> SessionRenameResult:
    session_id = _stored_chat_session(connection, params.session_id)
    title = " ".join(params.title.split())
    stored.set_title(connection.database, session_id, title, source="rep")
    _publish_after_answer(connection, session_id, SessionTitlePayload(title=title))
    return SessionRenameResult(title=title)


async def _reply_rate(connection: RpcConnection, params: ReplyRateParams) -> ReplyRateResult:
    session_id = _stored_chat_session(connection, params.session_id)
    if not stored.rate_reply(connection.database, session_id, params.message_id, params.rating):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Message {params.message_id} is not one of the rep's with a reply in this session.",
        )
    now = connection.accounts.clock().timestamp()
    run_marks.thumbs(connection.database, session_id, params.message_id, params.rating, now=now)
    return ReplyRateResult(rating=params.rating)


async def _session_search(
    connection: RpcConnection, params: SessionSearchParams
) -> SessionSearchResult:
    hits = chat_list.search_chat_sessions(connection.database, params.query, limit=params.limit)
    return SessionSearchResult(
        sessions=[SessionSearchHit.model_validate(hit, from_attributes=True) for hit in hits]
    )


async def _session_delete(
    connection: RpcConnection, params: SessionDeleteParams
) -> SessionDeleteResult:
    session_id = _stored_chat_session(connection, params.session_id)
    await forget_session(
        connection.database,
        connection.agent,
        connection.sessions,
        connection.accounts.cloud_computer,
        session_id,
        connection.accounts.clock().timestamp(),
        using=Using(connection.database, connection.accounts.providers, connection.accounts.clock),
    )
    return SessionDeleteResult()


async def _connection_start(
    connection: RpcConnection, params: ConnectionStartParams
) -> ConnectionStartResult:
    providers, sign_ins = connection.accounts.providers, connection.accounts.sign_ins
    try:
        back = return_address(providers, params.provider, connection.public_url, params.relay_port)
        started = await sign_ins.start(
            params.provider, back, params.settings, login_hint=params.login_hint
        )
    except (NotSetUp, Refused) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except CantStart as error:
        raise RpcError(RpcErrorCode.INTERNAL_ERROR, str(error)) from error
    return started.result()


async def _connection_add_key(
    connection: RpcConnection, params: ConnectionAddKeyParams
) -> ConnectionAddKeyResult:
    accounts = connection.accounts
    now = accounts.clock().timestamp()
    return await add_key(connection.database, accounts.providers, params, now=now)


async def _connection_update(
    connection: RpcConnection, params: ConnectionUpdateParams
) -> ConnectionUpdateResult:
    try:
        updated = update_settings(connection.database, params.connection_id, params.settings)
    except (NoSuchConnection, SettingRefused) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return ConnectionUpdateResult(connection=updated)


async def _connection_list(
    connection: RpcConnection, _: ConnectionListParams
) -> ConnectionListResult:
    accounts = connection.accounts
    return connection_list(connection.database, accounts.providers, accounts.sign_ins)


async def _connector_list(connection: RpcConnection, _: ConnectorListParams) -> ConnectorListResult:
    return connector_list(
        connection.database,
        connection.accounts.providers,
        now=connection.accounts.clock().timestamp(),
        own_app_return=sign_in_return.own_app_return(connection.public_url),
    )


async def _connection_remove(
    connection: RpcConnection, params: ConnectionRemoveParams
) -> ConnectionRemoveResult:
    try:
        accounts = connection.accounts
        await remove_connection(
            connection.database,
            accounts.providers,
            params.connection_id,
            now=accounts.clock().timestamp(),
            before_sign_out=accounts.instant.remove if accounts.instant else None,
            forget=params.forget,
        )
    except (NoSuchConnection, OnlyGoogleForgets) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return ConnectionRemoveResult()


async def _approval_list(
    connection: RpcConnection, params: ApprovalListParams
) -> ApprovalListResult:
    now = connection.accounts.clock().timestamp()
    card_attention.wake(connection.database, now, connection.accounts.desk)
    return ApprovalListResult(
        cards=cards_waiting(
            connection.database,
            now=now,
            set_aside=params.set_aside,
            include_recent=params.include_recent,
        )
    )


async def _approval_original(
    connection: RpcConnection, params: ApprovalOriginalParams
) -> ApprovalOriginalResult:
    try:
        return await connection.accounts.desk.reads.original(
            params.approval_id, params.message_id, pictures=params.pictures, quoted=params.quoted
        )
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def _approval_thread(
    connection: RpcConnection, params: ApprovalThreadParams
) -> ApprovalThreadResult:
    try:
        return await connection.accounts.desk.reads.thread(params.approval_id)
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def _approval_card_file(
    connection: RpcConnection, params: CardFileReadParams
) -> CardFileReadResult:
    try:
        return await connection.accounts.desk.reads.card_file(
            params.approval_id, params.index, params.offset, params.name
        )
    except CardRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def _approval_picture(
    connection: RpcConnection, params: ApprovalPictureParams
) -> ApprovalPictureResult:
    picture = card_picture(connection.database, params.approval_id)
    if picture is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This card has no picture.")
    return ApprovalPictureResult(jpeg=picture)


def _stored_chat_session(connection: RpcConnection, session_id: str) -> str:
    found = stored.find_session(connection.database, session_id)
    if found is None or found.source != "chat":
        raise _not_found(session_id)
    return found.id


def _refuse_other_sources(connection: RpcConnection, session_id: str) -> None:
    found = stored.find_session(connection.database, session_id)
    if found is not None and found.source != "chat":
        raise _not_found(session_id)


def _publish_after_answer(connection: RpcConnection, session_id: str, payload: BaseModel) -> None:
    asyncio.get_running_loop().call_soon(connection.sessions.publish, session_id, payload)


def _not_found(session_id: str) -> RpcError:
    return RpcError(RpcErrorCode.SESSION_NOT_FOUND, f"No session {session_id!r}.")


_ANSWERS = (
    answered_by(PING, _ping),
    answered_by(PROMPT_SUBMIT, _prompt_submit),
    answered_by(SESSION_INTERRUPT, _session_interrupt),
    answered_by(SESSION_LIST, _session_list),
    answered_by(SESSION_HISTORY, _session_history),
    answered_by(SESSION_RENAME, _session_rename),
    answered_by(REPLY_RATE, _reply_rate),
    answered_by(SESSION_SEARCH, _session_search),
    answered_by(SESSION_DELETE, _session_delete),
    answered_by(CONNECTION_START, _connection_start),
    answered_by(CONNECTION_ADD_KEY, _connection_add_key),
    answered_by(CONNECTION_UPDATE, _connection_update),
    answered_by(CONNECTION_LIST, _connection_list),
    answered_by(CONNECTOR_LIST, _connector_list),
    answered_by(CONNECTION_REMOVE, _connection_remove),
    answered_by(APPROVAL_LIST, _approval_list),
    answered_by(APPROVAL_DECIDE, _approval_decide),
    answered_by(APPROVAL_DECIDE_ALL, _approval_decide_all),
    answered_by(APPROVAL_DECISION_STATUS, _approval_decision_status),
    answered_by(APPROVAL_PICTURE, _approval_picture),
    answered_by(APPROVAL_ORIGINAL, _approval_original),
    answered_by(APPROVAL_THREAD, _approval_thread),
    answered_by(APPROVAL_CARD_FILE, _approval_card_file),
)

# Built at import: a method answered twice, unanswered or missing from its area's tuple stops the
# engine starting, naming it.
HANDLERS = answered_by_name(METHODS, (*AREA_ANSWERS, *FOLLOW_ANSWERS, *_ANSWERS))


def websocket_router(
    agent: Agent,
    composer: Composer,
    your_voice: YourVoice,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    accounts: Accounts,
    devices: Devices,
    followers: RolodexFollowers,
    loops: BackgroundLoops,
) -> APIRouter:
    """The /ws endpoint. A request's answer is sent before any event the request causes; a
    client that reads the Rolodex follows it (rolodex.changed) until its socket goes."""
    router = APIRouter()

    @router.websocket("/ws")
    async def websocket(socket: WebSocket) -> None:
        await accept_with_bearer(socket)
        public_address = sign_in_return.public_url(socket.headers)
        connection = RpcConnection(
            agent,
            composer,
            your_voice,
            sessions,
            database,
            accounts,
            devices,
            followers,
            loops,
            public_address or socket_address(socket.url),
            Outbox(sessions.buffers),
            website=named_device(socket.headers, "website"),
            public_address=public_address,
        )
        sessions.connect(connection.outbox)
        writer = asyncio.create_task(_write(socket, connection.outbox))
        answering: set[asyncio.Task[None]] = set()
        loop = asyncio.get_running_loop()
        try:
            while not connection.outbox.overflowed:
                text = await socket.receive_text()
                task = asyncio.Task(_answer_into(connection, text), loop=loop, eager_start=True)
                if not task.done():
                    answering.add(task)
                    task.add_done_callback(answering.discard)
        except WebSocketDisconnect:
            pass
        finally:
            for task in answering:
                task.cancel()
            connection.detach_all()
            followers.leave(connection.outbox)
            sessions.disconnect(connection.outbox)
            if not connection.outbox.overflowed:
                writer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await writer

    return router


def socket_address(url: URL) -> str:
    scheme = "https" if url.scheme == "wss" else "http"
    base = url.path.removesuffix("/ws").rstrip("/")
    return f"{scheme}://{url.netloc}{base}"


_TOO_FAR_BEHIND = 1013


async def _write(socket: WebSocket, outbox: Outbox) -> None:
    with contextlib.suppress(WebSocketDisconnect):
        while (frame := await outbox.next_frame()) is not None:
            await socket.send_text(frame)
        await socket.close(code=_TOO_FAR_BEHIND)


async def _answer_into(connection: RpcConnection, text: str) -> None:
    after = answering()
    connection.outbox.send(await _answer(connection, text))
    for then in after:
        then()


async def _answer(connection: RpcConnection, text: str) -> RpcSuccess | RpcFailure:
    try:
        raw: object = json.loads(text)
    except (json.JSONDecodeError, RecursionError):
        return _failure(None, RpcErrorCode.PARSE_ERROR, "The frame is not JSON.")
    try:
        request = RpcRequest.model_validate(raw)
    except ValidationError as error:
        return _failure(_request_id(raw), RpcErrorCode.INVALID_REQUEST, str(error))
    contract, handler = METHODS.get(request.method), HANDLERS.get(request.method)
    if contract is None or handler is None:
        message = f"Unknown method {request.method!r}."
        return _failure(request.id, RpcErrorCode.METHOD_NOT_FOUND, message)
    try:
        params = contract.params.model_validate(request.params)
    except ValidationError as error:
        return _failure(
            request.id,
            RpcErrorCode.INVALID_PARAMS,
            invalid_params_message(error, contract.params.model_fields),
        )
    request_id, method = request.id, request.method

    async def carry_out() -> RpcSuccess | RpcFailure:
        try:
            result = await handler(connection, params)
        except RpcError as error:
            return _failure(request_id, error.code, error.message, error.data)
        except Exception as error:
            raise request_keys.Broke(method) from error
        return RpcSuccess(id=request_id, result=result.model_dump(mode="json"))

    key = request_keys.key_of(method, params)
    keeping = request_keys.keeping(connection)
    return await request_keys.answer_once(keeping, request_id, method, params, key, carry_out)


def _request_id(raw: object) -> int | str | None:
    match raw:
        case {"id": bool()}:
            return None
        case {"id": int() | str() as request_id}:
            return request_id
        case _:
            return None


def _failure(
    request_id: int | str | None,
    code: RpcErrorCode,
    message: str,
    data: SpokenConfirmationData | None = None,
) -> RpcFailure:
    return RpcFailure(id=request_id, error=RpcErrorBody(code=code, message=message, data=data))
