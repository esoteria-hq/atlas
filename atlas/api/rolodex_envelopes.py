"""Reading the envelopes of the user's mail and calendar for the Rolodex, beside the engine's
other upkeep (.scratch/rolodex-every-person/spec.md, decision 1): each mail and calendar connection
the Rolodex reads back (`atlas.rolodex_sources`) is read back three years, newest first, a page
at a time within the provider's quota, then caught up on what is new every few minutes. Only who,
when, subject and thread are kept (`store.rolodex_envelopes`). What the provider marks as spam,
trash, drafts or promotions, mail a list or a machine sent, and robot addresses never reach the
list; mail in Gmail's Updates, Social and Forums tabs is kept marked, and lists its sender only
when the user wrote to them; the user's own addresses are never a person. A page that fails notes
its problem and is tried again at the next pass."""

import asyncio
import json
import logging
from datetime import timedelta

import httpx

from atlas.api.background_loops import passed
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
# Seconds between passes when nothing is due, and how long the user's own addresses in an account
# are kept before they are asked for again.
_IDLE = 1.0
_OWN_FOR = 3600.0


async def follow(using: Using) -> None:
    """Read every connection's envelopes, pass after pass, for as long as the engine runs."""
    reader = EnvelopeReader(using)
    while True:
        try:
            await reader.look()
        except Exception:
            logger.exception("reading envelopes for the Rolodex failed; the next pass retries")
        passed()
        await asyncio.sleep(_IDLE)  # noqa: TID251 - a fixed-interval poll; tests count its passes


class EnvelopeReader:
    """One pass reads one page of each part that is due, its quota allowing."""

    def __init__(self, using: Using) -> None:
        self._using = using
        # When each connection's part may next be read by its quota, on the engine's clock.
        self._next: dict[tuple[str, Part], float] = {}
        # The user's own addresses in each account: for the connection made when, and asked when.
        self._own: dict[str, tuple[float, float, set[str]]] = {}

    async def look(self) -> None:
        for reach in reachable(self._using):
            if how_read(reach.connection.provider) != "read_back":
                continue
            if mail_reading.readable(reach):
                await self._step(reach, "mail")
            if calendar_reading.readable(reach):
                await self._step(reach, "calendar")

    async def _step(self, reach: Reach, part: Part) -> None:
        key = (reach.connection.id, part)
        database, now = self._using.database, self._using.clock().timestamp()
        if now < self._next.get(key, 0.0):
            return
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
            else:
                await self._calendar(reach, read, own, now)
        except (ProviderError, httpx.HTTPError) as error:
            words = str(error) if isinstance(error, ProviderError) else "it didn't answer"
            # A page token can expire: the read back starts again from how far it reached.
            envelopes.problem(database, reach.connection.id, part, words, restart_page=True)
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
            # From the last look, or the newest email kept should that be later; an overlap
            # before it finds mail filed late.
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
        # A page token answers the query it came from, so it is kept with that query's end.
        # Gmail's `before` leaves out its own second, so the oldest second read is read again.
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
        # A calendar is listed a month at a time and costs little, so it is read back whole,
        # each month kept as it is read.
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
    """The meetings held with someone, and the ids of those cancelled or the user declined."""
    items: list[Item] = []
    cancelled: list[str] = []
    for meeting in meetings:
        # A meeting the user declined is no meeting with its guests: taken away like one
        # cancelled, should it have been kept before they declined.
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
        # Each one's answer, in the first role they appear in, as `_people` takes them.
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
    """Everyone on an item once, in the first role they appear in, but the user and robots."""
    seen: dict[str, tuple[str, str, Role]] = {}
    for address, role in on:
        handle = normal_handle(address.address)
        if not handle or _is_own(handle, own) or handle in seen or robot_address(handle):
            continue
        seen[handle] = (handle, address.name, role)
    return tuple(seen.values())


def _is_own(handle: str, own: set[str]) -> bool:
    """Whether an address is the user's: one of `own`, or a +tag of one."""
    return handle in own or untagged(handle) in own
