"""Reading the envelopes of the user's mail and calendar for the Rolodex."""

import asyncio
import json
import logging
from datetime import timedelta

import httpx

from atlas.api.background_loops import passed
from atlas.api.wake_queue import COALESCE_SECONDS, IDLE_HEARTBEAT_EVERY, for_database
from atlas.connections import calendar_reading, mail_reading
from atlas.connections.reach import Reach, Using, reachable
from atlas.integrations.calendar_types import CalendarMeeting
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_types import MailAddress, MailHeaders
from atlas.rolodex_sources import how_read
from atlas.store import rolodex_envelopes as envelopes
from atlas.store.own_addresses import untagged
from atlas.store.rolodex_envelopes import Item, Part, Role
from atlas.store.rolodex_rules import robot_address
from atlas.store.rolodex_top_block import normal_handle

logger = logging.getLogger(__name__)

# How far back a connection's mail and calendar are read; a calendar only up to now, as a meeting
# is a touch once it is held, and one cancelled or the user declined since is taken away.
BACK = timedelta(days=3 * 365)
# How often what is new is read once a part is read back; how far before the last look (or the
# newest item kept, if later) that look starts, so mail filed late is still found; and how far
# before the last look the calendar's look starts, so a meeting moved or cancelled is seen.
LOOK_EVERY = timedelta(minutes=15)
_OVERLAP = timedelta(hours=1)
_CALENDAR_LOOK_BACK = timedelta(days=7)
_IDLE = 1.0
_DEFAULT_IDLE = _IDLE
_OWN_FOR = 3600.0


async def follow(using: Using) -> None:
    """Read every connection's envelopes, pass after pass, for as long as the engine runs."""
    reader = EnvelopeReader(using)
    while True:
        wake = for_database(using.database)
        snap = wake.snapshot() if wake is not None else (0, 0)
        try:
            await reader.look()
        except Exception:
            logger.exception("reading envelopes for the Rolodex failed; the next pass retries")
        passed()
        if wake is not None and _IDLE >= _DEFAULT_IDLE:
            await wake.pace(snap, seconds=reader.next_page_in(), on_tick=passed)
        else:
            await asyncio.sleep(_IDLE)  # noqa: TID251 - a fixed-interval poll; tests count its passes


class EnvelopeReader:
    """One pass reads one page of each part that is due, its quota allowing."""

    def __init__(self, using: Using) -> None:
        self._using = using
        self._next: dict[tuple[str, Part], float] = {}
        self._own: dict[str, tuple[float, float, set[str]]] = {}
        self._reading_back: set[tuple[str, Part]] = set()
        # When each read back under way may have its next page, as the last pass left it.
        self._next_pages: list[float] = []

    def next_page_in(self) -> float:
        """Seconds until a read back's next page, which no database write announces; the idle
        heartbeat when none is under way or its last page failed."""
        if not self._next_pages:
            return IDLE_HEARTBEAT_EVERY
        wait = min(self._next_pages) - self._using.clock().timestamp()
        return min(max(wait, COALESCE_SECONDS), IDLE_HEARTBEAT_EVERY)

    async def look(self) -> None:
        self._next_pages = []
        for reach in reachable(self._using):
            if how_read(reach.connection.provider) != "read_back":
                continue
            if mail_reading.readable(reach):
                await self._step(reach, "mail")
                if (key := (reach.connection.id, "mail")) in self._reading_back:
                    self._next_pages.append(self._next[key])
            if calendar_reading.readable(reach):
                await self._step(reach, "calendar")

    async def _step(self, reach: Reach, part: Part) -> None:
        key = (reach.connection.id, part)
        database, now = self._using.database, self._using.clock().timestamp()
        if now < self._next.get(key, 0.0):
            return
        self._reading_back.discard(key)
        read = envelopes.read_of(
            database,
            reach.connection.id,
            part,
            connected_at=reach.connection.connected_at,
            reads_back_to=now - BACK.total_seconds(),
        )
        if read.back_done and now < read.looked_at + LOOK_EVERY.total_seconds():
            return
        try:
            own = await self._own_addresses(reach, now)
            if part == "mail":
                read_count = await self._mail(reach, read, own, now)
                done = self._using.clock().timestamp()
                self._next[key] = done + read_count * 60 / mail_reading.per_minute(reach)
                if not read.back_done:
                    self._reading_back.add(key)
            else:
                await self._calendar(reach, read, own, now)
        except (ProviderError, httpx.HTTPError) as error:
            words = str(error) if isinstance(error, ProviderError) else "it didn't answer"
            # A page token can expire: the read back starts again from how far it reached.
            envelopes.problem(database, reach.connection.id, part, words, restart_page=True)
            self._next[key] = self._using.clock().timestamp() + 60
        except Exception:
            logger.exception(
                "reading %s envelopes for the Rolodex failed; the next pass retries", part
            )
            envelopes.problem(
                database, reach.connection.id, part, "reading envelopes failed", restart_page=True
            )
            self._next[key] = self._using.clock().timestamp() + 60

    async def _own_addresses(self, reach: Reach, now: float) -> set[str]:
        connected_at = reach.connection.connected_at
        kept = self._own.get(reach.connection.id)
        if kept is not None and kept[0] == connected_at and now < kept[1] + _OWN_FOR:
            return kept[2]
        own = set(map(normal_handle, await mail_reading.available_addresses(reach)))
        self._own[reach.connection.id] = (connected_at, now, own)
        return own

    async def _mail(
        self, reach: Reach, read: envelopes.EnvelopeRead, own: set[str], now: float
    ) -> int:
        database = self._using.database
        if read.back_done:
            newest = envelopes.newest(database, reach.connection.id, "mail") or 0.0
            after = max(newest, read.looked_at) - _OVERLAP.total_seconds()
            items: list[Item] = []
            cursor: str | None = None
            count = 0
            while True:
                page = await mail_reading.page(reach, after=after, before=None, cursor=cursor)
                items += _emails(page.messages, own)
                count += len(page.messages)
                cursor = page.cursor
                if cursor is None:
                    break
            envelopes.caught_up(database, reach.connection.id, "mail", items, now=now)
            return count
        # A page token answers the query it came from. Gmail's `before` leaves out its own second,
        # so the oldest second read is read again.
        start = None if read.reached is None else read.reached + 1
        before: float | None
        token: str | None
        before, token = json.loads(read.cursor) if read.cursor else (start, None)
        page = await mail_reading.page(reach, after=read.reads_back_to, before=before, cursor=token)
        oldest = min((each.received for each in page.messages), default=None)
        envelopes.read_back(
            database,
            reach.connection.id,
            "mail",
            _emails(page.messages, own),
            cursor=json.dumps([before, page.cursor]) if page.cursor else None,
            reached=oldest,
            done=page.cursor is None,
            now=now,
        )
        return len(page.messages)

    async def _calendar(
        self, reach: Reach, read: envelopes.EnvelopeRead, own: set[str], now: float
    ) -> None:
        database = self._using.database
        if read.back_done:
            items: list[Item] = []
            gone: list[str] = []
            cursor = None
            while True:
                page = await calendar_reading.page(
                    reach,
                    after=min(now, read.looked_at) - _CALENDAR_LOOK_BACK.total_seconds(),
                    before=now,
                    cursor=cursor,
                )
                held, cancelled = _meetings(page.meetings, own)
                items += held
                gone += cancelled
                cursor = page.cursor
                if cursor is None:
                    break
            envelopes.caught_up(
                database, reach.connection.id, "calendar", items, now=now, gone=gone
            )
            return
        cursor = read.cursor
        while True:
            page = await calendar_reading.page(
                reach, after=read.reads_back_to, before=now, cursor=cursor
            )
            cursor = page.cursor
            held, cancelled = _meetings(page.meetings, own)
            envelopes.read_back(
                database,
                reach.connection.id,
                "calendar",
                held,
                gone=cancelled,
                cursor=cursor,
                reached=page.reached,
                done=cursor is None,
                now=now,
            )
            if cursor is None:
                return


def _emails(messages: list[MailHeaders], own: set[str]) -> list[Item]:
    items: list[Item] = []
    for headers in messages:
        if headers.sender is None or headers.promotion or headers.bulk:
            continue
        sender = normal_handle(headers.sender.address)
        if robot_address(sender):
            continue
        sent: list[tuple[MailAddress, Role]] = [(headers.sender, "from")]
        for role, addresses in (("to", headers.to), ("cc", headers.cc), ("bcc", headers.bcc)):
            sent += [(address, role) for address in addresses]  # pyright: ignore[reportAssignmentType] - role is one of the three Role names the loop spells out
        people = _people(sent, own)
        if people:
            items.append(
                Item(
                    "email",
                    headers.provider_id,
                    headers.thread_id,
                    headers.received,
                    headers.subject,
                    sender,
                    _is_own(sender, own),
                    people,
                    headers.services_tab,
                )
            )
    return items


def _meetings(meetings: list[CalendarMeeting], own: set[str]) -> tuple[list[Item], list[str]]:
    items: list[Item] = []
    cancelled: list[str] = []
    for meeting in meetings:
        declined = any(
            _is_own(normal_handle(each.email), own) and each.response == "declined"
            for each in meeting.attendees
        )
        if meeting.cancelled or declined:
            cancelled.append(meeting.meeting_id)
            continue
        organizer = normal_handle(meeting.organizer.email) if meeting.organizer else ""
        on: list[tuple[MailAddress, Role]] = []
        if meeting.organizer is not None:
            on.append((MailAddress(meeting.organizer.email, meeting.organizer.name), "organizer"))
        for each in meeting.attendees:
            on.append((MailAddress(each.email, each.name), "attendee"))
        people = _people(on, own)
        responses: dict[str, str] = {}
        for each in (meeting.organizer, *meeting.attendees):
            if each is not None:
                responses.setdefault(normal_handle(each.email), each.response)
        if people:
            items.append(
                Item(
                    "meeting",
                    meeting.meeting_id,
                    meeting.ical_uid or meeting.meeting_id,
                    meeting.start,
                    meeting.title,
                    organizer,
                    _is_own(organizer, own),
                    people,
                    responses=responses,
                )
            )
    return items, cancelled


def _people(on: list[tuple[MailAddress, Role]], own: set[str]) -> tuple[tuple[str, str, Role], ...]:
    seen: dict[str, tuple[str, str, Role]] = {}
    for address, role in on:
        handle = normal_handle(address.address)
        if not handle or _is_own(handle, own) or handle in seen or robot_address(handle):
            continue
        seen[handle] = (handle, address.name, role)
    return tuple(seen.values())


def _is_own(handle: str, own: set[str]) -> bool:
    return handle in own or untagged(handle) in own
