"""Finding people and channels in one connected Slack workspace. Slack looks nothing up by name,
so names are matched while paging through the workspace's lists."""

import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_web import SlackChannel, SlackPerson, is_channel_id, is_member_id

_LOOKING = 60.0
_SEVERAL = 5
_LIST_ALL = frozenset({"", "*", "all"})

type _Page[T] = Callable[[str], Awaitable[tuple[list[T], str]]]


class Unclear(Exception): ...


class CutShort(LookupError): ...


@dataclass(frozen=True)
class Finds[T]:
    found: list[T]
    more: bool = False
    cut_short: bool = False
    looked: int = 0


class _Paging[T]:
    def __init__(self, reach: Reach, page: _Page[T]) -> None:
        self._reach, self._page = reach, page
        self._started = reach.now()
        self._cursor: str | None = ""
        self.looked = 0
        self.cut_short = False

    async def next(self) -> list[T] | None:
        if self._cursor is None:
            return None
        if self._cursor and self._reach.now() - self._started >= _LOOKING:
            self.cut_short = True
            return None
        items, cursor = await self._page(self._cursor)
        self._cursor = cursor or None
        self.looked += len(items)
        return items


async def find_people(reach: Reach, query: str, *, limit: int) -> Finds[SlackPerson]:
    """The one with an email or member id, or everyone whose name or handle holds every word of
    `query`; nobody who left or is a bot. Raises ProviderError."""
    slack = reach.slack()
    if is_member_id(query):
        return await _one(slack.person(reach, query))
    if "@" in query.removeprefix("@"):
        return await _one(slack.person_by_email(reach, query.lower()))
    words = (
        []
        if query.strip().lower().removeprefix("@") in _LIST_ALL
        else query.lower().removeprefix("@").split()
    )

    def matches(person: SlackPerson) -> bool:
        named = f"{person.name} {person.display_name} {person.handle}".lower()
        return not (person.deleted or person.bot) and all(word in named for word in words)

    return await _paged(reach, lambda cursor: slack.people(reach, cursor=cursor), matches, limit)


async def the_person(reach: Reach, asked: str) -> SlackPerson | None:
    """None when nobody matches. Raises Unclear when several do (however far Atlas looked),
    CutShort when fewer did in what Atlas had time to look through, and ProviderError."""
    finds = await find_people(reach, asked, limit=_SEVERAL)
    wanted = asked.lower()

    def called(person: SlackPerson) -> tuple[str, ...]:
        handles = (f"@{person.handle}", f"@{person.display_name}")
        return (person.name.lower(), *(handle.lower() for handle in handles))

    exact = [person for person in finds.found if wanted in called(person)]
    if len(exact) == 1 and not finds.more and not finds.cut_short:
        return exact[0]
    if len(finds.found) > 1:
        named = ", ".join(f"{person.name} ({person.email})" for person in finds.found)
        more = " and others" if finds.more else ""
        unfinished = (
            f" {looked_through(reach, finds.looked, 'people')}, so there may be others."
            if finds.cut_short
            else ""
        )
        raise Unclear(
            f"Several people match {asked}: {named}{more}.{unfinished} Give the person's email or"
            " member id."
        )
    if finds.cut_short:
        raise CutShort(
            f"{looked_through(reach, finds.looked, 'people')}, without finding {asked}; an email or"
            " member id finds anyone."
        )
    return finds.found[0] if finds.found else None


async def find_channels(reach: Reach, query: str, *, limit: int) -> Finds[SlackChannel]:
    """Only channels the user can see. Raises ProviderError."""
    slack = reach.slack()
    if is_channel_id(query):
        return await _one(slack.channel(reach, query))
    asked = query.strip()
    cleaned = asked.lower().removeprefix("#").strip()
    words = [] if cleaned in _LIST_ALL else [w for w in re.split(r"[\s\-_]+", cleaned) if w]

    def matches(channel: SlackChannel) -> bool:
        return channel.channel_id == asked or all(word in channel.name.lower() for word in words)

    finds = await _paged(reach, lambda cursor: slack.channels(reach, cursor=cursor), matches, limit)
    counted = [
        channel if channel.members is not None else await slack.channel(reach, channel.channel_id)
        for channel in finds.found
    ]
    return Finds(counted, finds.more, finds.cut_short, finds.looked)


async def channel_named(reach: Reach, name: str) -> SlackChannel | None:
    """Archived ones too; None when there is none. Raises CutShort and ProviderError."""
    asked = name.strip()
    slack, wanted = reach.slack(), asked.lower().removeprefix("#")
    paging = _Paging(reach, lambda cursor: slack.channels(reach, cursor=cursor, archived=True))
    while (channels := await paging.next()) is not None:
        for channel in channels:
            if channel.channel_id == asked or channel.name.lower() == wanted:
                return channel
    if paging.cut_short:
        raise CutShort(
            f"{looked_through(reach, paging.looked, 'channels')}, without finding #{wanted};"
            " its id (C…) finds it."
        )
    return None


async def dm_with(reach: Reach, member_id: str) -> SlackChannel | None:
    """None when they have none; nothing is opened. Raises CutShort and ProviderError."""
    slack = reach.slack()
    paging = _Paging(reach, lambda cursor: slack.direct_messages(reach, cursor=cursor, group=False))
    while (dms := await paging.next()) is not None:
        for dm in dms:
            if dm.name == member_id:
                return dm
    if paging.cut_short:
        raise CutShort(f"{looked_through(reach, paging.looked, 'DMs')}, without finding this one.")
    return None


async def group_dm_with(reach: Reach, people: Sequence[SlackPerson]) -> SlackChannel | None:
    """None when they have none; nothing is opened. Raises CutShort and ProviderError."""
    slack = reach.slack()
    wanted = {person.member_id for person in people}
    handles = {person.handle for person in people}
    paging = _Paging(reach, lambda cursor: slack.direct_messages(reach, cursor=cursor, group=True))
    while (groups := await paging.next()) is not None:
        for group in groups:
            # Slack names a group DM after its people's handles, so only a likely one is fetched.
            named = _handles(group.name)
            if len(named) != len(wanted) + 1 or not handles <= named:
                continue
            members = set(await slack.members(reach, group.channel_id))
            if wanted <= members and len(members) == len(wanted) + 1:
                return group
    if paging.cut_short:
        raise CutShort(
            f"{looked_through(reach, paging.looked, 'group DMs')}, without finding this one."
        )
    return None


def _handles(group_dm_name: str) -> set[str]:
    """Slack names a group DM like `mpdm-priya--sam--rowan-1`."""
    named = re.fullmatch(r"mpdm-(.+)-\d+", group_dm_name)
    return set(named.group(1).split("--")) if named else set()


def looked_through(reach: Reach, looked: int, what: str) -> str:
    where = reach.connection.workspace_name
    return f"Atlas looked through the first {looked:,} {what} in {where}, all it could in a minute"


async def _one[T](lookup: Awaitable[T]) -> Finds[T]:
    try:
        return Finds([await lookup])
    except ProviderError as error:
        if error.kind == "not_found":
            return Finds([])
        raise


async def _paged[T](
    reach: Reach, page: _Page[T], matches: Callable[[T], bool], limit: int
) -> Finds[T]:
    found: list[T] = []
    paging = _Paging(reach, page)
    while (items := await paging.next()) is not None:
        found += [item for item in items if matches(item)]
        if len(found) > limit:
            return Finds(found[:limit], more=True, looked=paging.looked)
    return Finds(found, cut_short=paging.cut_short, looked=paging.looked)
