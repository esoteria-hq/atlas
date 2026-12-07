"""Reading a connection's mail, whatever its provider: its messages' headers a page at a time,
newest first, and those received since a marker."""

from atlas.connections.clients import MailReading, needed
from atlas.connections.reach import Reach
from atlas.integrations.mail_types import MailChanges, MailHeaders, MailPage


def readable(reach: Reach) -> bool:
    return reach.clients.mail_reading is not None and reach.allows("mail")


def per_minute(reach: Reach) -> int:
    return _reading(reach).per_minute


async def own_addresses(reach: Reach) -> list[str]:
    """Gmail's send-as addresses, its own included. Raises ProviderError."""
    return await _reading(reach).own_addresses(reach)


async def available_addresses(reach: Reach) -> list[str]:
    """This account's first: its own and its verified send-as addresses (kept as the user's from
    now on), then every other the user has. Alias metadata never blocks primary mail."""
    import asyncio

    import httpx

    from atlas.integrations.errors import ProviderError
    from atlas.store import own_addresses as kept
    from atlas.store.db import transaction

    try:
        async with asyncio.timeout(5):
            aliases = await own_addresses(reach)
    except (ProviderError, httpx.HTTPError, TimeoutError):
        aliases = []
    database = reach.using.database
    with transaction(database):
        kept.keep(database, reach.connection.id, aliases)
    every = sorted(kept.of_the_user(database))
    return list(dict.fromkeys([reach.account, *aliases, *every]))


async def marker(reach: Reach) -> str:
    """Gmail's history id; a Graph delta link for each Outlook folder read. Raises
    ProviderError."""
    return await _reading(reach).marker(reach, now=_now(reach))


async def page(reach: Reach, *, after: float, before: float | None, cursor: str | None) -> MailPage:
    """`before` None is up to now (Unix seconds); `cursor` from the page before. Every message
    after the page's oldest has been read once it and the pages before it are. Raises
    ProviderError."""
    return await _reading(reach).page(
        reach, after=after, before=before, cursor=cursor, now=_now(reach)
    )


async def changes(reach: Reach, marker: str, *, cursor: str | None) -> MailChanges | None:
    """The last page gives the marker to read since next time. None when the provider no longer
    honours the marker (Gmail keeps its history about a week; Graph's delta links expire too).
    Raises ProviderError."""
    return await _reading(reach).changes(reach, marker, cursor=cursor)


async def message(reach: Reach, provider_id: str) -> MailHeaders | None:
    """None for one reading passes over (a draft) or that is gone. Raises ProviderError."""
    return await _reading(reach).message(reach, provider_id)


def _reading(reach: Reach) -> MailReading:
    return needed(reach.clients.mail_reading, reach)


def _now(reach: Reach) -> float:
    return reach.using.clock().timestamp()
