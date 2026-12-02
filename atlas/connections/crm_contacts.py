"""Resolve exact CRM email identities and create missing contacts through native clients."""

from collections.abc import Mapping

import httpx

from atlas.connections import crm_changes
from atlas.connections.clients import needed
from atlas.connections.reach import Reach
from atlas.integrations.crm_types import CrmEditable, CrmPerson
from atlas.integrations.errors import ProviderError


async def search(reach: Reach, email: str) -> CrmEditable | None:
    found = await needed(reach.clients.crm_changing, reach).find_by_email(reach, email)
    if len(found) > 1:
        raise ValueError("Several CRM records have this email; resolve identity before logging.")
    if not found:
        return None
    word, identifier = found[0]
    return await crm_changes.record_now(reach, word, identifier)


async def create(reach: Reach, fields: Mapping[str, str]) -> CrmEditable:
    client = needed(reach.clients.crm_changing, reach)
    rep = reach.connection.crm.user if reach.connection.crm else ""
    word, identifier = await client.create_person(reach, fields, rep=rep)
    if not identifier:
        raise ProviderError(
            "failed", "CRM creation returned no actual record ID; reconcile it.", uncertain=True
        )
    try:
        record = await crm_changes.record_now(reach, word, identifier)
        if not isinstance(record.record, CrmPerson) or fields["email"].casefold() not in {
            email.casefold() for email in record.record.emails
        }:
            raise ValueError("Created CRM identity could not be verified.")
        return record
    except (ProviderError, httpx.HTTPError, ValueError) as error:
        raise ProviderError(
            "failed",
            "Contact creation may have succeeded; read-back requires reconciliation: " + str(error),
            uncertain=True,
        ) from error
