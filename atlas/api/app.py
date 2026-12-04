"""FastAPI app factory for one profile's API."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator, Callable, Collection
from contextlib import asynccontextmanager

from fastapi import FastAPI
from openai import AsyncOpenAI

from atlas import config, credential_logging
from atlas.api import (
    chat_approvals,
    chat_wakes,
    connect_cards,
    device_bootstrap,
    engine_stop,
    mcp_app_cards,
    routine_controls,
    saved_logins,
    secret_requests,
    secure_forms,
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
from atlas.api.custom_mcp import HostedMcp
from atlas.api.engine_jobs import EngineJobs
from atlas.api.engine_work import EngineWork
from atlas.api.event_buffers import EventBuffers
from atlas.api.live_sessions import LiveSessions
from atlas.api.mac_route_ws import MacRouteTiming
from atlas.api.model_relay import add_model_relay_routes
from atlas.api.own_work import RESTART_YIELD, Engine, OwnWork, concerns
from atlas.api.paid_tools import account_web
from atlas.api.plan_named import RemembersPlan
from atlas.api.proposed_cards import DeskCards
from atlas.api.recordings import RecordingProcessor
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.api.shares import add_share_routes
from atlas.api.sign_in_name import RemembersSignInName
from atlas.api.sign_ins import SignIns
from atlas.api.teaching_processor import TeachingProcessor
from atlas.api.wake_catch_up import SleepGauge, local_sleep_gauge
from atlas.api.write_up_parts import WriteUpReader
from atlas.api.ws import Accounts, websocket_router
from atlas.approvals.approvals import settle_interrupted
from atlas.compose.compose import Composer
from atlas.config_voice import meeting_transcription
from atlas.connections.instant_sources import InstantSources
from atlas.connections.reach import Using
from atlas.devices.devices import Devices, LineSaid, OnTheLine
from atlas.harness import openai_transport, run_record
from atlas.harness.agent import Agent, Clock, utc_now
from atlas.integrations.blitz import Blitz, blitz_from_config
from atlas.integrations.cloud_computer import (
    CloudComputer,
    ComputerUpdate,
    cloud_computer_from_config,
)
from atlas.integrations.cloud_computer_tunnel import TunnelOpener, tunnel_from_config
from atlas.integrations.deepgram import Transcriber, deepgram_from_config
from atlas.integrations.outbound_watchdog import Systemd
from atlas.integrations.providers import Providers, providers_from_config
from atlas.integrations.route_broker import RouteBroker
from atlas.integrations.tavily import Tavily, tavily_from_config
from atlas.integrations.typesafe import Decider
from atlas.memory.store import MemoryStore
from atlas.one_off_tasks import OneOffTasks
from atlas.side_model import SideModel
from atlas.store import (
    allowances,
    computer_costs,
    db,
    message_files,
    tasks,
    traces,
    vault,
)
from atlas.store.approvals import Card
from atlas.store.event_numbers import StoredEventNumbers
from atlas.tools.action_evidence import inspect_action
from atlas.tools.action_review import execute as execute_reviewed
from atlas.tools.action_review import prepare as prepare_review
from atlas.tools.registry import Delegator, JsonObject, ToolContext
from atlas.voice.local_meeting_stt import ParakeetMeetings
from atlas.voice.meeting_stt import DeepgramMeetings, MeetingTranscriber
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
    blitz: Blitz | None = None,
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
    sleep_gauge: SleepGauge | None = None,
) -> FastAPI:
    """Build a migrated profile API; configuration supplies missing collaborators (`decider`, the
    Decision model). With `observe_sources`, each app that tells Atlas of a change is set up through
    `route_broker` (the server's, by default) as the user connects it and at every start. `own_work`
    names the optional concerns of its own work it runs (`atlas serve`: all; `api.own_work`), and
    `systemd` the watchdog it pings, `sleep_gauge` the kernel's count of sleep (`wake_catch_up`).
    Stopping, it waits `restart_within` seconds for its steps."""
    connection = _profile_database(clock().timestamp())
    link_name, profile = profile or config.link_name(), profile or config.profile_name()
    providers = providers or providers_from_config()
    cloud_computer = cloud_computer or cloud_computer_from_config()
    paid = (_web(web, connection), blitz or blitz_from_config())
    sessions = _live_sessions(connection, clock, event_buffers)
    devices = Devices(connection, clock)
    loops = BackgroundLoops()
    one_offs = loops.one_offs
    recordings = RecordingProcessor(connection, meeting_transcriber or _meeting_stt(), one_offs)
    followers = RolodexFollowers(loops, check_every=rolodex_check_every)
    using = Using(connection, providers, clock, cloud_computer=cloud_computer)

    async def routine_control(tool: str, args: JsonObject, context: ToolContext) -> str:
        # A routine change the user allowed on its card runs through the same controls as a run's.
        return await routine_controls.invoke(agent, accounts, tool, args, context)

    def wake(cards: list[Card]) -> None:
        # A chat card's settled outcome, or a card group press's, carries its chat on.
        chat_wakes.wake(agent, connection, cards, now=clock().timestamp())

    desk = _desk(using, sessions, devices, followers, routine_control, wake, one_offs)
    clients, language_model, transport = _model(openai, language_model, profile, connection)
    agent = _agent(
        using,
        clients,
        language_model,
        profile,
        sessions,
        devices,
        followers,
        desk,
        paid,
        transcriber or deepgram_from_config(),
        routine_control,
        one_offs,
    )
    voice, teaching = _background(
        using, agent, sessions, desk, transport, language_model, learn_your_voice
    )
    instant = _instant(using, route_broker, one_offs) if observe_sources else None
    side, write_ups = _side_work(using, transport, language_model, run_briefs, one_offs)
    engine = Engine(
        loops,
        using,
        agent,
        sessions,
        devices,
        desk,
        voice,
        recordings,
        teaching,
        _engine_jobs(using, desk, sessions, side, look_every=look_every),
        paid[0],
        side,
        transport,
        language_model,
        write_ups,
        instant,
        discover_mail,
        decider,
        restart_within,
        followers,
        paid[1],
        HostedMcp(connection, providers, clock, link_name),
        (sign_ins := _sign_ins(using, link_name, voice, instant, sessions)),
        sleep_gauge or local_sleep_gauge(),
    )
    app = _app(EngineWork(loops, concerns(engine, own_work, systemd), clock))
    heard = device_bootstrap.listener(using, _not_listening) if observe_sources else _not_listening
    http_routes(app, using, speech_to_text, recordings, devices, heard, sign_ins, loops)
    mac_route(app, mac_tunnel or tunnel_from_config(), cloud_computer, devices, mac_route_timing)
    accounts = _accounts(app, sign_ins, side, engine)
    add_model_relay_routes(app, connection, clients[0], language_model, profile, clock)
    _websocket(app, engine, accounts)
    return app


def _meeting_stt() -> MeetingTranscriber:
    return DeepgramMeetings() if meeting_transcription() == "deepgram" else ParakeetMeetings()


def _websocket(app: FastAPI, engine: Engine, accounts: Accounts) -> None:
    """The desktop's socket, Compose beside the chat."""
    agent, database = engine.agent, engine.using.database
    composer = Composer(agent, database, engine.using.clock)
    socket = (agent, composer, engine.voice, engine.sessions, database, accounts, engine.devices)
    app.include_router(websocket_router(*socket, engine.followers, engine.loops))


def _instant(
    using: Using, route_broker: RouteBroker | None, one_offs: OneOffTasks
) -> InstantSources:
    """The apps that tell Atlas of changes, set up through `route_broker` (the server's, by
    default)."""
    return InstantSources(using, route_broker or RouteBroker(), one_offs)


def _side_work(
    using: Using,
    transport: openai_transport.OpenAITransport,
    language_model: config.LanguageModelConfig,
    run_briefs: bool,
    one_offs: OneOffTasks,
) -> tuple[SideModel, WriteUpReader | None]:
    """The side model and the meetings' write-ups it reads (with `run_briefs`)."""
    side = SideModel(transport, language_model.effort.rolodex)
    write_ups = WriteUpReader(using.database, side, using.clock, one_offs) if run_briefs else None
    return side, write_ups


def _live_sessions(
    connection: sqlite3.Connection, clock: Clock, event_buffers: EventBuffers | None
) -> LiveSessions:
    """The sessions' live clients, numbering their events, knowing each card they were shown and
    hearing each saved login row change."""
    sessions = LiveSessions(
        event_buffers,
        numbers=StoredEventNumbers(connection),
        proposed=proposed_by(connection, clock),
        work_cards=work_cards_by(connection, clock),
        connect_asked=connect_cards.asked_by(connection),
        form_asked=secure_forms.asked_by(connection),
        app_shown=mcp_app_cards.asked_by(connection),
        secret_asked=secret_requests.asked_by(connection),
        turn_facts=turn_states.facts_by(connection),
        clock=clock,
    )
    sessions.approvals = CardPublications(connection, sessions, clock)
    saved_logins.publishing(connection, sessions)
    return sessions


def _sign_ins(
    using: Using,
    profile: str,
    voice: YourVoice,
    instant: InstantSources | None,
    sessions: LiveSessions,
) -> SignIns:
    """Sign-ins, each connect telling the voice learner (`YourVoice.connected`) and setting up
    the app's notices."""

    def connected(connection_id: str) -> None:
        voice.connected(connection_id)
        sessions.approvals.refresh()
        if instant:
            instant.connected(connection_id)

    return SignIns(
        using.database, using.providers, profile=profile, clock=using.clock, on_connected=connected
    )


def _accounts(app: FastAPI, sign_ins: SignIns, rolodex: SideModel, engine: Engine) -> Accounts:
    """The source and admin-link routes on `app`, the name of the Account the user signed in with
    kept, and the user's accounts the socket serves."""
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
    sign_ins.custom_finish = hosted.finish
    return Accounts(
        providers,
        sign_ins,
        admin_links,
        engine.desk,
        clock,
        rolodex,
        engine.recordings,
        using.cloud_computer,
        engine.teaching,
        instant,
        hosted,
    )


def _app(work: EngineWork) -> FastAPI:
    """The API, starting and stopping `work` for its lifetime (`app.state.engine_work`)."""
    app = FastAPI(title="Atlas", lifespan=_lifetime(work))
    app.state.engine_work = work
    return app


def _agent(
    using: Using,
    clients: tuple[AsyncOpenAI | None, AsyncOpenAI | None],
    language_model: config.LanguageModelConfig,
    profile: str,
    sessions: LiveSessions,
    devices: Devices,
    followers: RolodexFollowers,
    desk: ApprovalDesk,
    paid_clients: tuple[Tavily | None, Blitz | None],
    transcriber: Transcriber | None,
    routine_control: Delegator,
    one_offs: OneOffTasks,
) -> Agent:
    """The profile's agent: every run's model calls through the first of `clients`, Auto Review's
    through the second, its tools handed the providers, Devices, the cloud computer and the
    clients of the server's paid services (web search, Atlas's lookups), its titles written as
    one-off tasks (`one_offs`) and published to the session's clients."""
    openai, reviewer = clients
    web, blitz = paid_clients
    cloud_computer = using.cloud_computer
    return Agent(
        using.database,
        openai,
        language_model=language_model,
        profile=profile,
        clock=using.clock,
        on_title=lambda sid, title: sessions.publish(sid, SessionTitlePayload(title=title)),
        providers=using.providers,
        devices=devices,
        cloud_computer=cloud_computer,
        web=web,
        blitz=blitz,
        transcriber=transcriber,
        after_run=cloud_computer.release if cloud_computer is not None else None,
        turn_ended=desk.turn_ended,
        card_desk=DeskCards(followers, desk),
        prepare_review=prepare_review,
        inspect_action=inspect_action,
        routine_control=routine_control,
        reviewer_openai=reviewer,
        one_offs=one_offs,
    )


def _profile_database(now: float) -> sqlite3.Connection:
    """The migrated profile database, what the last process left going settled: its cards and
    orders, and, killed, its runs, their model calls and the holds on spending they made; with
    credentials kept out of the logs and primed first, the Vault's saved passwords among them."""
    from atlas.integrations.tokens import prime_credentials

    credential_logging.install()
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
) -> tuple[
    tuple[AsyncOpenAI | None, AsyncOpenAI | None],
    config.LanguageModelConfig,
    openai_transport.OpenAITransport,
]:
    """The model the profile runs on: its client and Auto Review's, the client and settings
    given, else config's, and the transport its side calls (the LLM wiki, the Rolodex, your
    voice) go through."""
    # Auto Review's model, on its own line of models.yaml; a client given is every model's.
    reviewer = openai or openai_transport.client_from_config(config.reviewer_model().model)
    language_model = language_model or config.language_model()
    openai = openai or openai_transport.client_from_config(language_model.model)
    transport = openai_transport.OpenAITransport(
        openai, model=language_model.model, profile=profile, database=connection
    )
    return (openai, reviewer), language_model, transport


def _web(web: Tavily | None, connection: sqlite3.Connection) -> Tavily | None:
    """The web search given, else the one config names, its spending accounted."""
    web = web or tavily_from_config()
    if web:
        account_web(web, connection)
    return web


def _desk(
    using: Using,
    sessions: LiveSessions,
    devices: Devices,
    followers: RolodexFollowers,
    routine_control: Delegator,
    wake: Callable[[list[Card]], None],
    one_offs: OneOffTasks,
) -> ApprovalDesk:
    """The desk taking the rep's decisions, carrying out reviewed actions with the tools'
    context a run would have, each as a one-off task (`one_offs`)."""
    review_context = ToolContext(
        session_id="",
        memory=MemoryStore(),
        database=using.database,
        providers=using.providers,
        devices=devices,
        cloud_computer=using.cloud_computer,
        clock=using.clock,
        routine_control=routine_control,
    )
    return ApprovalDesk(
        using,
        sessions.approvals,
        devices,
        rolodex_written=followers.check,
        execute_action=lambda card: execute_reviewed(card, review_context),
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
    """Each look's chores: chat approval cards that expired, and uploads no message took."""
    now = using.clock().timestamp()
    chat_approvals.expire(desk, using.database, now=now)
    message_files.drop_abandoned(using.database, now=now)


def _not_listening(device: OnTheLine, said: LineSaid, before: frozenset[str]) -> None:
    """Nothing in the engine waits on what a Device's line says beyond the source bootstraps."""


def _background(
    using: Using,
    agent: Agent,
    sessions: LiveSessions,
    desk: ApprovalDesk,
    transport: openai_transport.OpenAITransport,
    language_model: config.LanguageModelConfig,
    learn_your_voice: bool,
) -> tuple[YourVoice, TeachingProcessor]:
    """Build profile background processors, the cloud computer's progress published to the
    sessions' clients (`_listen_cloud`); teaching follows its recordings on the cloud computer and
    starts Atlas learning from a finished one in its chat."""
    connection, providers, clock = using.database, using.providers, using.clock
    cloud_computer, effort = using.cloud_computer, language_model.effort
    _listen_cloud(connection, sessions, cloud_computer)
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
    """The engine's services and its own work for its lifetime (`own_work`, run by
    `engine_work`): each starts after what it needs and closes before it."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        await work.start()

        async def yield_runs() -> None:
            # Nothing new is taken up; the runs going finish their steps before anything they
            # use closes (docs/adr/2026-10-25-atlas-keeps-its-own-durable-tasks.md).
            await work.stop(through=RESTART_YIELD)

        # `atlas serve` calls it before uvicorn closes any connection (`engine_stop.serve`).
        app.state.yield_runs = yield_runs
        try:
            yield
        finally:
            await work.stop()

    return lifespan


def _listen_cloud(
    connection: sqlite3.Connection, sessions: LiveSessions, cloud_computer: CloudComputer | None
) -> None:
    """Account computer admission and publish progress after the request answer."""
    if cloud_computer is not None:
        cloud_computer.account(lambda usage: computer_costs.admit(connection, usage))

        # On the loop's next turn: an update a request caused (take over) follows its answer.
        def publish_update(session_id: str, update: ComputerUpdate) -> None:
            if update.state in {"waiting_for_turn", "ready"}:
                tasks.resource_wait(connection, session_id, update.state == "waiting_for_turn")
            asyncio.get_running_loop().call_soon(
                sessions.publish, session_id, computer_update(update)
            )

        cloud_computer.listen(publish_update)
