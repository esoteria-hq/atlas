"""Task recovery's own passes, which the engine's list of its own work (`api.own_work`) runs:
ready work taken up and the work being prepared (`TaskRecovery`), the cloud computer's upkeep,
each Atlas mailbox order whose answer was lost among the supplier's orders and the Atlas
mailboxes getting ready looked at (`follow_mailboxes`: a quote's card saying once they are all
ready, the tasks waiting for them carrying on), and each waiting card saying as it happens what
changed under it (`WaitingCards`): the Sales quotes of tasks that ended settled, each card then
showing its receipt, Pay held back (gone stale, Atlas's lookups paused, the share or the balance
short) or payable again, and a review problem.
"""

import asyncio
import logging
import sqlite3
import time
from functools import partial

from atlas import config
from atlas.api import (
    coding_job_notices,
    coding_job_stops,
    command_notices,
    event_choices,
    event_context,
    mac_coding_jobs,
    routine_monitoring,
)
from atlas.api.background_loops import part_of_pass
from atlas.api.card_views import review_problem
from atlas.api.live_sessions import LiveSessions
from atlas.api.reconciliation import reconcile
from atlas.api.routine_guard import Environment, ExecutionConnection
from atlas.api.routine_guard import ready as routine_ready
from atlas.api.task_cleanup import Budget, retry_cleanup, retry_revocations
from atlas.approvals import mailbox_orders, mailbox_readiness, sales_quotes
from atlas.compose.exclusions import filter_draft
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent, Clock
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.providers import Providers
from atlas.integrations.tavily import Tavily
from atlas.proactive.scheduler import first_message
from atlas.store import (
    approvals,
    briefs,
    comebacks,
    computer_costs,
    forget_hold,
    open_item_runs,
    routines,
    step_reconciliation,
    task_counts,
    task_openings,
    task_suspension,
    tasks,
    watched_stuck_cards,
)
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

# Seconds between the cloud computer's upkeep passes (renewals, metering, cleanup); tests shorten
# it.
UPKEEP_EVERY = 10.0


class TaskRecovery:
    """Ready work taken up a pass at a time (`take_up_ready`, the pass's last step), with the work
    it is preparing (reading its source first), which `close` stops; and the cloud computer's
    upkeep (`cloud_upkeep`), which renews what is running and preparing."""

    def __init__(
        self,
        agent: Agent,
        sessions: LiveSessions,
        database: sqlite3.Connection,
        clock: Clock,
        computer: CloudComputer | None,
        web: Tavily | None,
        providers: Providers | None,
        devices: Devices | None,
    ) -> None:
        self._agent, self._sessions, self._database, self._clock = agent, sessions, database, clock
        self._computer, self._web = computer, web
        self._providers, self._devices = providers, devices
        self.preparing: dict[str, asyncio.Task[None]] = {}

    def active_ids(self) -> frozenset[str]:
        """The tasks this engine is running or preparing, whose leases each pass renews."""
        return frozenset([*self._agent.running_task_ids, *self.preparing])

    async def take_up_ready(self, now: float) -> None:
        """Start each ready task this pass may: one that can't start ends failed, its card stuck,
        and the rest go on."""
        database = self._database
        try:
            ready = tasks.ready(database, now=now)
        except Exception:
            # A database held past its wait (another process writing): the next pass reads again.
            logger.exception("reading the ready work failed; the next pass reads it again")
            ready = []
        for task in ready:
            try:
                await _take_up(
                    self._agent,
                    self._sessions,
                    database,
                    self._clock,
                    self._computer,
                    self._web,
                    self.preparing,
                    self._providers,
                    self._devices,
                    task,
                    now,
                )
            except Exception:
                logger.exception("starting task %s failed", task.id)
                _fail(database, task.id, now)

    async def cloud_upkeep(self) -> None:
        """One pass of the cloud computer's upkeep (renewals, metering, cleanup), beside the pass
        loop so network cleanup and metering never block its heartbeats."""
        await _upkeep(
            self._agent,
            self._database,
            self._clock,
            self._computer,
            self.preparing,
            self._providers,
            self._devices,
        )

    async def close(self) -> None:
        """Stop the work being prepared; its task stays as it was for the next engine."""
        pending = list(self.preparing.values())
        for running in pending:
            running.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


class WaitingCards:
    """What the last passes showed of each waiting card, so a pass shows only what changed:
    its quote's Pay held back or not (`quotes`), and its review problem (`reviews`)."""

    def __init__(self, database: sqlite3.Connection, sessions: LiveSessions) -> None:
        self._database, self._sessions = database, sessions
        # Why Pay was last shown held back on each waiting quote, by its card (None: payable).
        self._said_held: dict[str, str | None] = {}
        # Why each waiting card was last shown as no longer decidable, by card (None: decidable).
        self._said_problem: dict[str, str | None] = {}

    def quotes(self, now: float) -> None:
        _quotes(self._database, self._sessions, now, self._said_held)

    def reviews(self, now: float) -> None:
        _reviews(self._database, self._sessions, now, self._said_problem)


# Why work the recovery loop couldn't start failed, as its stuck card reads it.
_COULDNT_START = "Atlas ran into a problem starting it."


def _fail(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """Fail work that couldn't start; when even that can't be written (the database held past its
    wait), the work is left as it was, so a later pass tries it again."""
    try:
        tasks.fail(database, task_id, _COULDNT_START, now=now)
    except Exception:
        logger.exception("failing task %s failed; a later pass tries it again", task_id)


async def _take_up(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    clock: Clock,
    computer: CloudComputer | None,
    web: Tavily | None,
    preparing: dict[str, asyncio.Task[None]],
    providers: Providers | None,
    devices: Devices | None,
    task: tasks.Task,
    now: float,
) -> None:
    """Start one ready task, once it is reconciled, its routine ready and its source read."""
    if task.id in preparing or _held(agent, database, task, now):
        return
    session = sessions.open(task.session_id)
    if session.running:
        return
    claimed = tasks.claim(database, task.id, agent.owner, now=now)
    if claimed is None:
        return
    if step_reconciliation.has_uncertain_steps(database, claimed.id):
        try:
            wait_reason = await reconcile(database, claimed, computer, now)
        except asyncio.CancelledError:
            # The engine stopping, or Forget everything stopping its loops: given back ready.
            tasks.requeue(database, claimed, now=now)
            raise
        if wait_reason is not None:
            tasks.finish(database, claimed, "waiting", now=now, wait_reason=wait_reason)
            return
    if not routine_ready(
        ExecutionConnection(database, agent, Environment(clock, computer, providers)), claimed
    ):
        return
    with transaction(database):
        first_message(database, claimed, now)
    if routine_monitoring.has_source(database, claimed) or event_context.has_source(
        database, claimed
    ):
        preparing[claimed.id] = prepared = asyncio.create_task(
            _prepare_monitor(
                agent,
                sessions,
                database,
                clock,
                web,
                claimed,
                preparing,
                providers,
                computer,
                devices,
            )
        )
        # Forget everything stops it with the pass loop (`BackgroundLoops.paused`).
        part_of_pass(prepared)
        return
    _start(agent, sessions, database, claimed)


def _held(agent: Agent, database: sqlite3.Connection, task: tasks.Task, now: float) -> bool:
    """Whether ready work waits this pass: Forget everything running (`forget_hold`), proactivity
    off, a brief past its time (stopped), a blocked routine or the engine's own stuck card for
    what it watches, a Comeback behind the user's turn in its chat, no free place for it or its
    parent's helpers, or other work at work on its Open item or thread (`open_item_runs`)."""
    if not forget_hold.free():
        return True
    if not config.proactivity_settings().enabled and event_context.has_source(database, task):
        return True
    if briefs.expired(database, task.id, now):
        tasks.stop(database, task.id, now=now)
        agent.stop_descendants(task.id)
        return True
    if (
        routines.blocked(database, task.id, now=now)
        or routines.too_soon(database, task.id, now)
        or watched_stuck_cards.holds(database, task.id)
        or comebacks.behind_the_user(database, task)
    ):
        return True
    running_count = task_counts.running(database, now=now)
    if task.status == "ready" and running_count >= config.execution_policy().active_tasks:
        return True
    if not task.parent_id:
        return open_item_runs.held_by(database, task, now=now, owner=agent.owner) is not None
    parent = tasks.find(database, task.parent_id)
    if parent is None or parent.stop_requested:
        tasks.stop(database, task.id, now=now)
        return True
    active_children = task_counts.running(database, now=now, subagents=True)
    return active_children >= config.execution_policy().active_children and task.status == "ready"


async def follow_mailboxes(sessions: LiveSessions, using: Using) -> None:
    """Look for each Atlas mailbox order whose answer was lost, and at each placed one whose
    mailboxes are getting ready, publishing each paid quote's card more of whose mailboxes are
    ready since; beside the pass loop, never in it, so a supplier slow to answer (each request
    bounded by the provider's own timeout) holds up no other task's recovery or heartbeat."""
    await mailbox_orders.look_again(using)
    readied = await mailbox_readiness.look(using)
    sessions.approvals.updates([card.id for card in readied])


def _quotes(
    database: sqlite3.Connection,
    sessions: LiveSessions,
    now: float,
    said_held: dict[str, str | None],
) -> None:
    """Settle each paid quote whose task ended, its card then showing the receipt; and each
    waiting quote's card whose Pay is held back for another reason than it last showed (it went
    stale, Atlas's lookups paused or started again, the Blitz share or the balance ran short),
    or that can be paid again, says so, as it happens: one first seen held back (the engine just
    started) is shown once."""
    shown = {card.id: card for card in sales_quotes.settle_ended(database, now=now)}
    waiting = sales_quotes.waiting_held_back(database, now=now)
    for card, held in waiting:
        if said_held[card.id] != held if card.id in said_held else held is not None:
            shown[card.id] = card
        said_held[card.id] = held
    for gone in set(said_held) - {card.id for card, _ in waiting}:
        del said_held[gone]
    if shown:
        sessions.approvals.updates(list(shown))


def _reviews(
    database: sqlite3.Connection,
    sessions: LiveSessions,
    now: float,
    said_problem: dict[str, str | None],
) -> None:
    """Each waiting card whose review problem changed since it was last shown (its task stopped,
    its source corrected) says so as it happens, so no card looks
    decidable that the engine would refuse: nothing else changes the card when its task does.
    One first seen with a problem (the engine just started) is shown once."""
    waiting = {card.id: card for card in approvals.waiting_cards(database)}
    for card in waiting.values():
        problem = review_problem(database, card, now)
        if said_problem[card.id] != problem if card.id in said_problem else problem is not None:
            sessions.approvals.update(card.id)
        said_problem[card.id] = problem
    for gone in set(said_problem) - waiting.keys():
        del said_problem[gone]


async def _upkeep(
    agent: Agent,
    database: sqlite3.Connection,
    clock: Clock,
    computer: CloudComputer | None,
    preparing: dict[str, asyncio.Task[None]],
    providers: Providers | None = None,
    devices: Devices | None = None,
) -> None:
    if devices is not None:
        try:
            using = Using(database, providers, clock) if providers is not None else None
            await mac_coding_jobs.follow(database, devices, clock().timestamp(), using)
        except Exception:
            logger.exception("following coding jobs on the Mac failed; the next pass tries again")
    whole = whole_cloud_computer(computer)
    await coding_job_stops.send(database, computer, devices, clock().timestamp())
    if computer:
        await computer.renew_tasks(frozenset([*agent.running_task_ids, *preparing]))
        usage = await computer.runtime_usage()
        if usage:
            now = time.time()  # noqa: TID251 - written before the clock rule
            computer_costs.allocate(database, usage, now)
            # The month's hours used: the work using the computer pauses, a run in the middle
            # of its turn at its next one (`suspend_family`).
            for root in computer_costs.using(database) if usage.out_of_hours else []:
                task_suspension.suspend_family(database, root, "budget", now=clock().timestamp())
                computer_costs.retire_admission(database, root, now=now)
            computer_costs.retire_closed(database, now)
        try:
            if whole:
                await command_notices.follow(database, whole, clock().timestamp())
        except Exception:
            logger.exception("following background commands failed; the next pass tries again")
        try:
            using = Using(database, providers, clock) if providers is not None else None
            if whole:
                await coding_job_notices.follow(database, whole, clock().timestamp(), using)
        except Exception:
            logger.exception("following coding jobs failed; the next pass tries again")
    await retry_revocations(database, computer, now=clock().timestamp(), budget=Budget(clock))
    await retry_cleanup(database, computer, clock().timestamp(), budget=Budget(clock))


async def _prepare_monitor(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    clock: Clock,
    web: Tavily | None,
    task: tasks.Task,
    preparing: dict[str, asyncio.Task[None]],
    providers: Providers | None,
    computer: CloudComputer | None,
    devices: Devices | None,
) -> None:
    try:
        await _prepared(agent, sessions, database, clock, web, task, providers, computer, devices)
    except asyncio.CancelledError:
        # Stopped (the engine stopping, Forget everything): given back ready, for a later pass.
        tasks.requeue(database, task, now=clock().timestamp())
        raise
    except Exception:
        # Preparation that breaks never leaves the work running: it fails, its card stuck.
        logger.exception("preparing task %s failed", task.id)
        _fail(database, task.id, clock().timestamp())
    finally:
        preparing.pop(task.id, None)


async def _prepared(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    clock: Clock,
    web: Tavily | None,
    task: tasks.Task,
    providers: Providers | None,
    computer: CloudComputer | None,
    devices: Devices | None,
) -> None:
    """Read the task's source, then start it if it is still its owner's and current."""
    if providers and event_context.has_source(database, task):
        prepared = await event_context.prepare(
            agent, Using(database, providers, clock), task, devices
        )
    else:
        prepared = await routine_monitoring.prepare(database, task, web, clock, providers, computer)
    if (
        prepared
        and tasks.owned(database, task, now=clock().timestamp())
        and event_choices.current(database, task, clock().timestamp())
    ):
        _start(agent, sessions, database, task)


def _start(
    agent: Agent, sessions: LiveSessions, database: sqlite3.Connection, task: tasks.Task
) -> None:
    # A turn that ran while it waited answered after its opening message: it reads that first.
    task = task_openings.moved_after_overtaking(database, task)
    run = agent.run(
        task.session_id,
        task.instruction,
        trigger=task.trigger,
        toolset=task.toolset,
        resume_task=task,
        answer_filter=partial(filter_draft, database, task.session_id, press_id=task.message_id)
        if task.toolset == "compose"
        else None,
    )
    sessions.open(task.session_id).start_run(task.instruction, run)
