"""One CRM object's records read from several lists as one read, when a query can name only so
many of the records Atlas read in (the notes on them): each page is the next page of the next
unfinished list in turn, and a first read, newest first, has reached back only as far as the
furthest back any unfinished list still is (one not yet begun has reached nothing), so a read cut
off and picked up from there misses nothing; what the other lists read past it is read again,
which is harmless."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

from atlas.integrations.crm_types import CrmPage, CrmRecord

# One list's page: its records, and where its next page starts (None after its last).
type ListPage = tuple[list[CrmRecord], str | None]
# A list's page, by the list's place among them and where its page starts (None: its first).
type Fetch = Callable[[int, str | None], Awaitable[ListPage]]


@dataclass(frozen=True)
class _List:
    # Where its next page starts; how far back it has got (None before its first page).
    cursor: str | None = None
    reached: float | None = None
    done: bool = False


async def in_turn(lists: int, cursor: str | None, fetch: Fetch, *, top: float) -> CrmPage:
    """The read's next page over `lists` lists, from `cursor` (the page before's; None to begin),
    each list's pages asked of `fetch`; `top` is the newest time the read takes in, as far back as
    a list not yet begun has reached. Raises whatever `fetch` raises."""
    every, at = _begun(lists) if cursor is None else _read(cursor)
    waiting = [i for i in (*range(at, lists), *range(at)) if not every[i].done]
    if not waiting:
        return CrmPage([], None)
    asked = waiting[0]
    records, after = await fetch(asked, every[asked].cursor)
    oldest = min((record.changed_at for record in records), default=None)
    reached = every[asked].reached if oldest is None else oldest
    every[asked] = replace(every[asked], cursor=after, reached=reached, done=after is None)
    unfinished = [one for one in every if not one.done]
    if not unfinished:
        return CrmPage(records, None)
    behind = max(top if one.reached is None else one.reached for one in unfinished)
    return CrmPage(records, _written(every, (asked + 1) % lists), reached=behind)


def first_at(lists: int, cursor: str) -> str:
    """The cursor of a read over `lists` lists whose first list is at `cursor`, a cursor of that
    list alone (a read saved before the others were read beside it), the others not begun."""
    every, _ = _begun(lists)
    every[0] = _List(cursor=cursor)
    return _written(every, 0)


def _begun(lists: int) -> tuple[list[_List], int]:
    return [_List() for _ in range(lists)], 0


def _read(cursor: str) -> tuple[list[_List], int]:
    held = json.loads(cursor)
    return [_List(*one) for one in held["lists"]], int(held["at"])


def _written(every: list[_List], at: int) -> str:
    return json.dumps({"lists": [[one.cursor, one.reached, one.done] for one in every], "at": at})
