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
    coding_job_cards,
    coding_job_stops,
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
from atlas.api.connection_keys import SettingRefused, add_key, update_settings
from atlas.api.connections import (
    NoSuchConnection,
    OnlyGoogleForgets,
    connection_list,
    remove_connection,
)
from atlas.api.connectors import connector_list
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
from atlas.api.contracts.registry_types import by_name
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
from atlas.api.method_answers import answered_by_name, answering, rpc
from atlas.api.on_screen import as_heard
from atlas.api.recordings import RecordingProcessor
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.api.rpc_errors import RpcError, invalid_params_message
from atlas.api.session_follow import FOLLOW_ANSWERS, observable_session
from atlas.api.sign_ins import CantStart, NotSetUp, Refused, SignIns, return_address
from atlas.api.task_admission import take_in_message
from atlas.api.task_cleanup import forget_session, revoke_stopped
from atlas.api.teaching_processor import TeachingProcessor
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
    mac_shell_jobs,
    run_marks,
    sent_messages,
    tasks,
)
from atlas.store import sessions as stored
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


def _model_words(connection: RpcConnection, params: PromptSubmitParams) -> str | None:
    heard = as_heard(connection.database, params.text, params.on_screen)
    selected = as_selected(connection.database, heard or params.text, params.canvas_selection)
    return selected or heard


async def _submit(connection: RpcConnection, params: PromptSubmitParams) -> PromptSubmitResult:
    session = connection.sessions.get(params.session_id)
    if session is None:
        raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, f"No open session {params.session_id!r}.")
    _refuse_other_sources(connection, session.id)
    async with session.arrival_order:
        files = await message_files.carried(connection, session.id, params.file_ids)
        if not session.running:
            return _start_run(connection, session, params, files)
        if params.truncate_before_message_id is not None:
            raise RpcError(RpcErrorCode.SESSION_BUSY, "Atlas is still answering in this session.")
        try:
            correction = session_corrections.hand_over(
                connection,
                session,
                params.text,
                _model_words(connection, params),
                files,
                client_message_id=params.client_message_id,
            )
        except CorrectionRefused as refused:
            raise RpcError(RpcErrorCode.SESSION_BUSY, str(refused)) from refused
    return await session_corrections.taken(
        connection,
        session,
        correction,
        params.text,
        client_message_id=params.client_message_id,
        input_kind="spoken" if params.on_screen is not None else "typed",
    )


def _start_run(
    connection: RpcConnection,
    session: LiveSession,
    params: PromptSubmitParams,
    files: message_files.FilesOnMessage,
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
    told = _model_words(connection, params)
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
    rpc("ping", _ping, "Answered at once, even mid-run: the desktop's heartbeat."),
    rpc(
        "prompt.submit",
        _prompt_submit,
        (
            "Send the user's message; the answer names its stored id, then the run's events"
            " follow. Sent while a run is going, it is a correction the same run takes in"
            " (redirected: the model call in flight was stuck without a word from the model and"
            " was cut short for it; steered: it waited for the model call, compression or tool"
            " going to finish), answered once stored, before its message.correction; refused"
            " (session busy) when the run is stopping or ends first. Edit and regenerate name"
            " the user message it replaces, which with every message after it leaves the"
            " conversation; refused while a run is going (session busy), and when the message"
            " named isn't one of the user's in the session (invalid params). Sent with a"
            " client_message_id that already landed, nothing runs again and the answer is the"
            " first one."
        ),
    ),
    rpc(
        "session.interrupt",
        _session_interrupt,
        (
            "Stop the run going in the session: what Atlas wrote so far stays, marked"
            " interrupted, and the run's message.complete (status interrupted) follows the"
            " answer. A session with no run going answers not_running and nothing changes."
        ),
    ),
    rpc(
        "session.list",
        _session_list,
        (
            "The user's chat sessions, most recently active first. A session is listed once its"
            " first message is stored."
        ),
    ),
    rpc(
        "session.history",
        _session_history,
        "One stored session's conversation as the user sees it, in order.",
    ),
    rpc(
        "session.rename",
        _session_rename,
        (
            "Give a stored chat session the user's own title, which no automatic title"
            " replaces. Every client gets session.title after the answer."
        ),
    ),
    rpc(
        "reply.rate",
        _reply_rate,
        (
            "The user's thumbs up or down on the reply to their message in a stored chat"
            " session, or none. Refused (-32602) for a message that isn't the user's there or"
            " has no reply yet."
        ),
    ),
    rpc(
        "session.search",
        _session_search,
        (
            "The user's chat sessions with a message holding every word of the query (each word"
            " as a prefix), best match first, each with a snippet of its best match."
        ),
    ),
    rpc(
        "session.delete",
        _session_delete,
        (
            "Delete a stored chat session with all its messages; its recorded usage stays."
            " Refused with SESSION_BUSY while a run is going."
        ),
    ),
    rpc(
        "connection.start",
        _connection_start,
        (
            "Start connecting one of the user's accounts: the provider's consent page, asking"
            " for every product, to open in the user's browser. The link works once, for 10"
            " minutes. Refused (invalid params) when this server has no OAuth client for the"
            " provider."
        ),
    ),
    rpc(
        "connection.add_key",
        _connection_add_key,
        (
            "Connect a key connector (Instantly) with the key the user pasted and the settings"
            " asked beside it: Atlas tests the key with one read and keeps it, as the"
            " connection's secret, only when it works. Answers the connection with Atlas's"
            " guesses at the settings asked once the key is good, or refused words with nothing"
            " stored."
        ),
    ),
    rpc(
        "connection.update",
        _connection_update,
        (
            "Change a connection's settings, the answers given when connecting it; those left"
            " out keep theirs. An unknown id, a setting its connector doesn't ask or an answer"
            " it can't take is refused (invalid params)."
        ),
    ),
    rpc(
        "connection.list",
        _connection_list,
        (
            "The user's connections, in the order they were first made, and the providers this"
            " server can connect. A sign-in finished in the browser shows up here."
        ),
    ),
    rpc(
        "connector.list",
        _connector_list,
        (
            "Every connector this Atlas knows, in the order the Connectors page lists them: its"
            " shelf, how it connects, whether this server offers it (one whose client ID or"
            " secret isn't in the key file is listed,"  # allow-word: internals
            " never connectable), and the user's"
            " connections to it."
        ),
    ),
    rpc(
        "connection.remove",
        _connection_remove,
        (
            "Remove a connection: Atlas is signed out at the provider where it can be, and its"
            " tokens are deleted, with `forget` what Atlas read from the account too, even when"
            " the provider can't sign it out. An unknown id is refused (invalid params)."
        ),
    ),
)

_ALL_ANSWERS = (*AREA_ANSWERS, *FOLLOW_ANSWERS, *_ANSWERS)
# Built at import: every /ws method is declared once with `rpc(...)` right beside its handler.
METHODS = by_name(*(each.method for each in _ALL_ANSWERS))
HANDLERS = answered_by_name(METHODS, _ALL_ANSWERS)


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
