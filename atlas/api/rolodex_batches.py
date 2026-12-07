"""The people a Rolodex reading is handed, and each reading's batch settled once it ends."""

import re
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from atlas import config
from atlas.connections.reach import products_of
from atlas.integrations.providers import products
from atlas.rolodex_sources import from_envelopes
from atlas.store import own_addresses, rolodex_envelopes, rolodex_log, rolodex_readings
from atlas.store import rolodex_to_read as to_read
from atlas.store.connections import Connection, list_connections
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS, ConnectionState
from atlas.store.rolodex_pages import changed_by, page_for_handle
from atlas.store.rolodex_to_read import Meeting, Person

# A batch: this many people, or this many threads among them, whichever comes first; the hourly
# reading is handed everyone new since the last, up to its own.
BATCH_PEOPLE = 8
BATCH_THREADS = 40
HOURLY_PEOPLE = 30
HOURLY_THREADS = 150
_ENDED = TASKS.group("finished")
NOT_KEPT = "not kept"
# A heading ruling an address the user's own: read, given no page, and the user's from then on.
OWN = "own"
_ADDRESS_IN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_SAID = {
    "needsAction": "they never answered the invitation",
    "tentative": "they answered maybe",
    "declined": "they declined",
}


def envelope_sources(
    database: sqlite3.Connection, state: ConnectionState = "connected"
) -> list[Connection]:
    """The connections there now, in `state`, whose people come from their mail's and calendar's
    envelopes: those the user let Atlas use the mail or the calendar of (a Google connected for
    Drive alone has no envelopes to read)."""
    return [
        each
        for each in list_connections(database)
        if each.state == state and from_envelopes(each.provider) and _envelopes_allowed(each)
    ]


def _envelopes_allowed(connection: Connection) -> bool:
    allowed = products(connection.provider, connection.scopes, connection.settings)
    named = products_of(connection.provider)
    return any(named.get(kind) in allowed for kind in ("mail", "calendar"))


@dataclass(frozen=True)
class StillRead:
    """How far a connection's first fill has got: whether it goes on (its envelopes not read back
    yet, or someone on them waiting to be read or with a reading that hasn't settled them),
    whether its envelopes are all read back, and the oldest time they are read back to."""

    going_on: bool
    read_back: bool
    reached: float | None


def still_read(database: sqlite3.Connection, connection: Connection) -> StillRead:
    reads = [
        each for each in rolodex_envelopes.reads(database) if each.connection_id == connection.id
    ]
    current = [each for each in reads if each.connected_at == connection.connected_at]
    back = bool(current) and all(each.back_done for each in current)
    reached = [each.reached for each in current if each.reached is not None]
    unread = to_read.waiting(database, connection.id) + to_read.being_read(database, connection.id)
    return StillRead(not back or unread > 0, back, min(reached) if reached else None)


def people_waiting(database: sqlite3.Connection) -> int:
    """How many people on the user's mail and meetings are left to read: those waiting, and
    those a reading at work holds."""
    return to_read.waiting(database) + to_read.being_read(database)


def looked_at_since(database: sqlite3.Connection, since: float) -> bool:
    """Whether every envelope source read back was looked at for what is new since `since`; one
    that can't be read now (its problem noted) holds up no hour."""
    sources = {each.id: each.connected_at for each in envelope_sources(database)}
    return all(
        each.looked_at >= since or each.problem is not None
        for each in rolodex_envelopes.reads(database)
        if each.back_done and sources.get(each.connection_id) == each.connected_at
    )


def next_batch(database: sqlite3.Connection, *, hourly: bool = False) -> list[Person]:
    if hourly:
        return to_read.next_batch(database, people=HOURLY_PEOPLE, threads=HOURLY_THREADS)
    return to_read.next_batch(database, people=BATCH_PEOPLE, threads=BATCH_THREADS)


def give(database: sqlite3.Connection, reading: str, batch: list[Person]) -> None:
    if batch:
        to_read.give(database, reading, batch, log_headings=len(rolodex_log.entries()))


def batch_words(database: sqlite3.Connection, batch: list[Person]) -> str:
    """The batch as a reading's message names it: each person with every thread (its id and the
    account to read it in) and meeting they are on."""
    accounts = {each.id: each.address for each in list_connections(database)}
    return "\n\n".join(_person_words(person, accounts) for person in batch)


def settle_ended(
    database: sqlite3.Connection,
    held: Collection[str] = (),
    clashed: Mapping[str, Collection[str]] | None = None,
) -> int:
    """Settle the batch of each reading that ended and whose changes are in the Rolodex; how many
    batches it settled. A person whose page kept a change made meanwhile over the reading's is read
    again, and a reading that didn't complete keeps only the people whose page it changed."""
    given = to_read.readings_given(database)
    if not given:
        return 0
    entries = rolodex_log.entries()
    settled = 0
    for reading in given:
        status, task = rolodex_readings.ended_as(database, reading)
        if (status is not None and status not in _ENDED) or task in held:
            continue
        completed = status == "completed"
        people = to_read.given_to(database, reading)
        pages = {address: page_for_handle(address) for address in people}
        if not completed:
            written = changed_by(task) if task else set[str]()
            pages = {address: page for address, page in pages.items() if page in written}
        lost = (clashed or {}).get(task or "", ())
        kept = {address for address, page in pages.items() if page and page not in lost}
        added = entries[to_read.log_given(database, reading) :]
        own = {a for e in added if e.kind == OWN for a in _addresses(e.what)} & set(people)
        not_kept = {a for e in added if e.kind == NOT_KEPT for a in _addresses(e.what)} | own
        with transaction(database):
            for address in own:
                own_addresses.rule_own(database, address)
        to_read.settle(database, reading, kept, not_kept, tried=completed)
        settled += 1
    return settled


def _addresses(what: str) -> set[str]:
    found = list(_ADDRESS_IN.finditer(what))
    if not found:
        return set()
    end = what.find(": ", found[0].end())
    if end < 0:
        return {found[0].group(0).lower()}
    return {each.group(0).lower() for each in found if each.end() <= end}


def _person_words(person: Person, accounts: dict[str, str]) -> str:
    who = f"{person.name} <{person.address}>" if person.name else person.address
    lines = [f"### {who}, last in touch {_day(person.last_at)}"]
    if person.threads:
        lines.append("Email threads:")
        lines += [
            f"- `{t.thread}` in {accounts.get(t.connection_id, t.connection_id)} · “{t.subject}”"
            f" · {t.messages} of their messages · {_span(t.first_at, t.last_at)}"
            for t in person.threads
        ]
    if person.meetings:
        lines.append("Meetings:")
        lines += _meeting_lines(person.meetings)
    return "\n".join(lines)


def _meeting_lines(meetings: tuple[Meeting, ...]) -> list[str]:
    by_title: dict[str, list[Meeting]] = defaultdict(list)
    for meeting in meetings:
        by_title[meeting.title].append(meeting)
    lines: list[str] = []
    for title, held in sorted(by_title.items(), key=lambda pair: -pair[1][0].at):
        others = sorted({name for meeting in held for name in meeting.others})
        with_them = f" · with {', '.join(others)}" if others else ""
        if len(held) == 1:
            lines.append(f"- {_day(held[0].at)} · “{title}”{with_them}{_responses(held)}")
        else:
            span = _span(held[-1].at, held[0].at)
            lines.append(f"- “{title}” · {len(held)} times, {span}{with_them}{_responses(held)}")
    return lines


def _responses(held: list[Meeting]) -> str:
    words = ""
    for response, said in _SAID.items():
        times = sum(meeting.response == response for meeting in held)
        if times:
            words += f" · {said}" + (f" {times} of {len(held)} times" if times < len(held) else "")
    return words


def _span(first: float, last: float) -> str:
    return _day(first) if _day(first) == _day(last) else f"{_day(first)} → {_day(last)}"


def _day(at: float) -> str:
    return datetime.fromtimestamp(at, config.rep_timezone() or UTC).date().isoformat()
