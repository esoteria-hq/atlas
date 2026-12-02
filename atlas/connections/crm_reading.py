"""Reading a connection's CRM into the Rolodex, whatever the CRM: whether it can be read, what it
reads in order, a page of an object's records changed in a window, records by id, and people by
words (a live lookup). Each goes to the connection's CRM reading client with the rep's own user
there (the client finds where the account's API is on the reach's `crm`); a provider without one
isn't read."""

from atlas.connections.clients import CrmReading, needed
from atlas.connections.reach import Reach
from atlas.integrations.crm_types import (
    CrmKind,
    CrmObject,
    CrmPage,
    CrmPerson,
    CrmRecord,
    ReadIn,
)


def readable(reach: Reach) -> bool:
    """Whether Atlas reads this connection's CRM into the Rolodex: its provider is a CRM with a
    reading client, and the sign-in found the rep's own user there."""
    crm = reach.connection.crm
    return reach.clients.crm_reading is not None and crm is not None and bool(crm.user)


def objects(reach: Reach) -> tuple[CrmObject, ...]:
    """What the CRM reads, in the order it is read."""
    return _reading(reach).objects


async def page(
    reach: Reach,
    object: CrmObject,
    *,
    since: float,
    until: float | None,
    newest_first: bool,
    cursor: str | None,
    on: ReadIn,
) -> CrmPage:
    """One page of `object`'s records last changed from `since` to `until` (Unix seconds; None:
    up to now), newest or oldest first; `cursor` from the page before; activity only on the
    records of `on` where the CRM can ask so. Raises ProviderError."""
    return await _reading(reach).page(
        reach,
        object,
        rep=_rep(reach),
        since=since,
        until=until,
        newest_first=newest_first,
        cursor=cursor,
        on=on,
    )


async def records(reach: Reach, kind: CrmKind, ids: list[str]) -> list[CrmRecord]:
    """The CRM's people or companies of `ids`, whoever owns them (those on the rep's deals).
    Raises ProviderError."""
    return await _reading(reach).records(reach, kind, ids, rep=_rep(reach))


async def search(reach: Reach, words: str, *, limit: int) -> list[tuple[CrmObject, CrmPerson]]:
    """The people the CRM's own search finds for `words`, whoever owns them, each with the
    object it is a record of. Raises ProviderError."""
    return await _reading(reach).search(reach, words, rep=_rep(reach), limit=limit)


def _rep(reach: Reach) -> str:
    crm = reach.connection.crm
    return crm.user if crm is not None else ""


def _reading(reach: Reach) -> CrmReading:
    return needed(reach.clients.crm_reading, reach)
