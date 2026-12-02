"""People in any connection: Google's contacts, people emailed and directory, or Microsoft's people
for the rep, through the connection's contacts client."""

from atlas.connections.clients import needed
from atlas.connections.reach import Reach
from atlas.integrations.contact_types import PeopleFound


async def search(reach: Reach, query: str, *, limit: int) -> PeopleFound:
    """People matching `query`, and each source of the account that refused. Raises
    ProviderError."""
    return await needed(reach.clients.contacts, reach).search(reach, query, limit=limit)
