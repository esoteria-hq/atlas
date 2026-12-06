"""A round's first message, in Atlas's own words and never the user's: when the last round ran and
the note it left, every connection's products (the Mac's only while it is on the line) with when
each was last looked at, every open Open item with its live cards and its cards that went
unanswered, Atlas's work still in progress with the item each belongs to, and what other work did
since the last round (Wake-ups and checks with their results, Open item changes) with the cards in
front of the user, set aside or dismissed lately, so the round builds on it rather than redoing it,
and, for the day's last round, that it closes the day."""

import sqlite3
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from atlas.config import rep_timezone
from atlas.devices.devices import Devices
from atlas.harness.rep_time import on_rep_clock_at
from atlas.proactive import round_other_work
from atlas.proactive.capabilities import gone_over, looked_over
from atlas.store import (
    heartbeat_file,
    last_looked,
    open_item_cards,
    open_item_notes,
    open_items,
    rounds,
)
from atlas.store.connections import PROVIDER_NAMES, Connection, list_connections

ROUND = "[Atlas's round. Not a message from the user.]"
# The most of the message the Open items take; past it, Atlas pages the rest with open_items.
ITEMS_CHARS = 40_000
# How far back the cards go, and the other work the first round ever reads.
RECENT = 3 * 86400.0

type App = tuple[str, str]


@dataclass(frozen=True)
class Opening:
    """The round's heading (its task's instruction), the whole first message the model reads, and
    the (connection_id, product) pairs it listed, which the round's note may say it went over."""

    heading: str
    text: str
    apps: list[App]


def opening(
    database: sqlite3.Connection,
    devices: Devices | None,
    slot_at: float,
    *,
    now: float,
    morning: str | None = None,
    closes_day: bool = False,
) -> Opening:
    """The message for the round of `slot_at`, built at `now` before that round is recorded, so
    the last round it names is the one before. `morning` is the day's morning brief, for the
    day's first round; `closes_day` marks the day's last."""
    zone = rep_timezone()
    heading = f"{ROUND}\nThe round for {on_rep_clock_at(slot_at, zone)}."
    last = rounds.last(database)
    since = last.started_at if last else slot_at - RECENT
    connected, apps = _connections(database, devices, zone)
    parts = [
        heading,
        _last_round(last, zone),
        morning or "",
        connected,
        _standing_checks(),
        _items(database, zone, now),
        _in_progress(database),
        round_other_work.other_work_since(database, since, zone, first=last is None),
        round_other_work.cards(database, slot_at - RECENT, zone),
        _closing(closes_day),
    ]
    return Opening(heading, "\n\n".join(part for part in parts if part), apps)


def _standing_checks() -> str:
    """The user's standing checks from HEARTBEAT.md, each to run this round; none, nothing."""
    found = [_said(each) for each in heartbeat_file.kept()]
    if not found:
        return ""
    return (
        "The user's standing checks (HEARTBEAT.md); run each one now. A finding goes on its Open "
        "item (write its block), and a Wake-up you start for that item with StartWakeUp brings "
        "the card; nothing found means nothing to do:\n" + "\n".join(f"- {each}" for each in found)
    )


def _said(check: heartbeat_file.Check) -> str:
    if check.area is None:
        return check.words
    return f"{check.words} (their {heartbeat_file.NAMES[check.area]} area's check)"


def has_anything(database: sqlite3.Connection) -> bool:
    """Whether a round has anything to go over: an app it goes over (`gone_over`: one that can't
    tell Atlas of its changes and isn't a money app), a standing check, or an Open item Atlas
    follows that no Next check will look at (one waiting for news that may never come). With none,
    the round makes no model call. Live 2026-11-16 (run 2026-11-16-17-52-37-24655), a user with
    Gmail and Linear alone had no round, so an item waiting on Priya past its deadline, with no
    Next check, was never looked at again."""
    return (
        bool(heartbeat_file.checks())
        or any(gone_over(each.provider) for each in list_connections(database))
        or database.execute(
            "SELECT 1 FROM open_items WHERE status='open' AND monitoring='active' "
            "AND check_at IS NULL LIMIT 1"
        ).fetchone()
        is not None
    )


def _last_round(last: rounds.Round | None, zone: ZoneInfo | None) -> str:
    if last is None:
        return "This is the first round."
    said = f" Its note: {last.note}" if last.note else " It left no note."
    return f"The last round ran at {on_rep_clock_at(last.started_at, zone)}.{said}"


def _connections(
    database: sqlite3.Connection, devices: Devices | None, zone: ZoneInfo | None
) -> tuple[str, list[App]]:
    """Each connection, then each Mac on the line, with a line for each of its products saying
    when it was last looked at; and the (connection_id, product) pairs listed."""
    # Apps that tell Atlas of their changes, and the Mac, reach it as notices, and the user's
    # money apps are read only at their ask or a routine's: never gone over.
    owners = [
        (_connection(each), each.id, list(looked_over(each.provider)))
        for each in list_connections(database)
        if gone_over(each.provider)
    ]
    if not owners:
        return "", []
    looks = last_looked.every(database)
    lines: list[str] = []
    for line, owner, products in owners:
        lines.append(line)
        lines += [f"  - {each}: {_looked(looks.get((owner, each)), zone)}" for each in products]
    listed = [(owner, product) for _line, owner, products in owners for product in products]
    return "Connected apps, with when you last looked at each:\n" + "\n".join(lines), listed


def _connection(connection: Connection) -> str:
    app = PROVIDER_NAMES.get(connection.provider, connection.provider)
    state = (
        f"; needs reconnecting: {connection.problem or 'its sign-in expired'}"
        if connection.state == "needs_reconnect"
        else ""
    )
    return f"- {connection.described} ({app}), connection_id {connection.id}{state}"


def _looked(looks: last_looked.Looks | None, zone: ZoneInfo | None) -> str:
    if looks is None:
        return "never looked at"
    said = [
        f"a round went over it at {on_rep_clock_at(looks.round_at, zone)}"
        if looks.round_at
        else "",
        f"a Wake-up read it for one change at {on_rep_clock_at(looks.wake_up_at, zone)}"
        if looks.wake_up_at
        else "",
    ]
    if not looks.round_at:
        said.append("no round has gone over it")
    return "; ".join(part for part in said if part)


def _items(database: sqlite3.Connection, zone: ZoneInfo | None, now: float) -> str:
    items = open_items.open_now(database)
    if not items:
        return "No Open items are open."
    lines = round_other_work.within(
        [_item(database, item, zone, now) for item in items],
        ITEMS_CHARS,
        lambda kept: (
            f"Only the first {kept} of {len(items)} fit here; list them all with UpdateOpenItems "
            "read."
        ),
    )
    return f"Open items, {len(items)} open, oldest first:\n" + "\n".join(lines)


def _item(
    database: sqlite3.Connection, item: open_items.Item, zone: ZoneInfo | None, now: float
) -> str:
    check = f"check {on_rep_clock_at(item.check_at, zone)}" if item.check_at else "no check set"
    if item.monitoring != "active":
        check += f", monitoring {item.monitoring} ({item.inactive_reason})"
    line = " · ".join(
        [
            f"- {item.id}: {item.text}",
            f"over when: {item.done_when}",
            f"next: {item.next}",
            f"waiting_on: {item.waiting_on}",
            check,
        ]
    )
    cards = open_item_cards.line(database, item.id, now=now)
    unanswered = "; ".join(open_item_notes.unanswered(database, item.id))
    return (
        line
        + (f"\n  {cards}" if cards else "")
        + (f"\n  Its cards that went unanswered: {unanswered}" if unanswered else "")
    )


def _in_progress(database: sqlite3.Connection) -> str:
    work = rounds.work_in_progress(database)
    if not work:
        return "No other work of Atlas's is in progress."
    lines = [
        f'- "{each.title}" ({each.status}'
        + (f": {each.wait_reason}" if each.wait_reason else "")
        + ") · "
        + (f"Open item {each.item_id}" if each.item_id else "no Open item")
        for each in work
    ]
    return "Work in progress, which its own task carries on:\n" + "\n".join(lines)


def _closing(closes_day: bool) -> str:
    if not closes_day:
        return ""
    return (
        "This is the last round of the user's day: it closes the day. Every Open item that still "
        "needs watching should leave it with a future check."
    )
