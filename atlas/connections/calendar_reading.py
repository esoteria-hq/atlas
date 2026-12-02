"""Reading a connection's calendar, whatever its provider: whether it can be read, the marker its
changes are read since, its meetings a window at a time, latest window first, and those changed
since a marker. Each goes to the connection's calendar reading client; a provider without one
isn't read."""

from dataclasses import dataclass

from atlas.connections.clients import CalendarReading, needed
from atlas.connections.reach import Reach
from atlas.integrations.calendar_types import CalendarChanges, CalendarMeeting

# A page of a calendar is the meetings of a month: providers list a calendar by time, not
# latest first, so reading goes back through it a window at a time.
_WINDOW = 30 * 24 * 60 * 60.0


@dataclass(frozen=True)
class CalendarPage:
    """The meetings of one window of a calendar."""

    meetings: list[CalendarMeeting]
    # Where the next (earlier) window ends; None after the last.
    cursor: str | None
    # Where this window starts: everything from here on is read once it and the pages before it
    # are (Unix seconds).
    reached: float


def readable(reach: Reach) -> bool:
    """Whether Atlas reads this connection's calendar into the Rolodex: its provider has a
    reading client and the rep let Atlas use the calendar product."""
    return reach.clients.calendar_reading is not None and reach.allows("calendar")


async def marker(reach: Reach, *, since: float, until: float) -> str:
    """The provider's changed-since marker as of now, following the meetings from `since` to
    before `until` (Unix seconds): Google's sync token, a Graph calendar view delta link.
    Raises ProviderError."""
    return await _reading(reach).marker(reach, since=since, until=until)


async def page(reach: Reach, *, after: float, before: float, cursor: str | None) -> CalendarPage:
    """The meetings of one window from `after` to before `before` (Unix seconds), the latest
    window first; `cursor` from the page before. Raises ProviderError."""
    end = float(cursor) if cursor is not None else before
    start = max(after, end - _WINDOW)
    meetings = await _reading(reach).meetings(reach, since=start, before=end)
    return CalendarPage(meetings, str(start) if start > after else None, start)


async def changes(
    reach: Reach, marker: str, *, cursor: str | None, ahead_to: float
) -> CalendarChanges | None:
    """One page of the meetings changed since `marker`; `cursor` from the page before. The last
    page gives the marker to read since next time. None when the provider no longer honours the
    marker, or it follows meetings only up to before `ahead_to`, and a new one is wanted.
    Raises ProviderError."""
    return await _reading(reach).changes(reach, marker, cursor=cursor, ahead_to=ahead_to)


def source_key(reach: Reach, meeting_id: str) -> str:
    """What makes a meeting one touch: the calendar's id for that occurrence, in its account."""
    return f"calendar:{reach.account}:{meeting_id}"


# The class id an Exchange global object id starts with; how it holds a UID from outside; and
# where its occurrence's date, its data's size and its data are.
_GLOBAL_OBJECT_ID = bytes.fromhex("040000008200E00074C5B7101A82E008")
_VCAL_UID = b"vCal-Uid\x01\x00\x00\x00"
_DATE, _SIZE, _DATA = slice(16, 20), slice(36, 40), 40


def _reading(reach: Reach) -> CalendarReading:
    return needed(reach.clients.calendar_reading, reach)
