"""Reading a connection's mail, whatever its provider: whether it can be read yet, the user's own
addresses there, the marker its changes are read since, its messages' headers a page at a time,
newest first, those received since a marker, and one message's. Each goes to the connection's
reading client; a provider without one isn't read."""

from atlas.connections.clients import MailReading, needed
from atlas.connections.reach import Reach, products_of
from atlas.integrations.mail_types import MailChanges, MailHeaders, MailPage
from atlas.integrations.providers import products
from atlas.store.connections import Connection


def readable(reach: Reach) -> bool:
    """Whether Atlas reads this connection's mail into the Rolodex: its provider has a reading
    client and the rep let Atlas use the mail product."""
    return reach.clients.mail_reading is not None and reach.allows("mail")


def permitted(connection: Connection) -> bool:
    """Whether the user let Atlas use this stored connection's mail product, as `readable` says
    of a Reach of it."""
    product = products_of(connection.provider).get("mail")
    return product in products(connection.provider, connection.scopes, connection.settings)


def per_minute(reach: Reach) -> int:
    """How many messages Atlas reads a minute here, within the provider's quota."""
    return _reading(reach).per_minute


async def own_addresses(reach: Reach) -> list[str]:
    """Every address the rep sends as in this account (Gmail's send-as), its own included.
    Raises ProviderError."""
    return await _reading(reach).own_addresses(reach)


async def available_addresses(reach: Reach) -> list[str]:
    """Every address that is the user, this account's first: its own and its verified send-as
    addresses (kept as the user's from now on), then every other the user has
    (`store.own_addresses`). Alias metadata never blocks primary mail."""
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
    """The provider's changed-since marker as of now (Gmail's history id; a Graph delta link for
    each Outlook folder read). Raises ProviderError."""
    return await _reading(reach).marker(reach, now=_now(reach))


async def page(reach: Reach, *, after: float, before: float | None, cursor: str | None) -> MailPage:
    """One page of the messages received from `after` to before `before` (Unix seconds; None:
    up to now), newest first, headers only; `cursor` from the page before. Every message after
    the page's oldest has been read once it and the pages before it are. Raises ProviderError."""
    return await _reading(reach).page(
        reach, after=after, before=before, cursor=cursor, now=_now(reach)
    )


async def changes(reach: Reach, marker: str, *, cursor: str | None) -> MailChanges | None:
    """One page of the messages received since `marker`, headers only; `cursor` from the page
    before. The last page gives the marker to read since next time. None when the provider no
    longer honours the marker (Gmail keeps its history about a week; Graph's delta links expire
    too). Raises ProviderError."""
    return await _reading(reach).changes(reach, marker, cursor=cursor)


async def message(reach: Reach, provider_id: str) -> MailHeaders | None:
    """One message's headers by the provider's id for it (as a send answers it); None for one
    reading passes over (a draft) or that is gone. Raises ProviderError."""
    return await _reading(reach).message(reach, provider_id)


def _reading(reach: Reach) -> MailReading:
    return needed(reach.clients.mail_reading, reach)


def _now(reach: Reach) -> float:
    return reach.using.clock().timestamp()
