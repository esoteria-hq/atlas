"""One Stuck card per connection Atlas lost access to or stopped observing."""

import asyncio
import logging
import sqlite3
import uuid
from typing import cast

from atlas.api import background_loops, quiet_sources, source_handlers
from atlas.api.contracts.sources import SourceHealth
from atlas.api.wake_queue import IDLE_HEARTBEAT_EVERY, for_database
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations.sign_out_reasons import (
    SignOutReason,
    repeat_google_revocation_note,
    user_summary,
)
from atlas.store import connections, tasks, unread_sources, watched_stuck_cards
from atlas.store.db import transaction
from atlas.store.stuck_cards import Fix

logger = logging.getLogger(__name__)

GRACE = 900.0
PASS_EVERY = 2.0
_DEFAULT_PASS_EVERY = PASS_EVERY
_KEY = "connection:"


async def watch(agent: Agent, using: Using) -> None:
    """Check every connection until cancelled; a failed pass is retried. A source that went wrong
    before the engine started has its grace from now: its collector's quiet retries ran only while
    the engine did."""
    watched_stuck_cards.count_again_from(using.database, _KEY, using.clock().timestamp())
    while True:
        wake = for_database(using.database)
        snap = wake.snapshot() if wake is not None else (0, 0)
        try:
            sync(agent, using.database, using.clock().timestamp())
        except Exception:
            logger.exception("Checking for stuck connections failed; the next pass retries")
        background_loops.passed()
        if wake is not None and PASS_EVERY >= _DEFAULT_PASS_EVERY:
            await wake.pace(snap, seconds=IDLE_HEARTBEAT_EVERY, on_tick=background_loops.passed)
        else:
            await asyncio.sleep(PASS_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes


def sync(agent: Agent, database: sqlite3.Connection, now: float) -> None:
    """Make or settle each connection's card."""
    health = source_handlers.describe(database, None, now).connections
    accounts = {account.id: account for account in connections.list_connections(database)}
    for account in accounts.values():
        try:
            _sync_one(agent, database, account, health, now)
        except Exception:
            logger.exception("Checking connection %s failed; the next pass retries", account.id)
    for key in watched_stuck_cards.keys(database, _KEY):
        if key.removeprefix(_KEY) not in accounts:
            watched_stuck_cards.settle(database, key, now)


def _sync_one(
    agent: Agent,
    database: sqlite3.Connection,
    account: connections.Connection,
    health: list[SourceHealth],
    now: float,
) -> None:
    key = _KEY + account.id
    unread = sorted(unread_sources.products(database, account.id))
    wrong = _what_is_wrong(account, [h for h in health if h.connection_id == account.id], unread)
    if wrong is None:
        watched_stuck_cards.settle(database, key, now)
        return
    title, text, at_once = wrong
    at_once = at_once or bool(unread)
    if not at_once and now - watched_stuck_cards.since(database, key, now) < GRACE:
        return
    lost_it = account.state == "needs_reconnect"
    if ensure_card(
        agent,
        database,
        key,
        title=title,
        text=text,
        origin_id=account.id,
        fix="connect" if lost_it else "try_again",
        connector=account.provider if lost_it else None,
        now=now,
    ):
        _check_again(database, account.id, now)


def lost(
    agent: Agent, database: sqlite3.Connection, account: connections.Connection, now: float
) -> None:
    """The connection's card for lost access, made now by work that found it so."""
    title, text = _lost(account)
    ensure_card(
        agent,
        database,
        _KEY + account.id,
        title=title,
        text=text,
        origin_id=account.id,
        fix="connect",
        connector=account.provider,
        now=now,
    )


def ensure_card(
    agent: Agent,
    database: sqlite3.Connection,
    key: str,
    *,
    title: str,
    text: str,
    origin_id: str,
    fix: Fix,
    connector: str | None,
    now: float,
) -> bool:
    """The connection's one open card, made the first time (its task never runs a model) and
    reworded after, its fix Connect (opening `connector`) or Try again; True when the user's Try
    again found it still wrong. A card the user stopped stays stopped until the connection is well
    again."""
    with transaction(database):
        task_id = watched_stuck_cards.open_task(database, key)
        if task_id is None:
            task_id = watched_stuck_cards.adopt_open(database, key, origin_id, now)
        if task_id is not None:
            if watched_stuck_cards.stopped(database, task_id):
                return False
            watched_stuck_cards.reword(
                database, task_id, title=title, text=text, fix=fix, connector=connector, now=now
            )
            return watched_stuck_cards.wait_again(database, task_id, now)
        session_id = uuid.uuid4().hex
        agent.run(
            session_id, title, trigger="event", toolset="proactive", allowed_tools=frozenset()
        )
        task = tasks.current(database, session_id)
        assert task is not None
        watched_stuck_cards.opened(
            database,
            key,
            task.id,
            title=title,
            text=text,
            origin_id=origin_id,
            fix=fix,
            connector=connector,
            now=now,
        )
        return False


def _what_is_wrong(
    account: connections.Connection, health: list[SourceHealth], unread: list[str]
) -> tuple[str, str, bool] | None:
    if account.state == "needs_reconnect":
        return (*_lost(account), True)
    failing = [
        each
        for each in health
        if each.state == "interrupted"
        or (each.state == "needs_setup" and each.last_observed_at is not None)
    ]
    if not failing:
        return None
    if unread:
        words = " ".join(
            each.reason if each.product in unread else f"{each.product}: {each.reason}"
            for each in sorted(failing, key=lambda each: each.product not in unread)
        )
        return (
            f"Atlas stopped watching {unread[0]}",
            f"{account.described}: {words} Atlas keeps trying; Try again reads it now.",
            False,
        )
    words = " ".join(f"{each.product}: {each.reason}" for each in failing)
    return (
        f"Atlas stopped watching {failing[0].product}",
        f"Atlas can't keep up with {account.described}. {words} Atlas keeps trying; Try again "
        "checks it now.",
        False,
    )


def _lost(account: connections.Connection) -> tuple[str, str]:
    name = account.app_name
    whose = "" if account.custom else f" for {account.described}"
    reason = cast(SignOutReason | None, account.sign_out_reason)
    if reason is None:
        return (
            f"{name} stopped letting Atlas in",
            f"{name} no longer accepts Atlas's sign-in{whose}, so Atlas can't read or act there. "
            "Connect it again and Atlas carries on with the work it held.",
        )
    summary = user_summary(name, reason, provider=account.provider)
    parts = [f"{summary} ({account.described})" if whose else summary]
    if repeat_note := repeat_google_revocation_note(
        connections.repeat_google_revocation_mode(account)
    ):
        parts.append(repeat_note)
    parts.append("Connect it again and Atlas carries on with the work it held.")
    return (f"{name} stopped letting Atlas in", " ".join(parts))


def check_again_for_task(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """Trigger an immediate re-check for the watched connection behind `task_id` on Try again."""
    row = database.execute(
        "SELECT key FROM watched_stuck_cards WHERE task_id = ?", (task_id,)
    ).fetchone()
    if row is None or not str(row[0]).startswith(_KEY):
        return False
    _check_again(database, str(row[0]).removeprefix(_KEY), now)
    return True


def _check_again(database: sqlite3.Connection, connection_id: str, now: float) -> None:
    quiet_sources.read_now(database, connection_id, now)
    with transaction(database):
        database.execute(
            "UPDATE source_positions SET next_at=MIN(next_at,?) WHERE connection_id=? "
            "AND problem IS NOT NULL",
            (now, connection_id),
        )
