"""What reading a business app's (a CRM's, a finance app's, a page's) current evidence shares: the
account checked before each read, a stable fingerprint, and the CRM records the Rolodex's pages
link."""

import hashlib
import json

from atlas.api import (
    source_authority,
)
from atlas.connections.reach import Reach
from atlas.integrations.crm_types import ReadIn
from atlas.store import observations
from atlas.store.rolodex_people import accounts_of, crm_links_in

CRM_PROVIDERS = frozenset({"hubspot", "salesforce", "pipedrive"})


def guarded(original: Reach) -> Reach | None:
    """Every retry checks the current account identity and grants before leaving the Profile."""
    reach, _authorize = source_authority.guarded(
        original.using,
        original.connection.id,
        observations.grants_of(original.connection),
        lambda: True,
        "The business-source connection permission changed.",
    )
    return reach


def fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def read_in(reach: Reach) -> ReadIn:
    """The CRM ids of the people and deals the Rolodex's pages link in this connection's
    account, each once, in order."""
    linked = crm_links_in(accounts_of(reach.connection))
    return ReadIn(
        people=tuple(sorted({link.record_id for link in linked if link.deal is None})),
        deals=tuple(sorted({link.record_id for link in linked if link.deal is not None})),
    )
