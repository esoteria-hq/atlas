"""One Stuck card per connection Atlas lost access to or stopped observing, keyed by the
connection so losing it again makes no second card: the one notice for all the work lost access
holds (`store.lost_access`), which the recovery loop carries on once the user connects it again,
and for the cards waiting on it (`store.returned_cards`), whose yes goes once it is back.
Lost access is stuck at once; a source that stays Interrupted, or reads Needs setup after Atlas had
observed it, is stuck once it has stayed so past the collectors' own quiet retries (`GRACE`),
counted while the engine runs: a restart counts it again. A Google source Atlas hasn't read for
an hour (`quiet_sources`) is stuck at once: the hour was its grace."""

import asyncio
import logging
import sqlite3
import uuid

from atlas.api import background_loops, quiet_sources, source_handlers
from atlas.api.contracts.sources import SourceHealth
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.store import connections, tasks, unread_sources, watched_stuck_cards
from atlas.store.db import transaction
from atlas.store.stuck_cards import Fix

logger = logging.getLogger(__name__)

GRACE = 900.0
PASS_EVERY = 2.0
_KEY = "connection:"


async def watch(agent: Agent, using: Using) -> None:
    """Check every connection every two seconds until cancelled; a failed pass is retried. A
    source that went wrong before the engine started has its grace from now: its collector's
    quiet retries ran only while the engine did."""
    watched_stuck_cards.count_again_from(using.database, _KEY, using.clock().timestamp())
    while True:
        try:
            sync(agent, using.database, using.clock().timestamp())
        except Exception:
            logger.exception("Checking for stuck connections failed; the next pass retries")
        background_loops.passed()
        await asyncio.sleep(PASS_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes


def sync(agent: Agent, database: sqlite3.Connection, now: float) -> None:
    """Make or settle each connection's card."""
    health = source_handlers.describe(database, None, now).connections
    accounts = {account.id: account for account in connections.list_connections(database)}
    for account in accounts.values():
        try:
            _sync_one(agent, database, account, health, now)
        except Exception:
            # One connection Atlas can't check never keeps the others from their cards.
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
    # A source unread for an hour has outlasted its quiet retries already.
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
    reworded after, its fix Connect (opening `connector`) or Try again; True when the rep's Try
    again found it still wrong. A card the rep stopped stays stopped until the connection is well
    again."""
    task_id = watched_stuck_cards.open_task(database, key)
    if task_id is not None and watched_stuck_cards.stopped(database, task_id):
        return False
    if task_id is None:
        session_id = uuid.uuid4().hex
        with transaction(database):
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
    watched_stuck_cards.reword(
        database, task_id, title=title, text=text, fix=fix, connector=connector, now=now
    )
    return watched_stuck_cards.wait_again(database, task_id, now)


def _what_is_wrong(
    account: connections.Connection, health: list[SourceHealth], unread: list[str]
) -> tuple[str, str, bool] | None:
    """The card's heading and words, and whether it is stuck at once; None while all is well.
    With a product unread for an hour, the heading names the first, as the need line does
    (`stuck_needs.watching`), and the words lead with what is unread."""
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
        # An unread product's reason names it and the hour already.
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
    # A custom connection is its own app: "for Company CRM" would say its name twice.
    whose = "" if account.custom else f" for {account.described}"
    return (
        f"{name} stopped letting Atlas in",
        f"{name} no longer accepts Atlas's sign-in{whose}, so Atlas can't read or act there. "
        "Connect it again and Atlas carries on with the work it held.",
    )


def _check_again(database: sqlite3.Connection, connection_id: str, now: float) -> None:
    """Try again: every source check of the connection that failed, and every reader of it
    unread for an hour, runs on the next pass."""
    quiet_sources.read_now(database, connection_id, now)
    with transaction(database):
        database.execute(
            "UPDATE source_positions SET next_at=MIN(next_at,?) WHERE connection_id=? "
            "AND problem IS NOT NULL",
            (now, connection_id),
        )
