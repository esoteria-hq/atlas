"""Google's notices can come late or not at all, and Google advises reading history anyway after
a spell with none (https://developers.google.com/workspace/gmail/api/guides/push). So a Gmail or
Calendar reader Google is set up to tell Atlas about, that has had no notice and no good read for
`READ_ANYWAY_AFTER`, is woken as a notice would wake it; and one with no good read for
`UNREAD_AFTER` is unread (`store.unread_sources`): one ERROR for the episode, the alarm's count,
and the product's health Interrupted until a read succeeds again. Microsoft is left out: Graph
sends a `missed` lifecycle notice when it drops notices, which wakes the reader already
(`docs/adr/2026-11-25-a-quiet-google-account-is-read-anyway.md`).

Mail nothing tells Atlas about (Gmail with no push, Outlook with no subscription: only the
server's route broker sets either up, so a Self-hosted Atlas has neither) would wait for a wake
that never comes, so it is read again every `READ_UNTOLD_MAIL_EVERY`
(`docs/adr/2026-11-30-mail-nothing-tells-atlas-about-is-read-every-few-minutes.md`)."""

import logging
import sqlite3
from typing import NamedTuple

from atlas.api.google_observers import PRODUCT_NAMES, position_key
from atlas.integrations import google_event_bindings as bindings
from atlas.integrations import graph_event_bindings
from atlas.store import connections, source_positions, source_wakes, unread_sources

logger = logging.getLogger(__name__)

# Seconds with no notice and no good read before a reader is read anyway.
READ_ANYWAY_AFTER = 900.0
# Seconds with no good read before a reader is unread.
UNREAD_AFTER = 3600.0
# Seconds a mailbox nothing tells Atlas about rests after reading to its end.
READ_UNTOLD_MAIL_EVERY = 180.0


class Reader(NamedTuple):
    """One incremental reader Google tells Atlas about: its product's name as `source.list`
    shows it, and the key its position and wakes are kept under."""

    product: str
    key: str


def readers(account: connections.Connection) -> list[Reader]:
    """The account's Gmail and Calendar readers that Google's push is set up for."""
    if account.provider != "google":
        return []
    found: list[Reader] = []
    for route, bound in bindings.for_connection(account.id):
        if not bound.callback_url:
            continue
        if bound.product == "gmail":
            found.append(Reader(PRODUCT_NAMES["gmail"], "mail"))
        elif bound.product == "calendar":
            found += [
                Reader(PRODUCT_NAMES["calendar"], position_key(route, resource))
                for resource in bound.resources
            ]
    return found


def told_of_mail(account: connections.Connection) -> bool:
    """Whether the account's app tells Atlas of new mail: Gmail's push or Outlook's mail
    subscription."""
    if account.provider == "microsoft":
        return any(
            bound.product == "mail"
            for _route, bound in graph_event_bindings.for_connection(account.id)
        )
    return any(reader.key == "mail" for reader in readers(account))


def mail_rests_until(account: connections.Connection, now: float) -> float:
    """When the account's mail, read to its end at `now`, is read again: when a notice wakes it,
    else after `READ_UNTOLD_MAIL_EVERY`, as no wake will come."""
    if told_of_mail(account):
        return source_positions.UNTIL_WOKEN
    return now + READ_UNTOLD_MAIL_EVERY


def wake_quiet(database: sqlite3.Connection, account: connections.Connection, now: float) -> None:
    """Wake each reader resting since its last good read `READ_ANYWAY_AFTER` ago. One already
    due, still reading its pages or backing off from a failure reads again by itself."""
    for reader in readers(account):
        position = source_positions.find(database, account.id, reader.key)
        if (
            position is None
            or position.last_observed_at is None
            or position.problem is not None
            or position.next_at <= now
            or now - position.last_observed_at < READ_ANYWAY_AFTER
            or source_wakes.due(database, account.id, reader.key)
        ):
            continue
        logger.info(
            "%s of %s had no notice for %d min; reading it anyway",
            reader.product,
            account.in_logs,
            (now - position.last_observed_at) // 60,
        )
        source_wakes.wake(database, account.id, reader.key, now)


def check_unread(database: sqlite3.Connection, account: connections.Connection, now: float) -> None:
    """Mark each reader with no good read for `UNREAD_AFTER` unread, logging the ERROR once as
    its product becomes unread, and end the episode of each read since and of each no longer
    read at all (a calendar the user dropped, a binding removed)."""
    current = readers(account)
    kept = {reader.key for reader in current}
    for key in unread_sources.keys(database, account.id):
        if key not in kept:
            unread_sources.ended(database, account.id, key)
    for reader in current:
        position = source_positions.find(database, account.id, reader.key)
        if position is None:
            continue
        since = position.last_observed_at or account.connected_at
        if now - since < UNREAD_AFTER:
            unread_sources.ended(database, account.id, reader.key)
        elif unread_sources.began(database, account.id, reader.key, reader.product, now=now):
            logger.error(
                "%s of %s hasn't been read for %d min; last problem: %s",
                reader.product,
                account.in_logs,
                (now - since) // 60,
                position.problem or "none",
            )


def not_reading(database: sqlite3.Connection, connection_id: str | None = None) -> None:
    """Atlas isn't meant to read the connection now (it needs reconnecting, its app is switched
    off or its reading isn't allowed), or any connection (proactivity is off): none of its
    readers is unread, so the alarm, the health and the Stuck card say only what Atlas is failing
    to do. A connection that needs reconnecting has its own card already."""
    unread_sources.forget(database, connection_id)


def read_now(database: sqlite3.Connection, connection_id: str, now: float) -> None:
    """The user's Try again on the connection's Stuck card: each unread reader is read on the
    next pass, as its card's need line promises."""
    for key in unread_sources.keys(database, connection_id):
        source_wakes.wake(database, connection_id, key, now)
