"""Bounded recent-mail discovery through the existing durable observation/Agent lifecycle."""

import asyncio
import json
import logging
import uuid
from dataclasses import replace

import httpx

from atlas import config, mail_evidence
from atlas.api import background_loops, source_authority
from atlas.authority import AuthorityChanged
from atlas.connections import mail, mail_reading
from atlas.connections.reach import Reach, Using
from atlas.harness.agent import Agent
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_types import MailHeaders
from atlas.proactive import events
from atlas.store import connections, observations, tasks, waits
from atlas.store import first_discovery as discovery
from atlas.store.db import transaction
from atlas.store.proactive_lifecycles import WAKE_UPS

logger = logging.getLogger(__name__)
BATCH_THREADS = 4
# Seconds between discovery's passes; tests shorten it, as they do the pass loop's.
LOOK_EVERY = 0.5


def enroll(reach: Reach) -> bool:
    if not mail_reading.readable(reach):
        return False
    return discovery.enroll(
        reach.using.database,
        reach.connection,
        observations.grants_of(reach.connection),
    )


def initialize(using: Using) -> None:
    """Profiles with mail access before discovery first ran never get catch-up onboarding. Only
    the first start decides: mail connected since then (even if the engine restarted before it
    enrolled) belongs to a new profile."""
    from atlas.connections.reach import reachable

    database = using.database
    if discovery.state(database).enabled_at is not None:
        return
    discovery.initialize(
        database,
        using.clock().timestamp(),
        any(mail_reading.readable(reach) for reach in reachable(using, "mail")),
    )


async def watch(agent: Agent, using: Using) -> None:
    while True:
        try:
            if config.proactivity_settings().enabled:
                await collect(agent, using)
        except Exception:
            logger.exception(
                "Initial mail discovery interrupted; durable progress remains retryable"
            )
        background_loops.passed()
        await asyncio.sleep(LOOK_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes


async def collect(agent: Agent, using: Using) -> None:
    database, now = using.database, using.clock().timestamp()
    state = discovery.state(database)
    if state.excluded or state.started_at is None:
        return
    if _recover(using):
        return
    if len(discovery.findings(database)) >= discovery.MOST_FINDINGS:
        return
    for account in discovery.accounts(database):
        if account.retry_at > now:
            continue
        reach, authorize = source_authority.guarded(
            using,
            account.connection_id,
            account.grants,
            lambda: True,
            "The discovery source or its granted mail access changed.",
        )
        if reach is None or not source_authority.permits(reach) or not mail_reading.readable(reach):
            with transaction(database):
                discovery.problem(
                    database, account.connection_id, "Mail access is unavailable.", now
                )
            continue
        pending = discovery.pending(database, account.connection_id, BATCH_THREADS, now=now)
        if not pending and not account.complete:
            try:
                async with asyncio.timeout(30):
                    page = await mail_reading.page(
                        reach,
                        after=account.window_after,
                        before=account.window_before,
                        cursor=account.cursor,
                    )
                authorize()
                discovery.page(
                    database,
                    account.connection_id,
                    [
                        (h.thread_id, h.received, h.provider_id)
                        for h in page.messages
                        if not h.promotion and not bulk(h)
                    ],
                    page.cursor,
                )
                pending = discovery.pending(database, account.connection_id, BATCH_THREADS, now=now)
            except (ProviderError, TimeoutError, AuthorityChanged, httpx.HTTPError) as error:
                with transaction(database):
                    discovery.problem(database, account.connection_id, str(error), now)
                continue
        if pending:
            _admit(agent, using, reach, pending)
            return


def bulk(headers: MailHeaders) -> bool:
    """Mail sent to many by a list or a machine, by the same headers the Rolodex reads."""
    return headers.bulk


def _recover(using: Using) -> bool:
    database, now = using.database, using.clock().timestamp()
    active = False
    for batch in discovery.batches(database):
        identifier = batch.task_id
        if identifier is None:
            row = database.execute(
                f"SELECT task_id,stage IN {WAKE_UPS.sql('handled')} "
                "FROM proactive_observations WHERE id=?",
                (batch.observation_id,),
            ).fetchone()
            identifier = row[0] if row else None
            if identifier:
                with transaction(database):
                    database.execute(
                        "UPDATE discovery_batches SET task_id=? WHERE observation_id=?",
                        (identifier, batch.observation_id),
                    )
            elif row and row[1]:
                discovery.settle(database, batch)
                continue
            else:
                active = True
                continue
            batch = replace(batch, task_id=identifier)
        task = tasks.find(database, identifier)
        if task is None:
            continue
        delivered = any(f.task_id == task.id for f in discovery.findings(database))
        account = next(
            (a for a in discovery.accounts(database) if a.connection_id == batch.connection_id),
            None,
        )
        if _source_stopped(using, batch, task, delivered):
            continue
        if task.status == "completed" and not delivered and account and account.problem:
            # Its evidence could not be confirmed: retry, but not without end.
            discovery.unfinished(database, batch, now)
            continue
        if task.status == "stopped" and not delivered and account and account.problem:
            # Fenced when its source access failed: nothing it read was investigated.
            with transaction(database):
                discovery.release_batch(database, batch)
            continue
        if (
            (delivered and tasks.terminal(task))
            or task.status == "completed"
            or (task.status == "stopped" and not task.superseded)
            or _waits_on_the_user(task)
        ):
            # A run waiting on the user's decision (its card) has done its batch's looking: the
            # next batch goes on meanwhile
            # (docs/adr/2026-11-11-first-discovery-keeps-what-a-batch-found.md).
            discovery.settle(database, batch)
        elif task.superseded:
            with transaction(database):
                database.execute(
                    "UPDATE discovery_batches SET settled=1 WHERE observation_id=?",
                    (batch.observation_id,),
                )
                discovery.problem(database, batch.connection_id, "Source access changed.", now)
        elif task.status == "failed":
            with transaction(database):
                if not batch.retry_at:
                    database.execute(
                        "UPDATE discovery_batches SET retry_at=? WHERE observation_id=?",
                        (now + 60, batch.observation_id),
                    )
                    discovery.problem(
                        database, batch.connection_id, "Investigation will retry.", now
                    )
                elif now >= batch.retry_at:
                    if batch.attempts < 3:
                        tasks.continue_task(database, task.id, now=now)
                        database.execute(
                            "UPDATE discovery_batches SET attempts=attempts+1,retry_at=0 "
                            "WHERE observation_id=?",
                            (batch.observation_id,),
                        )
                        database.execute(
                            "UPDATE routine_progress SET quiet=1 WHERE task_id=?", (task.id,)
                        )
                        active = True
                    else:
                        database.execute(
                            "UPDATE discovery_batches SET settled=1 WHERE observation_id=?",
                            (batch.observation_id,),
                        )
                        discovery.problem(
                            database, batch.connection_id, "Investigation is incomplete.", now
                        )
                        database.execute(
                            "UPDATE discovery_accounts SET retry_at=? WHERE connection_id=?",
                            (now + 3600, batch.connection_id),
                        )
        else:
            active = True
    return active


# The waits that are the user's decision on a card the run already made: its looking is done. A
# limit (the model held, a budget, a provider out) leaves the batch unlooked-at, so it stays.
_ON_THE_USERS_DECISION = frozenset(waits.of(kinds=("user",), meanings=("approval", "question")))


def _waits_on_the_user(task: tasks.Task) -> bool:
    """Whether the run waits on the user's yes or answer, not on its own work or a limit."""
    return (
        task.status == "waiting"
        and not task.superseded
        and task.wait_reason in _ON_THE_USERS_DECISION
    )


def _source_stopped(
    using: Using, batch: discovery.Batch, task: tasks.Task, delivered: bool
) -> bool:
    source = connections.find_connection(using.database, batch.connection_id)
    if source and source.state == "connected":
        return False
    if delivered:
        return False
    with transaction(using.database):
        if not tasks.terminal(task):
            tasks.stop(
                using.database, task.id, now=using.clock().timestamp(), cancel_routines=False
            )
        discovery.release_batch(using.database, batch)
    return True


def _admit(agent: Agent, using: Using, reach: Reach, threads: list[str]) -> None:
    database, now = using.database, using.clock().timestamp()
    with transaction(database):
        if any(
            discovery.active(database, b.task_id) for b in discovery.batches(database) if b.task_id
        ):
            return
        observation = observations.Observation(
            "connection.discovery",
            reach.connection.id,
            uuid.uuid4().hex,
            "first-discovery:" + uuid.uuid4().hex,
            now,
            {
                "account_grants": observations.grants_of(reach.connection),
                "threads": threads,
                "complete_history": False,
            },
            "connection",
        )
        receipt = observations.receive(database, observation, now)
        database.execute(
            "INSERT INTO discovery_batches(observation_id,connection_id,threads_json) "
            "VALUES(?,?,?)",
            (receipt.id, reach.connection.id, json.dumps(threads)),
        )
        # A private batch no routine selects; routine-owned conversations are refused at
        # publication (`owned_mail`). Admission records the batch's task itself.
        events.enqueue(agent, database, observation, now)


async def context(reach: Reach, task: tasks.Task) -> dict[str, object] | None:
    batch = discovery.for_task(reach.using.database, task.id)
    if batch is None:
        return None
    own = await mail_reading.available_addresses(reach)
    threads: list[dict[str, object]] = []
    for identifier in batch.threads:
        try:
            async with asyncio.timeout(5):
                current = await mail.read_thread(reach, identifier)
            if not source_authority.permits(reach):
                with transaction(reach.using.database):
                    discovery.problem(
                        reach.using.database,
                        reach.connection.id,
                        "Source access changed.",
                        reach.using.clock().timestamp(),
                    )
                return None
        except (ProviderError, TimeoutError, httpx.HTTPError) as error:
            with transaction(reach.using.database):
                discovery.unreadable_thread(
                    reach.using.database,
                    reach.connection.id,
                    identifier,
                    str(error),
                    reach.using.clock().timestamp(),
                )
            continue
        with transaction(reach.using.database):
            discovery.read_thread(
                reach.using.database,
                reach.connection.id,
                identifier,
                mail_evidence.fingerprint(current),
            )
        threads.append(
            mail_evidence.snapshot(
                current, account=reach.account, zone=config.rep_timezone(), now=reach.using.clock()
            )
        )
    with transaction(reach.using.database):
        reach.using.database.execute(
            "UPDATE discovery_accounts SET problem=NULL,retry_at=0 WHERE connection_id=?",
            (reach.connection.id,),
        )
    return {
        "own_addresses": own,
        "current_mail_sample": threads,
        "related_outcomes": discovery.related_outcomes(
            reach.using.database, reach.connection.id, batch.threads
        ),
        "published_findings": [
            {
                "thread_id": f.thread_id,
                "message_id": f.message_id,
                "quote": f.quote,
                "kind": f.kind,
                "outcome_id": f.outcome_id,
                "task_id": f.task_id,
            }
            for f in discovery.findings(reach.using.database)
        ],
        "sample_is_complete_history": False,
        "purpose": "First useful discovery: choose the most urgent supported useful finding "
        "in these current conversations. Prepare privately from permitted sources; ask no "
        "questions. If no finding qualifies, finish quietly.",
    }
