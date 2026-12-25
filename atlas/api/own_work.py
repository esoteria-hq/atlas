"""The engine's services and everything it does on its own, as one list of concerns."""

import asyncio
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field, replace
from typing import Literal, get_args

from atlas import config, local_models
from atlas.api import (
    brief_delivery,
    brief_notes_moved,
    card_attention,
    chat_wakes,
    coding_job_cards,
    connect_cards,
    embedding_handlers,
    engine_stop,
    failed_yes_tries,
    finished_work_expiry,
    github_event_wakes,
    github_routines,
    lessons_review_offers,
    linear_events,
    llm_decider,
    retired_routine_sources,
    rolodex_envelopes,
    rolodex_overviews,
    routine_descriptions,
    routine_rewrites,
    saved_logins,
    screen_control,
    source_observers,
    task_recovery,
    teammate_routines,
    upkeep_jobs,
)
from atlas.api.approval_cards import ApprovalDesk
from atlas.api.approval_reveals import ApprovalReveals
from atlas.api.background_loops import BackgroundLoops
from atlas.api.card_endings import CardEndings
from atlas.api.coordinator import Coordinator
from atlas.api.custom_mcp import HostedMcp
from atlas.api.day_starters import RoundEnds
from atlas.api.engine_device import EngineDevice
from atlas.api.engine_jobs import LOOK_STALLS_AFTER, EngineJobs
from atlas.api.engine_work import PASSES, Concern, Every, EveryPass, Loop
from atlas.api.glance_prune import glance_concerns
from atlas.api.lessons_review import LessonsReview
from atlas.api.live_sessions import LiveSessions
from atlas.api.notification_settle import NotificationSettle
from atlas.api.page_changes import PageAccounts, PageChanges
from atlas.api.recordings import RecordingProcessor
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.api.rolodex_reading import RolodexReadings
from atlas.api.rounds import Rounds
from atlas.api.routine_guard import Environment, ExecutionConnection
from atlas.api.sign_ins import SignIns
from atlas.api.skill_review import SkillReview
from atlas.api.task_recovery import TaskRecovery, WaitingCards
from atlas.api.teaching_processor import TeachingProcessor
from atlas.api.tidy_up import TidyUp
from atlas.api.wake_queue import IDLE_HEARTBEAT_EVERY, WakeQueue
from atlas.api.write_up_parts import WriteUpReader
from atlas.approvals import onepassword_leases, secure_form_fills
from atlas.config_voice import meeting_speech_model, speech_model
from atlas.connections import campaign_opt_outs
from atlas.connections.instant_sources import InstantSources
from atlas.connections.reach import Using
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices
from atlas.harness.agent import Agent
from atlas.harness.memory_upkeep import MemoryUpkeep
from atlas.harness.openai_transport import OpenAITransport
from atlas.integrations.outbound_watchdog import Systemd, outbound_check, watchdog_for
from atlas.integrations.relay_broker import RelayBroker
from atlas.integrations.tavily import Tavily
from atlas.integrations.typesafe import Decider
from atlas.local_embeddings import LocalEmbeddingDownloads
from atlas.local_models import LocalModels
from atlas.local_tts import LocalTtsDownloads
from atlas.memory.store import convert_old_files
from atlas.proactive import guest_asks, next_check_wakes, routine_dispatch, trace_copy
from atlas.side_model import SideModel
from atlas.skills import catalog as skill_catalog
from atlas.speech_models import SPEAKER_LABELS, VOICE_DETECTOR, LocalModel
from atlas.store import (
    background_commands,
    cloud_secrets,
    comebacks,
    emergency_stop,
    execution_cards,
    how_much_moved,
    login_cards,
    lost_access,
    model_holds,
    open_item_checks,
    resumes,
    routine_recovery,
    stuck_fixes,
    subagent_reports,
    task_progress,
    tasks,
)
from atlas.store.vault import VaultUnavailable
from atlas.tools.page_vectors import PageVectors
from atlas.voice import cloud_stt, local_stt
from atlas.your_voice.learn import YourVoice

# The concerns only `atlas serve` runs.
type OwnWork = Literal[
    "rounds",
    "tidy_up",
    "rolodex_readings",
    "rolodex_envelopes",
    "memory_upkeep",
    "skill_review",
    "lessons_review",
    "page_changes",
    "rolodex_overviews",
    "day_starters",
    "trace_copy",
    "engine_files",
    "local_models",
    "page_vectors",
]
ALL_OWN_WORK: frozenset[OwnWork] = frozenset(get_args(OwnWork.__value__))

# The concern whose close is the restart yield
# (docs/adr/2026-10-25-atlas-keeps-its-own-durable-tasks.md).
RESTART_YIELD = "restart_yield"

# Seconds between retries of the campaign exclusions a provider hasn't removed yet.
EXCLUSIONS_EVERY = 5.0
LOCAL_MODELS_EVERY = 5.0
LOCAL_MODEL_DOWNLOAD_STALLS = 6 * 3600.0


@dataclass(frozen=True)
class Engine:
    """The engine's services and what its own work uses, built by `create_app`. `write_ups` is
    None unless briefs run; `instant` is None unless apps tell Atlas of changes; `decider` None
    reads the server's key. Stopping, it waits `restart_within` seconds for its runs' steps.
    `speech_downloads` is what it knows of its local speech models' downloads."""

    loops: BackgroundLoops
    using: Using
    agent: Agent
    sessions: LiveSessions
    devices: Devices
    desk: ApprovalDesk
    voice: YourVoice
    recordings: RecordingProcessor
    teaching: TeachingProcessor
    engine_jobs: EngineJobs
    web: Tavily | None
    side: SideModel
    transport: OpenAITransport
    language_model: config.LanguageModelConfig
    write_ups: WriteUpReader | None
    instant: InstantSources | None
    discover_mail: bool
    decider: Decider | None
    restart_within: float
    followers: RolodexFollowers
    hosted: HostedMcp
    sign_ins: SignIns
    speech_downloads: LocalModels = field(default_factory=LocalModels)
    embedding_downloads: LocalEmbeddingDownloads = field(default_factory=LocalEmbeddingDownloads)
    tts_downloads: LocalTtsDownloads = field(default_factory=LocalTtsDownloads)
    relay_broker: RelayBroker | None = None
    wake: WakeQueue | None = None
    close_ssh_nodes: Callable[[], Awaitable[None]] | None = None


# The service every piece of the engine's own work needs: its one-off tasks, which need in turn
# every service they use, so the work stops before any of them.
ONE_OFF_TASKS = "one_off_tasks"


def concerns(
    engine: Engine, work: Collection[OwnWork] = (), systemd: Systemd | None = None
) -> list[Concern]:
    """The engine's services, then every concern of its own work, with `work`'s optional ones and,
    given `systemd` (its watchdog, under a unit with `WatchdogSec=`), the outbound check that pings
    it; each starts after what it needs (`engine_work.start_order`)."""
    unknown = set(work) - ALL_OWN_WORK
    if unknown:
        raise ValueError(f"no such own work: {', '.join(sorted(unknown))}")
    using = engine.using
    recovery = TaskRecovery(
        engine.agent,
        engine.sessions,
        using.database,
        using.clock,
        using.cloud_computer,
        engine.web,
        using.providers,
        engine.devices,
        require_github_route=engine.instant is not None,
    )
    if engine.wake is not None:
        engine.wake.set_active_ids(recovery.active_ids)
    database, clock = using.database, using.clock
    own_work = [
        *_outbound_watchdog(engine, systemd),
        *_as_it_starts(engine),
        *_loops(engine),
        *_recovery_upkeep(engine, recovery),
        *_own_ticks(engine, frozenset(work)),
        _each_pass(
            "command_wakes",
            _unless_emergency_stopped(database, lambda now: tasks.wake_commands(database, now=now)),
        ),
        *_waiting_cards(engine),
        Concern(
            RESTART_YIELD,
            close=lambda: engine_stop.yield_runs(
                engine.agent, database, clock, within=engine.restart_within
            ),
        ),
        *_beside_recovery(engine, recovery, frozenset(work)),
        Concern(
            "ready_work",
            start=recovery.release_stuck_reads,
            cadence=EveryPass(_unless_emergency_stopped(database, recovery.take_up_ready)),
            close=recovery.close,
            needs=(RESTART_YIELD,),
        ),
    ]
    return [
        *_services(engine),
        *(replace(concern, needs=(*concern.needs, ONE_OFF_TASKS)) for concern in own_work),
    ]


def _services(engine: Engine) -> list[Concern]:
    using, agent = engine.using, engine.agent
    database, computer = using.database, using.cloud_computer

    def release_task_leases() -> None:
        tasks.release_owner(database, agent.owner, now=using.clock().timestamp())

    return [
        Concern("database", close=database.close),
        Concern("paid_clients", needs=("database",), close=lambda: _close_paid(engine)),
        Concern(
            "cloud_computer",
            needs=("database",),
            close=computer.aclose if computer is not None else None,
        ),
        Concern("providers", needs=("database",), close=using.providers.aclose),
        Concern("rolodex_followers", needs=("database",), close=engine.followers.aclose),
        Concern("desk", needs=("providers", "cloud_computer", "rolodex_followers")),
        Concern("ssh_nodes", needs=("database",), close=engine.close_ssh_nodes),
        Concern("your_voice_learning", needs=("providers",), close=engine.voice.aclose),
        Concern(
            "agent",
            needs=("providers", "cloud_computer", "paid_clients", "rolodex_followers", "desk"),
            close=agent.aclose,
        ),
        Concern("task_leases", needs=("agent",), close=release_task_leases),
        Concern("sessions", needs=("task_leases",), close=engine.sessions.aclose),
        Concern(
            "coding_job_cards",
            needs=("sessions",),
            start=lambda: coding_job_cards.publishing(engine.sessions),
            close=coding_job_cards.stop_publishing,
        ),
        Concern("model_relay", needs=("database", "agent")),
        Concern("recording_processor", needs=("database",)),
        Concern("custom_mcp", needs=("providers",), close=engine.hosted.close),
        Concern(
            ONE_OFF_TASKS,
            needs=("agent", "desk", "sessions", "recording_processor", "custom_mcp"),
            close=engine.loops.one_offs.aclose,
        ),
    ]


async def _close_paid(engine: Engine) -> None:
    if engine.web is not None:
        await engine.web.aclose()


def _as_it_starts(engine: Engine) -> list[Concern]:
    database, clock, jobs = engine.using.database, engine.using.clock, engine.engine_jobs
    bg, cat = engine.loops.one_offs.start, skill_catalog.catalog
    return [
        Concern("skill_catalog", start=lambda: bg("skill_catalog", asyncio.to_thread(cat))),
        Concern("old_memory_files", start=lambda: asyncio.to_thread(convert_old_files)),
        Concern("brief_notes_moved", start=lambda: brief_notes_moved.move(database)),
        Concern(
            "how_much_moved",
            start=lambda: how_much_moved.move(clock().timestamp()),
            needs=("old_memory_files",),
        ),
        Concern(
            "eager_offer",
            start=lambda: lessons_review_offers.eager(
                database,
                clock().timestamp(),
                lambda card: engine.sessions.approvals.request(card.id),
            ),
            needs=("how_much_moved", "sessions"),
        ),
        Concern("your_voice", start=lambda: _voice_starts(engine.voice)),
        Concern("cloud_secrets", start=lambda: _remember_cloud_secrets(database)),
        Concern("desk_carry_on", start=lambda: engine.desk.carry_on()),
        Concern(
            "cut_off_logins",
            start=lambda: saved_logins.recover_cut_off(database, clock().timestamp()),
        ),
        Concern(
            "engine_jobs",
            start=lambda: jobs.wake(),
            cadence=Every(
                lambda: jobs.look_every,
                jobs.look,
                failed="the engine's jobs failed to run",
                stalls_after=LOOK_STALLS_AFTER,
            ),
        ),
        Concern("recordings", start=lambda: engine.recordings.recover()),
        Concern(
            "comeback_hand_backs",
            start=lambda: comebacks.hand_back_left(database, now=clock().timestamp()),
        ),
    ]


def _loops(engine: Engine) -> list[Concern]:
    agent, using, side = engine.agent, engine.using, engine.side
    database, providers, clock = using.database, using.providers, using.clock
    own = ExecutionConnection(database, agent, Environment(clock, using.cloud_computer, providers))
    instant, write_ups = engine.instant, engine.write_ups
    return [
        Concern("financial_research", cadence=Loop(lambda: _financial_research(engine))),
        *_screen_concerns(engine),
        Concern(
            "teaching",
            cadence=Loop(lambda: engine.teaching.watch()),
            close=lambda: engine.teaching.close(),
        ),
        Concern("task_recovery", cadence=PASSES),
        Concern(
            "linear_events",
            cadence=Loop(
                lambda: linear_events.recover(
                    agent,
                    database,
                    providers,
                    clock,
                    engine.decider
                    or (lambda: llm_decider.decider_from_config(database, clock, side)),
                )
            ),
        ),
        Concern(
            "github_routines",
            cadence=Every(
                lambda: _github_wait(engine.wake),
                lambda: github_routines.look(agent, own, clock),
                failed="following GitHub's routines failed; the next look tries again",
                wake_on_event=engine.wake is not None,
            ),
        ),
        Concern("routine_rewrites", cadence=Loop(lambda: routine_rewrites.follow(own, side))),
        Concern(
            "routine_descriptions", cadence=Loop(lambda: routine_descriptions.follow(own, side))
        ),
        *_relay_concerns(engine),
        *(
            [
                Concern(
                    "source_observers",
                    cadence=Loop(
                        lambda: source_observers.watch(
                            agent,
                            using,
                            engine.devices,
                            instant,
                            engine.discover_mail,
                            loops=engine.loops,
                            side=side,
                            decider=engine.decider
                            or (lambda: llm_decider.decider_from_config(database, clock, side)),
                        ),
                        passes=False,
                    ),
                )
            ]
            if instant
            else []
        ),
        *(
            [
                Concern(
                    "briefs",
                    cadence=Loop(
                        lambda: brief_delivery.recover(agent, database, clock, providers, write_ups)
                    ),
                    close=write_ups.aclose,
                )
            ]
            if write_ups
            else []
        ),
        Concern("waiting_chats", start=lambda: agent.name_waiting_chats()),
        Concern("warm_side_calls", start=lambda: agent.warm_side_calls()),
    ]


def _screen_concerns(engine: Engine) -> list[Concern]:
    using, agent = engine.using, engine.agent
    database, clock, computer = using.database, using.clock, using.cloud_computer
    hand_back = screen_control.HandBackUsing(database, engine.desk, agent)
    concerns = [
        Concern(
            "hand_over_expiry",
            cadence=Every(
                lambda: screen_control.EXPIRE_LOOK_SECONDS,
                lambda: screen_control.expire_hand_overs(hand_back, computer, clock),
                failed="expiring timed-out screen hand-overs failed; the next look tries again",
            ),
        )
    ]
    if computer is None:
        return concerns
    return [
        Concern("computer_stages", cadence=Loop(computer.follow_broker, passes=False)),
        Concern(
            "closed_windows",
            cadence=Every(
                lambda: screen_control.CLOSED_WINDOW_LOOK_SECONDS,
                lambda: screen_control.hand_back_closed_windows(hand_back, computer, clock),
                failed="handing back the windows the user closed failed; the next look tries again",
            ),
        ),
        *concerns,
    ]


def _github_wait(wake: WakeQueue | None) -> float:
    if wake is not None and github_routines.LOOK_EVERY >= 1.0:
        return IDLE_HEARTBEAT_EVERY
    return github_routines.LOOK_EVERY


def _relay_concerns(engine: Engine) -> list[Concern]:
    relay = engine.relay_broker
    if relay is None:
        return []
    return [
        Concern(
            "webhook_relay",
            cadence=Loop(relay.run, passes=False),
            close=relay.close,
        )
    ]


def _outbound_watchdog(engine: Engine, systemd: Systemd | None) -> list[Concern]:
    """Under systemd's watchdog: Forget everything doesn't pause it, or systemd would restart the
    engine midway."""
    if systemd is None:
        return []
    using = engine.using
    watchdog = watchdog_for(systemd, using.providers, using.clock, outbound_check())
    return [
        Concern(
            "outbound_watchdog",
            needs=("providers",),
            cadence=Every(
                lambda: watchdog.settings.every,
                watchdog.check,
                failed="the outbound check failed; the next one tries again",
                pauses=False,
            ),
        )
    ]


def _recovery_upkeep(engine: Engine, recovery: TaskRecovery) -> list[Concern]:
    agent, sessions, desk = engine.agent, engine.sessions, engine.desk
    database = engine.using.database
    return [
        _each_pass(
            "heartbeat",
            lambda now: tasks.heartbeat(
                database, agent.owner, now=now, active_ids=recovery.active_ids()
            ),
        ),
        _each_pass(
            "subagent_reports", lambda now: subagent_reports.wake_parents(database, now=now)
        ),
        _each_pass("background_commands", lambda now: background_commands.wake(database, now=now)),
        _each_pass("coding_jobs", lambda now: chat_wakes.coding_job_ends(agent, database, now=now)),
        _each_pass("github_events", lambda now: github_event_wakes.wake(agent, database, now=now)),
        _each_pass(
            "task_progress",
            _unless_emergency_stopped(database, lambda now: task_progress.wake(database, now=now)),
        ),
        _each_pass("model_holds", lambda now: model_holds.try_again(database, now=now)),
        _each_pass("warm_chats", lambda _now: agent.warm_chats.sweep_idle()),
        _each_pass(
            "resumes",
            _unless_emergency_stopped(database, lambda now: resumes.resume_due(database, now)),
        ),
        _each_pass("card_attention", lambda now: card_attention.wake(database, now, desk)),
        _each_pass("failed_yeses", lambda now: failed_yes_tries.try_due(database, desk, now)),
        _each_pass("stuck_fixes", lambda now: stuck_fixes.connected(database, now)),
        _each_pass("login_cards", lambda _now: login_cards.signed_in(database)),
        _each_pass("secure_form_fills", lambda _now: secure_form_fills.drop_ended(database)),
        _each_pass("onepassword_leases", onepassword_leases.active_count),
        _each_pass("lost_access", lambda now: lost_access.resume(database, now)),
        _each_pass(
            "connected_carry_on",
            _unless_emergency_stopped(
                database,
                lambda now: connect_cards.carry_on_connected(agent, sessions, database, now),
            ),
        ),
        _each_pass("execution_cards", lambda now: execution_cards.deliver_due(database, now)),
        _each_pass("teammate_routines", teammate_routines.pass_for(agent, sessions, database)),
        _each_pass("routine_runs_expire", lambda now: routine_recovery.expire(database, now)),
        _each_pass(
            "routine_runs_wake",
            _unless_emergency_stopped(database, lambda now: routine_recovery.wake(database, now)),
        ),
        _each_pass(
            "open_item_controls", lambda now: open_item_checks.align_controls(database, now)
        ),
        _each_pass(
            "retired_routine_sources",
            lambda now: retired_routine_sources.reconcile(agent, database, now),
        ),
        _each_pass(
            "scheduler",
            _unless_emergency_stopped(
                database, lambda now: routine_dispatch.tick(agent, database, now)
            ),
        ),
        _each_pass(
            "next_checks",
            _unless_emergency_stopped(
                database,
                lambda now: next_check_wakes.start_due(
                    agent, database, now, own_turn=chat_wakes.own_turn
                ),
            ),
        ),
        _each_pass(
            "guest_asks",
            _unless_emergency_stopped(
                database,
                lambda now: guest_asks.ask_due(agent, database, now, own_turn=chat_wakes.own_turn),
            ),
        ),
    ]


def _own_ticks(engine: Engine, work: frozenset[OwnWork]) -> list[Concern]:
    agent, database, devices = engine.agent, engine.using.database, engine.devices
    optional: list[Concern] = []
    if "engine_files" in work:
        optional.append(Concern("engine_files", cadence=EveryPass(EngineDevice(devices).tick)))
    if "rounds" in work:
        optional.append(Concern("rounds", cadence=EveryPass(Rounds(agent, database, devices).tick)))
    if "day_starters" in work:
        ends = RoundEnds(database, engine.side, engine.loops.one_offs)
        optional.append(Concern("day_starters", cadence=EveryPass(ends.tick)))
    coord = Coordinator(agent, database, engine.sessions)
    ticks = [
        Concern(
            "approval_reveals", cadence=EveryPass(ApprovalReveals(database, engine.sessions).tick)
        ),
        *optional,
        Concern("coordinator", cadence=EveryPass(coord.tick)),
        Concern("notification_settle", cadence=EveryPass(NotificationSettle(agent, database).tick)),
        Concern("card_endings", cadence=EveryPass(CardEndings(agent, database, engine.desk).tick)),
    ]
    if "tidy_up" in work:
        ticks.append(Concern("tidy_up", cadence=EveryPass(TidyUp(agent, database).tick)))
    if "rolodex_readings" in work:
        readings = RolodexReadings(agent, database, devices)
        ticks.append(Concern("rolodex_readings", cadence=EveryPass(readings.tick)))
    ticks.extend(glance_concerns(database))
    if "page_changes" in work:
        using = engine.using
        accounts = PageAccounts(
            using.clock,
            using.cloud_computer,
            engine.desk,
            using.providers,
            engine.sign_ins,
            devices,
        )
        changes = PageChanges(
            database,
            engine.sessions,
            agent=agent,
            accounts=accounts,
            connection_changed=engine.sessions.approvals.refresh,
        )
        ticks.append(Concern("page_changes", cadence=Loop(changes.follow), close=changes.close))
    if "rolodex_overviews" in work:
        using = engine.using
        writer = rolodex_overviews.Writer(
            engine.side, using.database, using.clock, engine.followers.check
        )
        ticks.append(
            Concern("rolodex_overviews", cadence=Loop(lambda: rolodex_overviews.follow(writer)))
        )
    return [
        *ticks,
        *_upkeep_jobs(engine, work),
        *_trace_copy(engine, work),
        *_local_models(engine, work),
        *_page_vectors(engine, work),
    ]


def _upkeep_jobs(engine: Engine, work: frozenset[OwnWork]) -> list[Concern]:
    using, effort = engine.using, engine.language_model.effort.memory_upkeep
    jobs: list[Concern] = []
    if "memory_upkeep" in work:
        upkeep = MemoryUpkeep(using.database, engine.transport, effort=effort, clock=using.clock)
        jobs.append(upkeep_jobs.concern("memory_upkeep", upkeep_jobs.memory_upkeep(using, upkeep)))
    if "skill_review" in work:
        review = SkillReview(using.database, engine.transport, effort=effort, clock=using.clock)
        jobs.append(upkeep_jobs.concern("skill_review", upkeep_jobs.skill_review(using, review)))
    if "lessons_review" in work:
        model = replace(engine.side, effort=effort)
        lessons = LessonsReview(
            using.database,
            model,
            clock=using.clock,
            shown_to_user=lambda card: engine.sessions.approvals.request(card.id),
        )
        jobs.append(
            upkeep_jobs.concern("lessons_review", upkeep_jobs.lessons_review(using, lessons))
        )
    return jobs


def _local_models(engine: Engine, work: frozenset[OwnWork]) -> list[Concern]:
    if "local_models" not in work:
        return []
    chosen = speech_model()
    heard_here: list[LocalModel] = [
        model for model in (chosen, meeting_speech_model()) if isinstance(model, LocalModel)
    ]
    if heard_here:
        heard_here.append(SPEAKER_LABELS)
    if isinstance(chosen, LocalModel):
        heard_here.append(VOICE_DETECTOR)
    local_models.drop_unfinished(*heard_here)
    devices, clock, models = engine.devices, engine.using.clock, engine.speech_downloads
    database, embeddings, tts = (
        engine.using.database,
        engine.embedding_downloads,
        engine.tts_downloads,
    )
    warmed: set[tuple[str, bool]] = set()
    warmed_embeddings: set[str] = set()

    async def look() -> None:
        await embedding_handlers.keep_ready(database, embeddings, warmed_embeddings)
        current = speech_model()
        if not isinstance(current, LocalModel):
            return
        desktop_on_line = bool(devices.on_line() - {ENGINE_DEVICE_ID})
        for model in (current, VOICE_DETECTOR):
            await models.keep_ready(model, desktop_on_line=desktop_on_line, now=clock().timestamp())
        if local_models.on_disk(current) is not None:
            ready = (current.id, local_models.on_disk(VOICE_DETECTOR) is not None)
            if ready not in warmed:
                warmed.add(ready)
                await local_stt.warm_up(current)
        await models.keep_ready(
            SPEAKER_LABELS, desktop_on_line=desktop_on_line, now=clock().timestamp()
        )

    async def stop_downloads() -> None:
        await asyncio.gather(local_stt.close(), cloud_stt.close(), embeddings.stop(), tts.stop())

    return [
        Concern(
            "local_models",
            cadence=Every(
                lambda: LOCAL_MODELS_EVERY,
                look,
                failed="keeping the local speech model ready failed; the next look tries again",
                stalls_after=LOCAL_MODEL_DOWNLOAD_STALLS,
            ),
            close=stop_downloads,
        ),
    ]


def _page_vectors(engine: Engine, work: frozenset[OwnWork]) -> list[Concern]:
    if "page_vectors" not in work:
        return []
    vectors = PageVectors(engine.using.database)
    return [
        Concern(
            "page_vectors",
            cadence=Every(
                vectors.wait,
                vectors.look,
                failed="embedding the Rolodex's pages for search failed; a later look tries again",
            ),
        )
    ]


def _trace_copy(engine: Engine, work: frozenset[OwnWork]) -> list[Concern]:
    if "trace_copy" not in work:
        return []
    copy, using = trace_copy.copier(), engine.using
    return [
        Concern(
            "trace_copy",
            cadence=Every(
                lambda: trace_copy.EVERY,
                lambda: copy(using),
                failed="copying Traces to Langfuse failed; the next copy tries again",
            ),
        )
    ]


def _waiting_cards(engine: Engine) -> list[Concern]:
    waiting = WaitingCards(engine.using.database, engine.sessions)
    return [
        Concern("reviews", cadence=EveryPass(waiting.reviews)),
    ]


def _beside_recovery(
    engine: Engine, recovery: TaskRecovery, work: frozenset[OwnWork]
) -> list[Concern]:
    using = Using(engine.using.database, engine.using.providers, engine.using.clock)
    beside = [
        Concern(
            "cloud_upkeep",
            cadence=Every(
                lambda: task_recovery.UPKEEP_EVERY,
                recovery.cloud_upkeep,
                failed="the cloud computer's upkeep failed; the next pass tries again",
            ),
        ),
        Concern(
            "campaign_exclusions",
            cadence=Every(
                lambda: EXCLUSIONS_EVERY,
                lambda: campaign_opt_outs.retry(using),
                failed="reconciling campaign exclusions failed",
            ),
        ),
        Concern(
            "finished_work_expiry",
            cadence=Loop(
                lambda: finished_work_expiry.keep_expiring(
                    engine.agent,
                    engine.sessions,
                    using.database,
                    using.clock,
                    engine.using.cloud_computer,
                    using,
                ),
                stalls_after=2 * finished_work_expiry.EVERY,
            ),
        ),
    ]
    if "rolodex_envelopes" in work:
        beside.append(
            Concern("rolodex_envelopes", cadence=Loop(lambda: rolodex_envelopes.follow(using)))
        )
    return [replace(concern, needs=(RESTART_YIELD,)) for concern in beside]


def _each_pass(name: str, tick: Callable[[float], object]) -> Concern:
    return Concern(name, cadence=EveryPass(tick))


def _unless_emergency_stopped(
    database: sqlite3.Connection, tick: Callable[[float], object]
) -> Callable[[float], object]:
    def guarded(now: float) -> object:
        if emergency_stop.is_active(database):
            return None
        return tick(now)

    return guarded


def _voice_starts(voice: YourVoice) -> None:
    voice.bind(asyncio.get_running_loop())
    voice.refresh_if_due()


async def _financial_research(engine: Engine) -> None:
    from atlas.api.financial import recover

    using = engine.using
    await recover(engine.agent, using.database, using.clock, engine.sessions)


def _remember_cloud_secrets(database: sqlite3.Connection) -> None:
    try:
        cloud_secrets.environment(database)
    except VaultUnavailable:
        logging.getLogger(__name__).warning(
            "the saved secrets can't be opened: the Vault is unavailable"
        )
