"""The selected calendar's coming days, listed for the reads that show what lies ahead: Routines'
suggestions, whose calendar checks read the meetings a listing keeps, and Coming up's pre-meeting
briefs. One listing of a calendar goes at a time, and every read that wants it waits on that
one; a read waits only as long as it can spare and leaves the listing going, which keeps what it
found when it ends, so a later read reuses it. The brief loop lists only two days ahead."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from atlas.api import calendar
from atlas.api.contracts.meetings import CalendarListParams, CalendarListResult
from atlas.connections.reach import Using
from atlas.store import meetings

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# The days a listing covers: Coming up's fourteen at most, a day past them for a meeting whose
# brief comes the day before, and a day more so a listing an hour old still covers them all.
DAYS = 16


@dataclass(frozen=True)
class _Listed:
    """A listing that ended: when, on the engine's clock, the days it asked for, what it answered,
    and the meetings Atlas kept for those days once it had (`meetings.kept_between`)."""

    at: float
    days: CalendarListParams
    answer: CalendarListResult
    kept: list[tuple[str, str]]

    def still_kept(self, using: Using) -> bool:
        """Whether the meetings Atlas keeps for its days are still as it left them: another
        listing (the Calendar's look, the brief loop's) keeps what changed on the calendar."""
        return self.kept == _kept(using, self.days)


# By calendar connection, the last listing that ended and the one going now.
_listed: dict[str, _Listed] = {}
_going: dict[str, asyncio.Task[_Listed]] = {}


async def ahead(
    connection: RpcConnection, *, fresh_for: float, within: float, as_kept: bool = False
) -> CalendarListResult | None:
    """The selected calendar's next `DAYS` days, as a listing that ended less than `fresh_for`
    seconds ago answered (with `as_kept`, only while the meetings Atlas keeps for its days are
    as it left them), else as the listing going now, or one begun now, answers within `within`
    seconds. None when it hasn't answered by then: it goes on, and the next read finds what it
    kept. With no calendar selected, a listing that reaches no provider."""
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    reach = calendar.selected(using, None)
    if reach is None:
        return await calendar.listing(using, _days(using), include_retained=False)
    key = reach.connection.id
    last = _listed.get(key)
    if (
        last is not None
        and using.clock().timestamp() - last.at < fresh_for
        and (not as_kept or last.still_kept(using))
    ):
        return last.answer
    going = _going.get(key)
    if going is None:
        going = connection.loops.one_offs.spawn("calendar_ahead", _list(using, key))
        _going[key] = going
        going.add_done_callback(lambda _: _going.pop(key, None))
    # Unlike `asyncio.wait_for`, a read that stops waiting leaves the listing going.
    done, _ = await asyncio.wait({going}, timeout=within)
    if not done or going.cancelled() or going.exception() is not None:
        return None
    return going.result().answer


def _days(using: Using) -> CalendarListParams:
    now = using.clock()
    return CalendarListParams(start=now, end=now + timedelta(days=DAYS))


def _kept(using: Using, days: CalendarListParams) -> list[tuple[str, str]]:
    return meetings.kept_between(using.database, days.start.timestamp(), days.end.timestamp())


async def _list(using: Using, key: str) -> _Listed:
    days = _days(using)
    answer = await calendar.listing(using, days, include_retained=False)
    listed = _listed[key] = _Listed(using.clock().timestamp(), days, answer, _kept(using, days))
    return listed
