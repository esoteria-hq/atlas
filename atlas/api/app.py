"""FastAPI app factory for one profile's API."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator, Awaitable, Callable, Collection
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from openai import AsyncOpenAI

from atlas import config, credential_logging
from atlas.api import (
    chat_approvals,
    chat_wakes,
    connect_cards,
    device_bootstrap,
    engine_stop,
    mcp_app_cards,
    model_setup_cards,
    onepassword_broker,
    saved_logins,
    screen_control,
    secret_requests,
    secure_forms,
    take_over_connect,
    turn_states,
)
from atlas.api.admin_links import AdminLinks, add_admin_link_routes
from atlas.api.app_routes import http_routes, mac_route, source_routes
from atlas.api.approval_cards import ApprovalDesk
from atlas.api.background_loops import BackgroundLoops
from atlas.api.canvas_pages import add_canvas_page_routes
from atlas.api.card_lists import proposed_by, work_cards_by
from atlas.api.card_publications import CardPublications
from atlas.api.computer_updates import computer_update
from atlas.api.contracts.stored_sessions import SessionTitlePayload
from atlas.api.contracts.teammates import TeammateChangedPayload
from atlas.api.custom_mcp import HostedMcp
from atlas.api.engine_jobs import EngineJobs
from atlas.api.engine_work import EngineWork
from atlas.api.event_buffers import EventBuffers
from atlas.api.http_compression import HttpCompressionMiddleware
from atlas.api.image_sign_in import ImageSignIn
from atlas.api.live_sessions import LiveSessions
from atlas.api.mac_route_ws import MacRouteTiming
from atlas.api.mcp_app_web import mount_mcp_app_web_routes
from atlas.api.model_relay import add_model_relay_routes
from atlas.api.own_work import RESTART_YIELD, Engine, OwnWork, concerns
from atlas.api.paid_tools import account_web
from atlas.api.plan_named import RemembersPlan
from atlas.api.proposed_cards import DeskCards
from atlas.api.recordings import RecordingProcessor
from atlas.api.refused_input import refused_input
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.api.routine_controls import ControlRuntime as _Controls
from atlas.api.routine_controls import run as _run_control
from atlas.api.shares import add_share_routes
from atlas.api.sign_in_name import RemembersSignInName
from atlas.api.sign_ins import SignIns
from atlas.api.ssh_nodes import SshNodeManager
from atlas.api.teaching_processor import TeachingProcessor
from atlas.api.voice_call_ws import VoiceCallRuntime, add_voice_call_routes
from atlas.api.wake_queue import WakeQueue
from atlas.api.write_up_parts import WriteUpReader
from atlas.api.ws import Accounts, websocket_router
from atlas.approvals.approvals import settle_interrupted
from atlas.compose.compose import Composer
from atlas.connections.instant_sources import InstantSources
from atlas.connections.reach import Using
from atlas.devices.devices import Devices, LineSaid, OnTheLine
from atlas.harness import openai_transport, run_record
from atlas.harness.agent import Agent, Clock, utc_now
from atlas.harness.turn_memory import TurnMemoryExtractor
from atlas.integrations import webhook_config
from atlas.integrations.cloud_computer import (
    CloudComputer,
    ComputerUpdate,
    cloud_computer_from_config,
)
from atlas.integrations.cloud_computer_tunnel import TunnelOpener, tunnel_from_config
from atlas.integrations.deepgram import Transcriber
from atlas.integrations.outbound_watchdog import Systemd
from atlas.integrations.providers import Providers, providers_from_config
from atlas.integrations.relay_broker import RelayBroker, RelayHttpRequest, RelayHttpResponse
from atlas.integrations.route_broker import RouteBroker, route_broker_from_config
from atlas.integrations.tavily import Tavily, tavily_from_config
from atlas.integrations.typesafe import Decider
from atlas.local_models import LocalModels
from atlas.memory.store import MemoryStore
from atlas.one_off_tasks import OneOffTasks
from atlas.side_model import SideModel
from atlas.store import (
    allowances,
    computer_costs,
    db,
    message_files,
    tasks,
    teammates,
    traces,
    vault,
)
from atlas.store.approvals import Card
from atlas.store.event_numbers import StoredEventNumbers
from atlas.tools.action_evidence import inspect_action
from atlas.tools.action_review import execute as execute_reviewed
from atlas.tools.action_review import prepare as prepare_review
from atlas.tools.registry import Delegator, JsonObject, ToolContext
from atlas.tools.tool_context import DecisionContext, ServiceContext
from atlas.voice.call_bridge import VoiceCallRegistry
from atlas.voice.call_session import TtsStreamFn, VoiceCallModel
from atlas.voice.chosen_speech import ChosenFiles, ChosenMeetings, ChosenSpeech
from atlas.voice.meeting_stt import MeetingTranscriber
from atlas.voice.stt import SpeechToText
from atlas.your_voice.learn import YourVoice


def create_app(
    *,
    speech_to_text: SpeechToText | None = None,
    openai: AsyncOpenAI | None = None,
    clock: Clock = utc_now,
    event_buffers: EventBuffers | None = None,
    providers: Providers | None = None,
    cloud_computer: CloudComputer | None = None,
    web: Tavily | None = None,
    decider: Decider | None = None,
    profile: str | None = None,
    language_model: config.LanguageModelConfig | None = None,
    learn_your_voice: bool = True,
    meeting_transcriber: MeetingTranscriber | None = None,
    transcriber: Transcriber | None = None,
    rolodex_check_every: float = 5.0,
    look_every: float = 5.0,
    run_briefs: bool = True,
    observe_sources: bool = False,
    discover_mail: bool = False,
    route_broker: RouteBroker | None = None,
    own_work: Collection[OwnWork] = (),
    mac_tunnel: TunnelOpener | None = None,
    mac_route_timing: MacRouteTiming | None = None,
    restart_within: float = engine_stop.WAIT_FOR_STEPS,
    systemd: Systemd | None = None,
    voice_call: tuple[VoiceCallModel | None, TtsStreamFn | None] = (None, None),
) -> FastAPI:
    """Build a migrated profile API; configuration supplies missing collaborators (`decider`, the
    Decision model). With `observe_sources`, each app that tells Atlas of a change is set up through
    `route_broker` (the server's, by default) as the user connects it and at every start. `own_work`
    names the optional concerns of its own work it runs (`atlas serve`: all; `api.own_work`), and
    `systemd` the watchdog it pings. Stopping, it waits `restart_within` seconds for its steps."""
    connection = _profile_database(clock().timestamp())
    link_name, profile = profile or config.link_name(), profile or config.profile_name()
    using, web = _using(connection, providers, cloud_computer, clock), _web(web, connection, clock)
    sessions, devices = _live_sessions(using, event_buffers), Devices(connection, clock)
    local, (loops, one_offs, recordings, followers) = _wire_loops(
        connection, meeting_transcriber, rolodex_check_every
    )

    async def routine_control(tool: str, args: JsonObject, context: ToolContext) -> str:
        return await _run_control(_Controls(agent, accounts, sessions), tool, args, context)

    def wake(cards: list[Card]) -> None:
        chat_wakes.wake(agent, connection, cards, now=clock().timestamp())

    clients, lm, transport, bg = _model(openai, language_model, profile, connection, clock)
    desk = _desk(using, sessions, devices, followers, routine_control, wake, one_offs, transport)
    agent = _agent(
        using,
        clients,
        lm,
        profile,
        sessions,
        devices,
        followers,
        desk,
        web,
        transcriber or ChosenFiles(local, connection),
        routine_control,
        one_offs,
        bg_memory=bg if "memory_upkeep" in own_work else None,
    )
    voice, teaching = _background(using, agent, sessions, desk, bg, lm, learn_your_voice)
    broker = route_broker or route_broker_from_config()
    instant = InstantSources(using, broker, one_offs) if observe_sources else None
    side, write_ups = _side_work(using, bg, lm, run_briefs, one_offs)
    ssh_nodes = SshNodeManager()
    engine = _engine(
        (loops, using, agent, sessions, devices, desk),
        (voice, recordings, teaching, side, bg, lm, write_ups),
        (web, instant, discover_mail, decider, restart_within, followers, link_name, local),
        (broker, one_offs, look_every),
        close_ssh_nodes=ssh_nodes.stop_all,
    )
    app = _app(
        EngineWork(loops, concerns(engine, own_work, systemd), clock, wake=engine.wake),
        ssh_nodes=ssh_nodes,
    )
    accounts = _mount_routes(
        app,
        engine,
        (speech_to_text, mac_tunnel, mac_route_timing, profile, transport),
        (observe_sources, broker, one_offs, ssh_nodes),
        voice_call=voice_call,
    )
    return app


def _engine(
    core: tuple[BackgroundLoops, Using, Agent, LiveSessions, Devices, ApprovalDesk],
    side_work: tuple[
        YourVoice,
        RecordingProcessor,
        TeachingProcessor,
        SideModel,
        openai_transport.OpenAITransport,
        config.LanguageModelConfig,
        WriteUpReader | None,
    ],
    rest: tuple[
        Tavily | None,
        InstantSources | None,
        bool,
        Decider | None,
        float,
        RolodexFollowers,
        str,
        LocalModels,
    ],
    runtime: tuple[RouteBroker, OneOffTasks, float],
    *,
    close_ssh_nodes: Callable[[], Awaitable[None]] | None = None,
) -> Engine:
    loops, using, agent, sessions, devices, desk = core
    voice, recordings, teaching, side, bg, lm, write_ups = side_work
    web, instant, discover_mail, decider, restart_within, followers, link_name, local = rest
    broker, one_offs, look_every = runtime
    connection, clock = using.database, using.clock
    jobs = _engine_jobs(using, desk, sessions, side, look_every=look_every)
    sign_ins = _sign_ins(using, link_name, voice, instant, sessions, agent, desk, one_offs)
    hosted = HostedMcp(connection, using.providers, clock, link_name)
    relay = broker if isinstance(broker, RelayBroker) else None
    return Engine(
        loops,
        using,
        agent,
        sessions,
        devices,
        desk,
        voice,
        recordings,
        teaching,
        jobs,
        web,
        side,
        bg,
        lm,
        write_ups,
        instant,
        discover_mail,
        decider,
        restart_within,
        followers,
        hosted,
        sign_ins,
        local,
        relay_broker=relay,
        wake=WakeQueue(connection, clock),
        close_ssh_nodes=close_ssh_nodes,
    )


def _wire_loops(
    connection: sqlite3.Connection,
    meeting_transcriber: MeetingTranscriber | None,
    rolodex_check_every: float,
) -> tuple[LocalModels, tuple[BackgroundLoops, OneOffTasks, RecordingProcessor, RolodexFollowers]]:
    loops, local = BackgroundLoops(), LocalModels()
    meetings = meeting_transcriber or ChosenMeetings(local, connection)
    recordings = RecordingProcessor(connection, meetings, one_offs := loops.one_offs)
    followers = RolodexFollowers(loops, check_every=rolodex_check_every)
    return local, (loops, one_offs, recordings, followers)


def _using(
    connection: sqlite3.Connection,
    providers: Providers | None,
    cloud_computer: CloudComputer | None,
    clock: Clock,
) -> Using:
    return Using(
        connection,
        providers or providers_from_config(),
        clock,
        cloud_computer=cloud_computer or cloud_computer_from_config(),
    )


def _mount_routes(
    app: FastAPI,
    engine: Engine,
    surface: tuple[
        SpeechToText | None,
        TunnelOpener | None,
        MacRouteTiming | None,
        str,
        openai_transport.OpenAITransport,
    ],
    hooks: tuple[bool, RouteBroker, OneOffTasks, SshNodeManager],
    voice_call: tuple[VoiceCallModel | None, TtsStreamFn | None] = (None, None),
) -> Accounts:
    speech_to_text, mac_tunnel, mac_route_timing, profile, transport = surface
    observe_sources, broker, one_offs, ssh_nodes = hooks
    voice_call_model, voice_call_tts = voice_call
    using, clock = engine.using, engine.using.clock
    voice_calls = VoiceCallRegistry()
    engine.agent.deliver_voice_channel = voice_calls.deliver
    heard = device_bootstrap.listener(using, _not_listening) if observe_sources else _not_listening
    http_routes(
        app,
        using,
        speech_to_text,
        engine.recordings,
        engine.devices,
        heard,
        engine.sign_ins,
        engine.loops,
        engine.speech_downloads,
        stop_live_runs=engine.agent.stop_all,
    )
    mac_route(
        app,
        mac_tunnel or tunnel_from_config(),
        using.cloud_computer,
        engine.devices,
        mac_route_timing,
    )
    accounts = _accounts(app, engine.sign_ins, engine.side, engine, (transport, ssh_nodes))
    add_model_relay_routes(
        app, using.database, transport, engine.language_model.effort.run, profile, clock
    )
    composer = Composer(engine.agent, using.database, clock)
    socket = (
        engine.agent,
        composer,
        engine.voice,
        engine.sessions,
        using.database,
        accounts,
        engine.devices,
        engine.followers,
        engine.loops,
    )
    app.include_router(websocket_router(*socket))
    add_voice_call_routes(
        app,
        VoiceCallRuntime(
            database=using.database,
            agent=engine.agent,
            sessions=engine.sessions,
            speech_to_text=speech_to_text
            or ChosenSpeech(engine.speech_downloads, clock, using.database),
            model=voice_call_model or transport,
            registry=voice_calls,
            tts_downloads=engine.tts_downloads,
            clock=clock,
            tts_stream=voice_call_tts,
        ),
    )
    if isinstance(broker, RelayBroker):
        _attach_relay_forwarder(app, broker, engine.instant, one_offs)
    return accounts


def _attach_relay_forwarder(
    app: FastAPI,
    relay: RelayBroker,
    instant: InstantSources | None,
    one_offs: OneOffTasks,
) -> None:
    async def forward(req: RelayHttpRequest) -> RelayHttpResponse:
        target = f"{req.path}?{req.query}" if req.query else req.path
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://atlas.local"
        ) as client:
            response = await client.request(
                req.method,
                target,
                headers=list(req.headers),
                content=req.body,
            )
        headers = tuple(
            (k, v)
            for k, v in response.headers.multi_items()
            if k.lower() not in ("content-encoding", "content-length")
        )
        return RelayHttpResponse(response.status_code, headers, response.content)

    relay.set_forwarder(forward)
    if instant is not None:

        def _reinstall() -> None:
            one_offs.spawn("app_setup", instant.install_all())

        relay.set_on_connected(_reinstall)


def _side_work(
    using: Using,
    transport: openai_transport.OpenAITransport,
    language_model: config.LanguageModelConfig,
    run_briefs: bool,
    one_offs: OneOffTasks,
) -> tuple[SideModel, WriteUpReader | None]:
    side = SideModel(transport, language_model.effort.rolodex)
    write_ups = WriteUpReader(using.database, side, using.clock, one_offs) if run_briefs else None
    return side, write_ups


def _live_sessions(using: Using, event_buffers: EventBuffers | None) -> LiveSessions:
    connection, clock = using.database, using.clock
    sessions = LiveSessions(
        event_buffers,
        numbers=StoredEventNumbers(connection),
        proposed=proposed_by(connection, clock),
        work_cards=work_cards_by(connection, clock),
        connect_asked=connect_cards.asked_by(connection, using.providers),
        model_setup_asked=model_setup_cards.asked_by(connection),
        form_asked=secure_forms.asked_by(connection),
        app_shown=lambda session_id, call_id: (
            mcp_app_cards.asked_by(connection)(session_id, call_id)
            or onepassword_broker.asked_payload_by(connection)(session_id, call_id)
        ),
        secret_asked=secret_requests.asked_by(connection),
        turn_facts=turn_states.facts_by(connection),
        clock=clock,
    )
    sessions.approvals = CardPublications(connection, sessions, clock)
    saved_logins.publishing(connection, sessions)
    onepassword_broker.publishing(sessions)

    def notify_teammate_turn(session_id: str) -> None:
        member = teammates.find_by_session(connection, session_id)
        if member is None:
            return
        sessions.tell_every_client(TeammateChangedPayload(teammate_id=member.id))
        sessions.invalidate_pages("chats")

    sessions.on_turn_change = notify_teammate_turn
    return sessions


def _sign_ins(
    using: Using,
    profile: str,
    voice: YourVoice,
    instant: InstantSources | None,
    sessions: LiveSessions,
    agent: Agent,
    desk: ApprovalDesk,
    one_offs: OneOffTasks,
) -> SignIns:

    def connected(connection_id: str) -> None:
        now = using.clock().timestamp()
        voice.connected(connection_id)
        sessions.approvals.refresh()
        connect_cards.carry_on_connected(agent, sessions, using.database, now)
        take_over_connect.close_take_overs_for_connection(
            screen_control.HandBackUsing(using.database, desk, agent),
            connection_id,
            now=now,
        )
        if instant:
            instant.connected(connection_id)

    return SignIns(
        using.database,
        using.providers,
        profile=profile,
        clock=using.clock,
        on_connected=connected,
        one_offs=one_offs,
    )


def _image_sign_in(engine: Engine, profile: str) -> ImageSignIn:
    database, clock = engine.using.database, engine.using.clock

    def connected() -> None:
        model_setup_cards.carry_on_configured(
            engine.agent, engine.sessions, database, "image", now=clock().timestamp()
        )

    return ImageSignIn(database, profile=profile, clock=clock, on_connected=connected)


def _accounts(
    app: FastAPI,
    sign_ins: SignIns,
    rolodex: SideModel,
    engine: Engine,
    runtime: tuple[openai_transport.OpenAITransport, SshNodeManager],
) -> Accounts:
    transport, ssh_nodes = runtime
    using, instant, hosted = engine.using, engine.instant, engine.hosted
    source_routes(app, using, instant)
    app.add_middleware(RemembersSignInName, database=using.database)
    app.add_middleware(RemembersPlan, database=using.database)
    providers, clock = using.providers, using.clock
    admin_links = AdminLinks(
        using.database, providers, sign_ins, profile=hosted.profile, clock=clock
    )
    add_admin_link_routes(app, admin_links)
    add_share_routes(app, using.database, clock)
    add_canvas_page_routes(app, using.database)
    mount_mcp_app_web_routes(app, using.database, clock=using.clock)
    sign_ins.custom_finish = hosted.finish
    image_sign_in = _image_sign_in(engine, hosted.profile)
    sign_ins.key_finish = image_sign_in.finish
    return Accounts(
        providers,
        sign_ins,
        image_sign_in,
        admin_links,
        engine.desk,
        clock,
        rolodex,
        engine.recordings,
        using.cloud_computer,
        engine.teaching,
        instant,
        hosted,
        relay_broker=engine.relay_broker,
        startup_webhooks=webhook_config.load(),
        speech_downloads=engine.speech_downloads,
        embedding_downloads=engine.embedding_downloads,
        tts_downloads=engine.tts_downloads,
        coding_wire=transport.coding_wire,
        ssh_nodes=ssh_nodes,
    )


def _app(work: EngineWork, *, ssh_nodes: SshNodeManager) -> FastAPI:
    app = FastAPI(
        title="Atlas",
        lifespan=_lifetime(work),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        exception_handlers={RequestValidationError: refused_input},
    )
    app.state.engine_work = work
    app.state.ssh_nodes = ssh_nodes
    app.add_middleware(HttpCompressionMiddleware)
    return app


def _turn_ended_hook(
    using: Using,
    desk: ApprovalDesk,
    bg: openai_transport.OpenAITransport | None,
    lm: config.LanguageModelConfig,
    one_offs: OneOffTasks,
) -> Callable[[str], None]:
    turn_memory = TurnMemoryExtractor(
        using.database, bg, one_offs=one_offs, clock=using.clock, effort=lm.effort.rolodex
    )

    def on_turn_ended(session_id: str) -> None:
        desk.turn_ended(session_id)
        turn_memory.on_turn_ended(session_id)

    return on_turn_ended


def _agent(
    using: Using,
    clients: tuple[AsyncOpenAI | None, AsyncOpenAI | None],
    language_model: config.LanguageModelConfig,
    profile: str,
    sessions: LiveSessions,
    devices: Devices,
    followers: RolodexFollowers,
    desk: ApprovalDesk,
    web: Tavily | None,
    transcriber: Transcriber | None,
    routine_control: Delegator,
    one_offs: OneOffTasks,
    *,
    bg_memory: openai_transport.OpenAITransport | None = None,
) -> Agent:
    openai, reviewer = clients
    cloud_computer = using.cloud_computer
    return Agent(
        using.database,
        openai,
        language_model=language_model,
        profile=profile,
        clock=using.clock,
        on_title=lambda sid, title: sessions.publish(sid, SessionTitlePayload(title=title)),
        on_status=sessions.set_status_line,
        providers=using.providers,
        devices=devices,
        cloud_computer=cloud_computer,
        web=web,
        transcriber=transcriber,
        after_run=cloud_computer.release if cloud_computer is not None else None,
        turn_ended=_turn_ended_hook(using, desk, bg_memory, language_model, one_offs),
        card_desk=DeskCards(followers, desk),
        prepare_review=prepare_review,
        inspect_action=inspect_action,
        routine_control=routine_control,
        reviewer_openai=reviewer,
        one_offs=one_offs,
    )


def _profile_database(now: float) -> sqlite3.Connection:
    from atlas.integrations.tokens import prime_credentials
    from atlas.vault_key_needed import refuse_without_vault_key

    credential_logging.install()
    refuse_without_vault_key()
    prime_credentials()
    connection = db.connect()
    vault.mask_saved_passwords(connection)
    settle_interrupted(connection)
    traces.settle_interrupted(connection)
    run_record.settle_interrupted(connection, now=now)
    allowances.settle_interrupted(connection, now=now)
    computer_costs.settle_interrupted(connection, now=now)
    return connection


def _model(
    openai: AsyncOpenAI | None,
    language_model: config.LanguageModelConfig | None,
    profile: str,
    connection: sqlite3.Connection,
    clock: Clock,
) -> tuple[
    tuple[AsyncOpenAI | None, AsyncOpenAI | None],
    config.LanguageModelConfig,
    openai_transport.OpenAITransport,
    openai_transport.OpenAITransport,
]:
    reviewer = openai or openai_transport.client_from_config(config.reviewer_model().model)
    language_model = language_model or config.language_model()
    openai = openai or openai_transport.client_from_config(language_model.model)
    transport = openai_transport.OpenAITransport(
        openai, model=language_model.model, profile=profile, database=connection, clock=clock
    )
    bg_transport = openai_transport.OpenAITransport(
        openai,
        model=language_model.model,
        profile=profile,
        database=connection,
        clock=clock,
        background=True,
    )
    return (openai, reviewer), language_model, transport, bg_transport


def _web(web: Tavily | None, connection: sqlite3.Connection, clock: Clock) -> Tavily | None:
    web = web or tavily_from_config()
    if web:
        account_web(web, connection, clock)
    return web


def _desk(
    using: Using,
    sessions: LiveSessions,
    devices: Devices,
    followers: RolodexFollowers,
    routine_control: Delegator,
    wake: Callable[[list[Card]], None],
    one_offs: OneOffTasks,
    transport: openai_transport.OpenAITransport,
) -> ApprovalDesk:
    review_context = ToolContext(
        session_id="",
        memory=MemoryStore(clock=using.clock),
        database=using.database,
        clock=using.clock,
        services=ServiceContext(
            providers=using.providers,
            devices=devices,
            coding_wire=transport.coding_wire,
            cloud_computer=using.cloud_computer,
        ),
        decision=DecisionContext(routine_control=routine_control),
    )
    return ApprovalDesk(
        using,
        sessions.approvals,
        devices,
        rolodex_written=followers.check,
        execute_action=lambda card, stopped: execute_reviewed(
            card,
            replace(review_context, run_state=replace(review_context.run_state, stopped=stopped)),
        ),
        wake=wake,
        one_offs=one_offs,
    )


def _engine_jobs(
    using: Using,
    desk: ApprovalDesk,
    sessions: LiveSessions,
    rolodex: SideModel,
    *,
    look_every: float,
) -> EngineJobs:
    return EngineJobs(
        using,
        desk.published,
        lambda card: sessions.approvals.request(card.id),
        model=rolodex,
        look_every=look_every,
        sweep=lambda: _sweep(using, desk),
    )


def _sweep(using: Using, desk: ApprovalDesk) -> None:
    now = using.clock().timestamp()
    chat_approvals.expire(desk, using.database, now=now)
    message_files.drop_abandoned(using.database, now=now)


def _not_listening(device: OnTheLine, said: LineSaid, before: frozenset[str]) -> None: ...


def _background(
    using: Using,
    agent: Agent,
    sessions: LiveSessions,
    desk: ApprovalDesk,
    transport: openai_transport.OpenAITransport,
    language_model: config.LanguageModelConfig,
    learn_your_voice: bool,
) -> tuple[YourVoice, TeachingProcessor]:
    connection, providers, clock = using.database, using.providers, using.clock
    cloud_computer, effort = using.cloud_computer, language_model.effort
    _listen_cloud(connection, sessions, cloud_computer, clock)
    voice = YourVoice(
        Using(connection, providers, clock),
        transport,
        effort=effort.memory_upkeep,
        learns=learn_your_voice,
    )
    teaching = TeachingProcessor(
        connection,
        computer=cloud_computer,
        clock=clock,
        agent=agent,
        sessions=sessions,
        desk=desk,
    )
    return voice, teaching


def _lifetime(work: EngineWork):

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        await work.start()

        async def yield_runs() -> None:
            # Runs finish their steps before anything they use closes
            # (docs/adr/2026-10-25-atlas-keeps-its-own-durable-tasks.md).
            await work.stop(through=RESTART_YIELD)

        app.state.yield_runs = yield_runs
        try:
            yield
        finally:
            await work.stop()

    return lifespan


def _listen_cloud(
    connection: sqlite3.Connection,
    sessions: LiveSessions,
    cloud_computer: CloudComputer | None,
    clock: Clock,
) -> None:
    if cloud_computer is not None:
        cloud_computer.account(lambda usage: computer_costs.admit(connection, usage, clock))

        def publish_update(session_id: str, update: ComputerUpdate) -> None:
            if update.state in {"waiting_for_turn", "ready"}:
                tasks.resource_wait(connection, session_id, update.state == "waiting_for_turn")
            payload = computer_update(update)
            loop = asyncio.get_running_loop()
            loop.call_soon(sessions.publish, session_id, payload)
            owner = screen_control.teammate_owner_session(connection, session_id, update.task_id)
            if owner is not None and owner[0] != session_id:
                mirrored = (
                    payload if payload.task_id else payload.model_copy(update={"task_id": owner[1]})
                )
                loop.call_soon(sessions.publish, owner[0], mirrored)

        cloud_computer.listen(publish_update)
