"""Reading a connection's calendar, whatever its provider: its meetings a window at a time, latest
window first, and those changed since a marker."""

from dataclasses import dataclass

from atlas.connections.clients import CalendarReading, needed
from atlas.connections.reach import Reach
from atlas.integrations.calendar_types import CalendarChanges, CalendarMeeting

# Providers list a calendar by time, not latest first, so reading goes back a month at a time.
_WINDOW = 30 * 24 * 60 * 60.0


@dataclass(frozen=True)
class CalendarPage:
    meetings: list[CalendarMeeting]
    cursor: str | None
    reached: float


def readable(reach: Reach) -> bool:
    return reach.clients.calendar_reading is not None and reach.allows("calendar")


async def marker(reach: Reach, *, since: float, until: float) -> str:
    """Follows the meetings from `since` to before `until` (Unix seconds): Google's sync token,
    or a Graph calendar view delta link. Raises ProviderError."""
    return await _reading(reach).marker(reach, since=since, until=until)


async def page(reach: Reach, *, after: float, before: float, cursor: str | None) -> CalendarPage:
    """From `after` to before `before` (Unix seconds), the latest window first; `cursor` from the
    page before. Raises ProviderError."""
    end = float(cursor) if cursor is not None else before
    start = max(after, end - _WINDOW)
    meetings = await _reading(reach).meetings(reach, since=start, before=end)
    return CalendarPage(meetings, str(start) if start > after else None, start)


async def changes(
    reach: Reach, marker: str, *, cursor: str | None, ahead_to: float
) -> CalendarChanges | None:
    """The last page gives the marker to read since next time. None when the provider no longer
    honours `marker`, or it follows meetings only up to before `ahead_to`, and a new one is
    wanted. Raises ProviderError."""
    return await _reading(reach).changes(reach, marker, cursor=cursor, ahead_to=ahead_to)


def source_key(reach: Reach, meeting_id: str) -> str:
    return f"calendar:{reach.account}:{meeting_id}"


# The layout of an Exchange global object id, and how it holds a UID from outside.
_GLOBAL_OBJECT_ID = bytes.fromhex("040000008200E00074C5B7101A82E008")
_VCAL_UID = b"vCal-Uid\x01\x00\x00\x00"
_DATE, _SIZE, _DATA = slice(16, 20), slice(36, 40), 40


def _reading(reach: Reach) -> CalendarReading:
    return needed(reach.clients.calendar_reading, reach)
