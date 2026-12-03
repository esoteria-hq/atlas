"""The engine's services and everything it does on its own, as one list of concerns
(`concerns`), for `engine_work` to start each after what it needs and close each before: first the
services the work and the requests share (the database, the clients, the sessions, the agent, the
one-off background tasks, `_services`), then the work, which needs them: the chores as it starts,
its loops, each step of the pass loop in order (task recovery's upkeep, Atlas's rounds, the
Coordinator, ready work taken up last) with the memory upkeep's, the skill review's and the Lessons
review's jobs looked for beside them and the copy of Traces to the user's Langfuse, the restart
yield, and the loops that stop with task recovery before it, which need it. `OwnWork` names
the concerns only `atlas serve` runs, which tests ask for one by one."""

import asyncio
import logging
import sqlite3
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from typing import Literal, get_args

from atlas import config
from atlas.api import (
    brief_delivery,
    brief_notes_moved,
    card_attention,
    chat_wakes,
    coding_job_cards,
    connect_cards,
    engine_stop,
    engine_work,
    failed_yes_tries,
    finished_work_expiry,
    github_event_wakes,
    github_routines,
    lessons_review_offers,
    linear_events,
    retired_routine_sources,
    rolodex_envelopes,
    rolodex_overviews,
    routine_descriptions,
    routine_rewrites,
    source_observers,
    task_recovery,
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
from atlas.api.glance_prune import GlancePrune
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
from atlas.api.wake_catch_up import SleepGauge, WakeCatchUp
from atlas.api.write_up_parts import WriteUpReader
from atlas.approvals import secure_form_fills
from atlas.connections import campaign_opt_outs
from atlas.connections.instant_sources import InstantSources
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent
from atlas.harness.memory_upkeep import MemoryUpkeep
from atlas.harness.openai_transport import OpenAITransport
from atlas.integrations.blitz import Blitz
from atlas.integrations.outbound_watchdog import Systemd, outbound_check, watchdog_for
from atlas.integrations.tavily import Tavily
from atlas.integrations.typesafe import Decider, typesafe_from_config
from atlas.memory.store import convert_old_files
from atlas.proactive import guest_asks, next_check_wakes, scheduler, trace_copy
from atlas.side_model import SideModel
from atlas.skills import catalog as skill_catalog
from atlas.store import (
    background_commands,
    cloud_secrets,
    comebacks,
    execution_cards,
    how_much_moved,
    login_cards,
    lost_access,
    model_holds,
    open_item_checks,
    resumes,
    routine_recovery,
    saved_login_rows,
    stuck_fixes,
    subagent_reports,
    task_progress,
    tasks,
)
from atlas.store.vault import VaultUnavailable
from atlas.your_voice.learn import YourVoice

# The concerns only `atlas serve` runs (each optional, so a test runs only what it tests).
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
]
ALL_OWN_WORK: frozenset[OwnWork] = frozenset(get_args(OwnWork.__value__))

# The concern whose close is the restart yield: stopping through it ends task recovery, the loops
# beside it and the work it was preparing, then waits for the runs' steps
# (docs/adr/2026-10-25-atlas-keeps-its-own-durable-tasks.md).
RESTART_YIELD = "restart_yield"

# Seconds between retries of the campaign exclusions a provider hasn't removed yet.
EXCLUSIONS_EVERY = 5.0


@dataclass(frozen=True)
class Engine:
    """The engine's services and what its own work uses, built by `create_app`. `write_ups` is
    None unless briefs run; `instant` is None unless apps tell Atlas of changes; `decider` None
    reads the server's key. Stopping, it waits `restart_within` seconds for its runs' steps."""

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
    blitz: Blitz | None
    hosted: HostedMcp
    sign_ins: SignIns
    # The kernel's count of time asleep (`wake_catch_up`); tests hand in their own.
    sleep_gauge: SleepGauge | None = None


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
    )
    database, clock = using.database, using.clock
    own_work = [
        *_outbound_watchdog(engine, systemd),
        *_as_it_starts(engine),
        *_loops(engine),
        *_recovery_upkeep(engine, recovery, frozenset(work)),
        *_own_ticks(engine, frozenset(work)),
        _each_pass("command_wakes", lambda now: tasks.wake_commands(database, now=now)),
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
            cadence=EveryPass(recovery.take_up_ready),
            close=recovery.close,
            needs=(RESTART_YIELD,),
        ),
    ]
    return [
        *_services(engine),
        *(replace(concern, needs=(*concern.needs, ONE_OFF_TASKS)) for concern in own_work),
    ]


def _services(engine: Engine) -> list[Concern]:
    """The services the engine's work and its requests share, each needing what it uses, so it
    closes after them all: the database last, then the clients (the paid services', the cloud
    computer's, the providers'), the Rolodex's followers, the desk, Your voice's learning, the
    agent and the task leases it holds, let go once the sessions have stopped the chats' runs,
    a coding job's card in its chat, the model relay, the recordings, the custom apps' connections
    and the one-off tasks."""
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
        Concern(
            "desk",
            needs=("providers", "cloud_computer", "rolodex_followers"),
        ),
        Concern("your_voice_learning", needs=("providers",), close=engine.voice.aclose),
        Concern(
            "agent",
            needs=("providers", "cloud_computer", "paid_clients", "rolodex_followers", "desk"),
            close=agent.aclose,
        ),
        Concern("task_leases", needs=("agent",), close=release_task_leases),
        # A chat's run goes on while its session forwards it, holding its task's lease.
        Concern("sessions", needs=("task_leases",), close=engine.sessions.aclose),
        # How a coding job stands reaches its chat's clients through the sessions.
        Concern(
            "coding_job_cards",
            needs=("sessions",),
            start=lambda: coding_job_cards.publishing(engine.sessions),
            close=coding_job_cards.stop_publishing,
        ),
        # Atlas's coding agent's calls reach the model through the agent's client (`model_relay`).
        Concern("model_relay", needs=("database", "agent")),
        Concern("recording_processor", needs=("database",)),
        Concern("custom_mcp", needs=("providers",), close=engine.hosted.close),
        # A card's action or an app's setup may reach a custom app through its connection.
        Concern(
            ONE_OFF_TASKS,
            needs=("agent", "desk", "sessions", "recording_processor", "custom_mcp"),
            close=engine.loops.one_offs.aclose,
        ),
    ]


async def _close_paid(engine: Engine) -> None:
    for client in (engine.web, engine.blitz):
        if client is not None:
            await client.aclose()


def _as_it_starts(engine: Engine) -> list[Concern]:
    """The chores before any run, then the engine's jobs (purchases left waiting woken), the
    meetings' recordings left unfinished, and the checks a chat deleted as the last engine stopped
    still owes back (`comebacks.hand_back_left`)."""
    database, clock = engine.using.database, engine.using.clock
    jobs = engine.engine_jobs
    return [
        Concern("skill_catalog", start=lambda: asyncio.to_thread(skill_catalog.catalog)),
        # Memory files still in Hermes's shape move into today's sections once, before any run.
        Concern("old_memory_files", start=lambda: asyncio.to_thread(convert_old_files)),
        # Brief notes kept before they were retired move into the user's own brief skills once.
        Concern("brief_notes_moved", start=lambda: brief_notes_moved.move(database)),
        # A general "bring less" saved as a Preference before such a save was refused moves to
        # the level once.
        Concern(
            "how_much_moved",
            start=how_much_moved.move,
            needs=("old_memory_files",),
        ),
        # A general ask for more, which the move leaves, is offered once as the Eager level.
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
        # Every saved secret is known before any run, so one a file or a page shows is masked.
        Concern("cloud_secrets", start=lambda: _remember_cloud_secrets(database)),
        Concern("desk_carry_on", start=lambda: engine.desk.carry_on()),
        Concern(
            "cut_off_logins",
            start=lambda: saved_login_rows.fail_cut_off(database, clock().timestamp()),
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
        # A chat deleted as the last engine stopped hands its Comebacks' checks back now.
        Concern(
            "comeback_hand_backs",
            start=lambda: comebacks.hand_back_left(database, now=clock().timestamp()),
        ),
    ]


def _loops(engine: Engine) -> list[Concern]:
    """The loops of the engine's own work, the pass loop among them: research waiting, the
    stages the machine broker decides itself followed (with a cloud computer), teaching,
    Linear's events, GitHub's routines, routines saved before the routine rework rewritten and
    routines with no description described, the apps that tell Atlas of changes (with `instant`)
    and the briefs (with `write_ups`); then the waiting chats named."""
    agent, using, side = engine.agent, engine.using, engine.side
    database, providers, clock = using.database, using.providers, using.clock
    own = ExecutionConnection(database, agent, Environment(clock, using.cloud_computer, providers))
    instant, write_ups = engine.instant, engine.write_ups
    computer = using.cloud_computer
    return [
        Concern("financial_research", cadence=Loop(lambda: _financial_research(engine))),
        # Each stage the machine broker decides itself (its idle sleep), told as it is decided.
        *(
            [Concern("computer_stages", cadence=Loop(computer.follow_broker, passes=False))]
            if computer is not None
            else []
        ),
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
                    agent, database, providers, clock, engine.decider or typesafe_from_config()
                )
            ),
        ),
        Concern(
            "github_routines",
            cadence=Every(
                lambda: github_routines.LOOK_EVERY,
                lambda: github_routines.look(agent, own, clock),
                failed="following GitHub's routines failed; the next look tries again",
            ),
        ),
        Concern("routine_rewrites", cadence=Loop(lambda: routine_rewrites.follow(own, side))),
        Concern(
            "routine_descriptions", cadence=Loop(lambda: routine_descriptions.follow(own, side))
        ),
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
                            decider=engine.decider or typesafe_from_config(),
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
    ]


def _outbound_watchdog(engine: Engine, systemd: Systemd | None) -> list[Concern]:
    """Under systemd's watchdog, the check that the engine still reaches out through its
    providers' shared client, which pings the watchdog while it does; it reads none of the user's
    data, so Forget everything doesn't pause it, which would have systemd restart the engine
    midway (`atlas.integrations.outbound_watchdog`)."""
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


def _recovery_upkeep(
    engine: Engine, recovery: TaskRecovery, work: frozenset[OwnWork]
) -> list[Concern]:
    """Each pass's upkeep before any work starts: leases, wakes, Atlas's own try of a yes that
    failed (`failed_yeses`), fixes carried on (login cards
    whose site is signed in leave Approvals), Secure Form values held for work that ended
    forgotten, work held for a reconnect carried on or stopped (`lost_access.resume`),
    deliveries, routines' findings told in their chats, the computer's sleep caught up on
    (`wake_catch_up`, before the scheduler counts what fell due), the routines due started and an
    invited guest's asks made."""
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
        _each_pass("task_progress", lambda now: task_progress.wake(database, now=now)),
        _each_pass("model_holds", lambda now: model_holds.try_again(database, now=now)),
        _each_pass("resumes", lambda now: resumes.resume_due(database, now)),
        _each_pass("card_attention", lambda now: card_attention.wake(database, now, desk)),
        _each_pass("failed_yeses", lambda now: failed_yes_tries.try_due(database, desk, now)),
        _each_pass("stuck_fixes", lambda now: stuck_fixes.connected(database, now)),
        _each_pass("login_cards", lambda _now: login_cards.signed_in(database)),
        _each_pass("secure_form_fills", lambda _now: secure_form_fills.drop_ended(database)),
        _each_pass("lost_access", lambda now: lost_access.resume(database, now)),
        _each_pass(
            "connected_carry_on",
            lambda now: connect_cards.carry_on_connected(agent, sessions, database, now),
        ),
        _each_pass("execution_cards", lambda now: execution_cards.deliver_due(database, now)),
        _each_pass("routine_runs_expire", lambda now: routine_recovery.expire(database, now)),
        _each_pass("routine_runs_wake", lambda now: routine_recovery.wake(database, now)),
        _each_pass(
            "open_item_controls", lambda now: open_item_checks.align_controls(database, now)
        ),
        _each_pass(
            "retired_routine_sources",
            lambda now: retired_routine_sources.reconcile(agent, database, now),
        ),
        *(
            [
                _each_pass(
                    "wake_catch_up",
                    WakeCatchUp(database, engine.sleep_gauge, rounds="rounds" in work).tick,
                )
            ]
            if engine.sleep_gauge is not None
            else []
        ),
        _each_pass("scheduler", lambda now: scheduler.tick(agent, database, now)),
        _each_pass(
            "next_checks",
            lambda now: next_check_wakes.start_due(
                agent, database, now, own_turn=chat_wakes.own_turn
            ),
        ),
        _each_pass(
            "guest_asks",
            lambda now: guest_asks.ask_due(agent, database, now, own_turn=chat_wakes.own_turn),
        ),
    ]


def _own_ticks(engine: Engine, work: frozenset[OwnWork]) -> list[Concern]:
    """Atlas's own ticks, each deciding itself whether it is due: a revealed approval shown, the
    engine's own Device kept on the device line (Files on its computer, `engine_device`), the
    round, the day's starters prepared again once a round has ended, the Coordinator, the changes
    waiting on their thread, new cards settled before their notices ring, cards past their end
    time withdrawn, the hourly tidy-up of Home, the Rolodex's reading and the day's Glance prune;
    the clients told of changed pages, and the Rolodex pages' overviews written ahead, each in a
    loop of its own; then the hourly memory upkeep and the weekly skill review, jobs looked for in
    loops of their own, and the copy of Traces to the user's Langfuse. A due round starts
    before reports waiting, so they never hold the hour's round back."""
    agent, database, devices = engine.agent, engine.using.database, engine.devices
    optional: list[Concern] = []
    if "engine_files" in work:
        optional.append(Concern("engine_files", cadence=EveryPass(EngineDevice(devices).tick)))
    if "rounds" in work:
        optional.append(Concern("rounds", cadence=EveryPass(Rounds(agent, database, devices).tick)))
    if "day_starters" in work:
        ends = RoundEnds(database, engine.side, engine.loops.one_offs)
        optional.append(Concern("day_starters", cadence=EveryPass(ends.tick)))
    ticks = [
        Concern(
            "approval_reveals", cadence=EveryPass(ApprovalReveals(database, engine.sessions).tick)
        ),
        *optional,
        Concern("coordinator", cadence=EveryPass(Coordinator(agent, database).tick)),
        Concern("notification_settle", cadence=EveryPass(NotificationSettle(agent, database).tick)),
        # Cards past their end time leave, whatever else runs.
        Concern("card_endings", cadence=EveryPass(CardEndings(agent, database, engine.desk).tick)),
    ]
    if "tidy_up" in work:
        ticks.append(Concern("tidy_up", cadence=EveryPass(TidyUp(agent, database).tick)))
    if "rolodex_readings" in work:
        readings = RolodexReadings(agent, database, devices)
        ticks.append(Concern("rolodex_readings", cadence=EveryPass(readings.tick)))
    ticks.append(Concern("glance_prune", cadence=EveryPass(GlancePrune(database).tick)))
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
        # A loop of its own: a look waiting on a provider holds back no pass.
        ticks.append(Concern("page_changes", cadence=Loop(changes.follow), close=changes.close))
    if "rolodex_overviews" in work:
        using = engine.using
        writer = rolodex_overviews.Writer(
            engine.side, using.database, using.clock, engine.followers.check
        )
        ticks.append(
            Concern("rolodex_overviews", cadence=Loop(lambda: rolodex_overviews.follow(writer)))
        )
    return [*ticks, *_upkeep_jobs(engine, work), *_trace_copy(engine, work)]


def _upkeep_jobs(engine: Engine, work: frozenset[OwnWork]) -> list[Concern]:
    """The hourly memory upkeep, the weekly skill review and the weekly Lessons review, each a
    job on a worker of its own, looked for every pass (`api.upkeep_jobs`)."""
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


def _trace_copy(engine: Engine, work: frozenset[OwnWork]) -> list[Concern]:
    """The copy of this profile's Traces to the user's own Langfuse, in a loop of its own so a slow
    Langfuse holds back no pass; with none set up, each copy sends nothing."""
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
    """The Sales quotes settled and their Pay shown held back, then each waiting card whose task
    or source changed under it saying so."""
    waiting = WaitingCards(engine.using.database, engine.sessions)
    return [
        Concern("quotes", cadence=EveryPass(waiting.quotes)),
        Concern("reviews", cadence=EveryPass(waiting.reviews)),
    ]


def _beside_recovery(
    engine: Engine, recovery: TaskRecovery, work: frozenset[OwnWork]
) -> list[Concern]:
    """The loops that stop with task recovery, before the restart yield waits: the cloud
    computer's upkeep, the Atlas mailboxes' look, the campaign exclusions' retry, Atlas's own
    finished work expired, and the Rolodex's list of people from the envelopes of the user's mail
    and calendar."""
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
            "atlas_mailboxes",
            cadence=Every(
                lambda: engine_work.PASS_EVERY,
                lambda: task_recovery.follow_mailboxes(engine.sessions, using),
                failed="looking at the Atlas mailboxes failed",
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
    # Each stops before the restart yield waits for the runs' steps.
    return [replace(concern, needs=(RESTART_YIELD,)) for concern in beside]


def _each_pass(name: str, tick: Callable[[float], object]) -> Concern:
    return Concern(name, cadence=EveryPass(tick))


def _voice_starts(voice: YourVoice) -> None:
    voice.bind(asyncio.get_running_loop())
    voice.refresh_if_due()


async def _financial_research(engine: Engine) -> None:
    from atlas.api.financial import recover

    using = engine.using
    await recover(engine.agent, using.database, using.clock, engine.sessions)


def _remember_cloud_secrets(database: sqlite3.Connection) -> None:
    """Open every saved secret once, so `credential_values` masks each from the start; a Vault
    this Atlas can't open leaves them shut, and its commands get none."""
    try:
        cloud_secrets.environment(database)
    except VaultUnavailable:
        logging.getLogger(__name__).warning(
            "the saved secrets can't be opened: the Vault is unavailable"
        )
