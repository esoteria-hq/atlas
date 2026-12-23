"""Connection review, the reads an app's change notice wakes, and Atlas's own records feed durable
direct Atlas observations."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import cast

from atlas import config, mail_evidence
from atlas.api import (
    ambient_decision,
    background_loops,
    connection_context,
    custom_webhook_events,
    declared_lifecycle,
    device_bootstrap,
    device_event_context,
    event_context,
    github_observers,
    google_observers,
    graph_mail_folders,
    graph_observers,
    linear_startup,
    mac_ambient,
    oauth_connect_echoes,
    pagerduty_events,
    promise_context,
    quiet_sources,
    routine_filters,
    slack_startup,
    source_authority,
    source_catch_up,
    stuck_connections,
)
from atlas.api.background_loops import BackgroundLoops
from atlas.api.promise_observers import receive as receive_promises
from atlas.api.wake_queue import IDLE_HEARTBEAT_EVERY, for_database
from atlas.connections import mail, mail_reading
from atlas.connections.instant_sources import InstantSources
from atlas.connections.reach import Reach, Using
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent
from atlas.integrations.errors import (
    TRANSIENT_NETWORK_ERRORS,
    ProviderError,
    brief_network_error,
)
from atlas.integrations.mail_types import MailHeaders, MailThread
from atlas.integrations.typesafe import Decider
from atlas.proactive import event_dispatch
from atlas.side_model import SideModel
from atlas.store import (
    connections,
    environment_problems,
    event_ownership,
    gaps,
    jobs,
    observations,
    offers,
    passed_over,
    promise_observations,
    source_echoes,
    source_positions,
    source_reviews,
    source_wakes,
)
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

# Seconds between passes of reading the apps' changes and of admitting what was read.
LOOK_EVERY = 0.5
_DEFAULT_LOOK_EVERY = LOOK_EVERY

# Seconds one source step may take before it is cut off (`_isolated`).
STEP_WITHIN = 30.0
_CUT_OFF = "This source took too long to answer; Atlas will retry."
_STUCK = "This source keeps taking too long to answer; Atlas will retry."


async def _atlas_records(reach: Reach) -> None:
    declared_lifecycle.collect(reach)


_COLLECTORS: tuple[tuple[str, Callable[[Reach], Awaitable[None]]], ...] = (
    ("records", _atlas_records),
    ("google", google_observers.collect),
    ("graph", graph_observers.collect),
    ("github", github_observers.collect),
    ("slack-startup", slack_startup.collect),
    ("linear-startup", linear_startup.collect),
)


async def watch(
    agent: Agent,
    using: Using,
    devices: Devices | None = None,
    instant: InstantSources | None = None,
    discover_mail: bool = False,
    *,
    loops: BackgroundLoops,
    side: SideModel | None = None,
    decider: Decider | Callable[[], Decider | None] | None = None,
) -> None:
    """Production and admission run independently; one unavailable source cannot stop delivery. Each
    loop runs under `loops`' supervision for as long as this runs."""
    if discover_mail:
        from atlas.api.first_discovery import initialize

        initialize(using)
    source_catch_up.wake_all(using.database, now=using.clock().timestamp())
    watching = [
        loops.start("source_production", lambda: _produce(using, devices, discover_mail)),
        loops.start("source_admission", lambda: _admit(agent, using, devices, side, decider)),
        loops.start("stuck_connections", lambda: stuck_connections.watch(agent, using)),
    ]
    if discover_mail:
        from atlas.api.first_discovery import watch as discover

        watching.append(loops.start("first_discovery", lambda: discover(agent, using)))
    try:
        if instant:
            await instant.install_all()
        await asyncio.Event().wait()
    finally:
        for running in watching:
            running.cancel()
        await asyncio.gather(*watching, return_exceptions=True)


async def _produce(using: Using, devices: Devices | None, discover_mail: bool = False) -> None:
    slots = asyncio.Semaphore(4)
    while True:
        wake = for_database(using.database)
        snap = wake.snapshot() if wake is not None else (0, 0)
        try:
            if not config.proactivity_settings().enabled:
                quiet_sources.not_reading(using.database)
            else:
                outcomes = await asyncio.gather(
                    receive_promises(using),
                    mac_ambient.collect(using, devices),
                    *(
                        _observe_account(using, account, slots, discover_mail)
                        for account in connections.list_connections(using.database)
                    ),
                    return_exceptions=True,
                )
                for outcome in outcomes:
                    if isinstance(outcome, BaseException) and not isinstance(outcome, Exception):
                        raise outcome
                    if isinstance(outcome, Exception):
                        logger.error(
                            "Source collection failed; the next bounded pass will retry",
                            exc_info=outcome,
                        )
        except Exception:
            logger.exception("Source collection failed; the next bounded pass will retry")
        background_loops.passed()
        if wake is not None and LOOK_EVERY >= _DEFAULT_LOOK_EVERY:
            timeout = _next_produce_wait(using.database, using.clock().timestamp())
            await wake.pace(
                snap, seconds=timeout, on_tick=background_loops.passed, coalesce=LOOK_EVERY
            )
        else:
            await asyncio.sleep(LOOK_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes


def _next_produce_wait(database: object, now: float) -> float:
    import sqlite3

    assert isinstance(database, sqlite3.Connection)
    if (
        database.execute(
            "SELECT 1 FROM source_wakes WHERE generation > acknowledged LIMIT 1"
        ).fetchone()
        is not None
    ):
        return LOOK_EVERY
    row = database.execute(
        "SELECT MIN(next_at) FROM source_positions WHERE next_at IS NOT NULL"
    ).fetchone()
    if row is not None and row[0] is not None:
        return max(LOOK_EVERY, min(float(row[0]) - now, IDLE_HEARTBEAT_EVERY))
    return IDLE_HEARTBEAT_EVERY


async def _observe_account(
    using: Using,
    account: connections.Connection,
    slots: asyncio.Semaphore,
    discover_mail: bool = False,
) -> None:
    if account.state != "connected" or not config.finance_switched_on(account.provider):
        quiet_sources.not_reading(using.database, account.id)
        return
    reach, _authorize = source_authority.guarded(
        using,
        account.id,
        observations.grants_of(account),
        lambda: True,
        "The source account or granted permissions changed.",
    )
    if reach is None:
        quiet_sources.not_reading(using.database, account.id)
        return
    readable = mail_reading.readable(reach)
    quiet_sources.wake_quiet(using.database, account, using.clock().timestamp())
    async with slots:
        await _isolated(
            using,
            account,
            "mail" if readable else account.provider,
            lambda: _bootstrap(using, reach, discover_mail),
        )
        for name, collect in _COLLECTORS:
            if not source_authority.permits(reach):
                return
            key = source_positions.collector_key(name)
            held = source_positions.find(using.database, account.id, key)
            if held and held.problem and held.next_at > using.clock().timestamp():
                continue
            if (
                await _isolated(using, account, key, lambda collect=collect: collect(reach))
                and held
            ):
                source_positions.forget(using.database, account.id, key)
        if (
            source_authority.permits(reach)
            and readable
            and not (account.provider == "microsoft" and quiet_sources.told_of_mail(account))
        ):
            await _isolated(using, account, "mail", lambda: _mail(using, reach))
    if source_authority.permits(reach):
        quiet_sources.check_unread(using.database, account, using.clock().timestamp())


async def _isolated(
    using: Using,
    account: connections.Connection,
    key: str,
    run: Callable[[], Awaitable[None]],
) -> bool:
    try:
        async with asyncio.timeout(STEP_WITHIN):
            await run()
        return True
    except TimeoutError:
        held = source_positions.find(using.database, account.id, key)
        was = held.problem if held else None
        level = {_CUT_OFF: logging.ERROR, _STUCK: logging.DEBUG}.get(was or "", logging.WARNING)
        words = _CUT_OFF if level == logging.WARNING else _STUCK
        logger.log(
            level,
            "Source step %s of %s was cut off after %s s%s; Atlas will retry",
            key,
            account.in_logs,
            STEP_WITHIN,
            "" if words == _CUT_OFF else " again",
        )
    except ProviderError as error:
        words = str(error) or "This source did not answer; Atlas will retry."
    except TRANSIENT_NETWORK_ERRORS as error:
        logger.warning(
            "Source step %s of %s couldn't reach the network (%s); Atlas will retry",
            key,
            account.in_logs,
            brief_network_error(error),
        )
        words = "This source couldn't be reached; Atlas will retry."
    except Exception:
        logger.exception("Source observation failed for %s", account.in_logs)
        words = "This source check failed; Atlas will retry."
    if connections.find_connection(using.database, account.id):
        source_positions.problem(using.database, account.id, key, words, using.clock().timestamp())
    return False


async def _admit(
    agent: Agent,
    using: Using,
    devices: Devices | None,
    side: SideModel | None,
    decider: Decider | Callable[[], Decider | None] | None = None,
) -> None:
    forget_at = 0.0
    while True:
        wake = for_database(using.database)
        snap = wake.snapshot() if wake is not None else (0, 0)
        try:
            if not config.proactivity_settings().enabled:
                observations.waiting_on(
                    using.database, None, why="proactivity is off", now=using.clock().timestamp()
                )
            if config.proactivity_settings().enabled:
                if using.clock().timestamp() >= forget_at:
                    observations.forget_context(using.database, using.clock().timestamp())
                    passed_over.prune(using.database, now=using.clock().timestamp())
                    gaps.prune(using.database, now=using.clock().timestamp())
                    environment_problems.prune(using.database, now=using.clock().timestamp())
                    forget_at = using.clock().timestamp() + 300
                accounts = connections.list_connections(using.database)
                eligible = [
                    account.id
                    for account in accounts
                    if account.state == "connected" and config.finance_switched_on(account.provider)
                ]
                _waiting_for_accounts(using, accounts, eligible)
                batch = observations.pending(
                    using.database, eligible, now=using.clock().timestamp()
                )
                await routine_filters.check(using, side, batch)
                active_decider = decider() if callable(decider) else decider
                await ambient_decision.check(using, active_decider, batch)
                for observation in batch:
                    _admit_one(agent, using, devices, observation)
        except Exception:
            logger.exception("Source admission failed; retained observations will retry")
        background_loops.passed()
        if wake is not None and LOOK_EVERY >= _DEFAULT_LOOK_EVERY:
            await wake.pace(snap, seconds=IDLE_HEARTBEAT_EVERY, on_tick=background_loops.passed)
        else:
            await asyncio.sleep(LOOK_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes


def _admit_one(
    agent: Agent, using: Using, devices: Devices | None, observation: observations.Observation
) -> None:
    if observation.source in device_event_context.SOURCES.values():
        if not device_event_context.current(using.database, observation):
            observations.cancel(
                using.database,
                observation,
                why="the Mac's watch of it changed or was removed",
            )
        elif device_event_context.online(devices, observation):
            event_dispatch.enqueue(agent, using.database, observation, using.clock().timestamp())
        else:
            observations.waiting(
                using.database,
                observation,
                why="the Mac is offline",
                now=using.clock().timestamp(),
            )
        return
    if observation.source == "custom.webhook":
        if custom_webhook_events.current(using.database, observation):
            event_dispatch.enqueue(agent, using.database, observation, using.clock().timestamp())
        else:
            observations.cancel(
                using.database,
                observation,
                why="the webhook's routine was rotated, switched off or deleted",
            )
        return
    if observation.source == "pagerduty.incident":
        if pagerduty_events.current(using.database, observation):
            event_dispatch.enqueue(agent, using.database, observation, using.clock().timestamp())
        else:
            observations.cancel(
                using.database,
                observation,
                why="the PagerDuty webhook was rotated, switched off or deleted",
            )
        return
    if observation.source == "device.ready":
        if not device_bootstrap.current(using.database, observation):
            observations.cancel(
                using.database,
                observation,
                why="a newer change to the Mac's connectors replaced it",
            )
        elif device_bootstrap.online(devices, observation):
            event_dispatch.enqueue(agent, using.database, observation, using.clock().timestamp())
        else:
            observations.waiting(
                using.database,
                observation,
                why="the Mac is offline",
                now=using.clock().timestamp(),
            )
        return
    if observation.source in {"atlas.meeting", "atlas.commitment"}:
        if promise_observations.is_current(using.database, observation) and promise_context.allowed(
            using.database, observation
        ):
            event_dispatch.enqueue(agent, using.database, observation, using.clock().timestamp())
        else:
            observations.cancel(
                using.database,
                observation,
                why="the promise or meeting is no longer current",
            )
        return
    if _filters_wait(using, observation):
        return
    if (
        event_context.uses_connected_account(observation)
        and (refused := source_authority.refused(using.database, observation)) is not None
    ):
        waits = source_authority.waits_for(refused)
        if waits is None:
            observations.cancel(using.database, observation, why=refused)
        else:
            observations.waiting(
                using.database, observation, why=waits, now=using.clock().timestamp()
            )
    elif _ambient(using, observation) and slack_startup.covered(using.database, observation):
        observations.cancel(using.database, observation, why=slack_startup.COVERED)
    else:
        event_dispatch.enqueue(agent, using.database, observation, using.clock().timestamp())


def _filters_wait(using: Using, observation: observations.Observation) -> bool:
    """Whether a routine's filters still wait on reading the observation, and its account is one
    to wait for (`routine_filters.check` keeps what it waits for)."""
    return bool(
        routine_filters.unchecked(using.database, observation)
    ) and source_authority.refused(using.database, observation) in (
        None,
        routine_filters.NEEDS_RECONNECTING,
    )


def _ambient(using: Using, observation: observations.Observation) -> bool:
    receipt = observations.receipt_id(using.database, observation)
    return receipt is not None and not event_ownership.owners(using.database, receipt)


async def _bootstrap(using: Using, reach: Reach, discover_mail: bool = False) -> None:
    account, database, now = reach.connection, using.database, using.clock().timestamp()
    grants = observations.grants_of(account)
    previous = database.execute(
        "SELECT grants FROM source_bootstraps WHERE connection_id=?", (account.id,)
    ).fetchone()
    if previous and previous[0] == grants:
        return
    position = source_positions.find(database, account.id, "mail")
    if position and position.problem and position.next_at > now:
        return
    from atlas.api.first_discovery import enroll

    discovering = discover_mail and enroll(reach)
    since = source_reviews.covered_since(database, account, grants)
    marker = await mail_reading.marker(reach) if mail_reading.readable(reach) else None
    context = await connection_context.read(reach) if since is None and not discovering else None
    if since is None and context is None and not discovering:
        return
    settings = config.proactivity_settings()
    with transaction(database):
        if context is not None:
            observations.receive(
                database,
                observations.Observation(
                    "connection.ready", account.id, account.id, grants, now, context, "connection"
                ),
                now,
            )
            source_reviews.reviewed(database, account, grants, now)
        if marker and position is None:
            source_positions.save(
                database,
                account.id,
                "mail",
                marker,
                None,
                now,
                again_at=now
                if since is not None or source_wakes.due(database, account.id, "mail")
                else quiet_sources.mail_rests_until(account, now),
                catchup=None
                if since is None
                else (max(since, now - settings.catchup_days * 86400), now, marker),
            )
        database.execute(
            "INSERT INTO source_bootstraps VALUES(?,?) ON CONFLICT(connection_id) "
            "DO UPDATE SET grants=excluded.grants",
            (account.id, grants),
        )


type _MailStep = tuple[
    list[MailHeaders],
    list[tuple[MailHeaders, str]],
    str | None,
    str | None,
    tuple[float, float, str] | None,
]
type _MailCacheKey = tuple[str, str | None, str | None, str | None]

_MAIL_PAGE_CACHE_TTL = 60.0
_MAIL_PAGE_CACHE: dict[_MailCacheKey, tuple[float, _MailStep]] = {}


async def _fetch_mail_step(
    reach: Reach,
    position: source_positions.Position | None,
    now: float,
    catchup_days: int,
) -> _MailStep:
    marker = position.marker if position else None
    cursor = position.cursor if position else None
    recovering = bool(position and position.catchup_marker)
    microsoft = reach.connection.provider == "microsoft"
    changed = (
        (
            await graph_mail_folders.changes(
                reach, marker, cursor=cursor, since=now - catchup_days * 86400
            )
            if microsoft
            else await mail_reading.changes(reach, marker, cursor=cursor)
        )
        if marker and not recovering
        else None
    )
    if changed is not None:
        return (
            changed.messages,
            changed.filed_away,
            changed.cursor,
            changed.marker or marker,
            None,
        )
    if recovering:
        assert position is not None
        assert position.catchup_after is not None and position.catchup_before is not None
        assert position.catchup_marker is not None
        catchup = (position.catchup_after, position.catchup_before, position.catchup_marker)
    else:
        fresh = (
            await graph_mail_folders.marker(reach)
            if microsoft
            else await mail_reading.marker(reach)
        )
        catchup = (now - catchup_days * 86400, now, fresh)
        cursor = None
    page = (
        await graph_mail_folders.page(reach, after=catchup[0], before=catchup[1], cursor=cursor)
        if microsoft
        else await mail_reading.page(reach, after=catchup[0], before=catchup[1], cursor=cursor)
    )
    return page.messages, [], page.cursor, catchup[2], catchup


async def _mail(using: Using, reach: Reach) -> None:
    database, now = using.database, using.clock().timestamp()
    position = source_positions.find(database, reach.connection.id, "mail")
    if (
        position
        and position.next_at > now
        and not source_wakes.due(database, reach.connection.id, "mail")
    ):
        return
    generation = source_wakes.read(database, reach.connection.id, "mail")
    settings = config.proactivity_settings()
    marker = position.marker if position else None
    cache_key: _MailCacheKey = (
        reach.connection.id,
        marker,
        position.cursor if position else None,
        position.catchup_marker if position else None,
    )
    cached = _MAIL_PAGE_CACHE.get(cache_key)
    if cached is not None and cached[0] > now:
        step = cached[1]
    else:
        step = await _fetch_mail_step(reach, position, now, settings.catchup_days)
    headers, filed_away, next_cursor, next_marker, catchup = step
    echoes = set(
        source_echoes.mail(database, reach.connection.id, [h.provider_id for h in headers])
    )
    passed = [
        _passed_over_mail(reach, header, cast(passed_over.Reason, why))
        for header, why in filed_away
    ]
    # real clock: a check's time limit on one page, leaving a third of its step to save its place
    deadline = time.monotonic() + STEP_WITHIN * 2 / 3
    read_any = False
    received_any = False
    for header in headers:
        if header.provider_id in echoes:
            passed.append(_passed_over_mail(reach, header, "echo"))
            continue
        if _kept(reach, header):
            continue
        # real clock: a check's time limit on one page
        if read_any and time.monotonic() > deadline:
            _MAIL_PAGE_CACHE[cache_key] = (now + _MAIL_PAGE_CACHE_TTL, step)
            with transaction(database):
                passed_over.record(database, passed, now=now)
            source_positions.read_on(database, reach.connection.id, "mail", (_CUT_OFF, _STUCK))
            return
        if not source_authority.permits(reach):
            return
        current = await mail.read_thread(reach, header.thread_id)
        read_any = True
        if not source_authority.permits(reach):
            return
        if oauth_connect_echoes.is_oauth_connect_alert(database, reach.connection, header, current):
            passed.append(_passed_over_mail(reach, header, "echo"))
            continue
        observation = _mail_observation(reach, header, current, catchup)
        why = observations.unrecordable(observation)
        if why is None:
            observations.receive(database, observation, now)
            received_any = True
            continue
        logger.error(
            "Set aside email %s of %s: Atlas can't record it (%s)",
            header.provider_id,
            reach.connection.in_logs,
            why,
        )
        passed_over.record(database, [_passed_over_mail(reach, header, "unrecordable")], now=now)
    if not source_authority.permits(reach):
        return
    _MAIL_PAGE_CACHE.pop(cache_key, None)
    with transaction(database):
        passed_over.record(database, passed, now=now)
        source_positions.save(
            database,
            reach.connection.id,
            "mail",
            next_marker if next_cursor is None else marker,
            next_cursor,
            now,
            again_at=now if next_cursor else quiet_sources.mail_rests_until(reach.connection, now),
            catchup=catchup if next_cursor else None,
        )
        source_wakes.finish(database, reach.connection.id, "mail", generation, now)
        if next_cursor is None:
            source_reviews.covered(database, reach.connection, now)
        if received_any:
            jobs.set_due_now(database, offers.JOB, now=now)


def _kept(reach: Reach, header: MailHeaders) -> bool:
    key = observations.Observation(
        "mail.changed", reach.connection.id, header.provider_id, header.provider_id, 0.0, {}
    )
    return observations.receipt_id(reach.using.database, key) is not None


def _mail_observation(
    reach: Reach,
    header: MailHeaders,
    current: MailThread,
    catchup: tuple[float, float, str] | None,
) -> observations.Observation:
    return observations.Observation(
        "mail.changed",
        reach.connection.id,
        header.provider_id,
        header.provider_id,
        header.received,
        {
            "provider": reach.connection.provider,
            "account_grants": observations.grants_of(reach.connection),
            "recovered_window": catchup[:2] if catchup else None,
            "complete_history": False,
            "current_thread": mail_evidence.whole(
                current, account=reach.account, zone=config.rep_timezone(), now=reach.using.clock()
            ),
            "message": asdict(header),
            "from_user": header.sender is not None
            and header.sender.address.lower() == reach.account.lower(),
        },
    )


def _waiting_for_accounts(
    using: Using, accounts: list[connections.Connection], eligible: list[str]
) -> None:
    now = using.clock().timestamp()
    for account in accounts:
        if account.id in eligible:
            continue
        refused = source_authority.why_not(using.database, account.id, None)
        waits = source_authority.waits_for(refused) if refused else None
        if waits is not None:
            observations.waiting_on(using.database, [account.id], why=waits, now=now)


def _passed_over_mail(
    reach: Reach, header: MailHeaders, why: passed_over.Reason
) -> passed_over.PassedOver:
    return passed_over.PassedOver(
        reach.connection.id,
        reach.connection.provider,
        "mail",
        header.provider_id,
        header.received,
        why,
        container=header.thread_id,
        author=header.sender.address if header.sender else "",
        title=header.subject,
    )
