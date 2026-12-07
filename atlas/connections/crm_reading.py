"""Reading a connection's CRM into the Rolodex, whatever the CRM."""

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
    crm = reach.connection.crm
    return reach.clients.crm_reading is not None and crm is not None and bool(crm.user)


def objects(reach: Reach) -> tuple[CrmObject, ...]:
    """In the order it is read."""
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
    """`until` None is up to now (Unix seconds); `cursor` from the page before; activity only on
    the records of `on` where the CRM can ask so. Raises ProviderError."""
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
    """Whoever owns them. Raises ProviderError."""
    return await _reading(reach).records(reach, kind, ids, rep=_rep(reach))


async def search(reach: Reach, words: str, *, limit: int) -> list[tuple[CrmObject, CrmPerson]]:
    """Whoever owns them. Raises ProviderError."""
    return await _reading(reach).search(reach, words, rep=_rep(reach), limit=limit)


def _rep(reach: Reach) -> str:
    crm = reach.connection.crm
    return crm.user if crm is not None else ""


def _reading(reach: Reach) -> CrmReading:
    return needed(reach.clients.crm_reading, reach)
