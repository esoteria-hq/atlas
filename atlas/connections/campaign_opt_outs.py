"""Remove exclusions from every bound owned provider queue; failed removals pause and retry.

The retained exclusion and provider roster are the durable pending work, surviving task or chat
completion and restart. Removing a recipient and pausing only reduce sending; neither needs a
new review decision. Mailbox campaigns check the same exclusions before each send.
"""

import logging
from dataclasses import replace
from typing import Any

import httpx

from atlas.campaign_types import Campaign
from atlas.connections import campaign_controls, campaign_updates, instantly_leads
from atlas.connections.reach import Using, reach_bound
from atlas.integrations.errors import ProviderError
from atlas.store import campaign_events, campaign_providers, campaigns

logger = logging.getLogger(__name__)


async def suppress(email: str, using: Using, *, source_campaign: str) -> list[str]:
    """Remove this opt-out from every owned provider queue, including Stacked campaigns. Return
    the names reconciled; a failed removal retains its roster, pauses and is retried by `retry`."""
    email = email.casefold()
    using = replace(using, before_request=None, stopped=None)
    left: list[str] = []
    for campaign_id in campaign_providers.owned_ids(using.database):
        campaign = campaigns.find(using.database, campaign_id)
        found = campaign_providers.find(using.database, campaign_id)
        if campaign is None or found is None:
            continue
        if not any(_of(lead) == email for lead in found["leads"].values()):
            continue
        if await _remove(campaign, found, email, using, source_campaign):
            left.append(campaign.plan.name)
    return left


async def retry(using: Using) -> None:
    """Reconcile any owned roster still containing an exclusion, without another task or rep
    message. Failed provider reads/deletes retain that work for the next pass or process."""
    excluded: set[str] = set()
    for campaign_id in campaign_providers.owned_ids(using.database):
        found = campaign_providers.find(using.database, campaign_id)
        if found:
            _, dropped = instantly_leads.without_left_out(
                using.database, list(found["leads"].values())
            )
            excluded.update(dropped)
    for email in excluded:
        await suppress(email, using, source_campaign="exclusion")


async def _remove(
    campaign: Campaign, found: dict[str, Any], email: str, using: Using, source: str
) -> bool:
    reach = reach_bound(using, found["connection_id"])
    try:
        if reach is None:
            raise ValueError("The bound provider workspace is unavailable.")
        leads = await instantly_leads.campaign_leads(reach, found["external_id"])
        for lead in [lead for lead in leads if _of(lead) == email]:
            if not lead.get("id"):
                raise ValueError("The provider omitted the queued lead's identity.")
            await campaign_updates.call(reach, "deleteLead", str(lead["id"]), {})
    except (ProviderError, httpx.HTTPError, ValueError) as error:
        logger.warning("couldn't remove an exclusion from campaign %s: %s", campaign.id, error)
        campaigns.pause_for_safety(using.database, campaign.id, "", now=using.clock().timestamp())
        await campaign_controls.pause(campaign.id, using)
        return False
    current = campaign_providers.find(using.database, campaign.id)
    if current is None or (current["connection_id"], current["external_id"]) != (
        found["connection_id"],
        found["external_id"],
    ):
        return False
    found = current
    kept = {row: lead for row, lead in found["leads"].items() if _of(lead) != email}
    campaign_providers.prepared(
        using.database, campaign.id, found, kept, found["sequence"], found["revision"]
    )
    if found["launch_operation_id"]:
        _recorded(campaign, found, email, source, using)
    return True


def _of(lead: dict[str, Any]) -> str:
    return str(lead.get("email", "")).casefold()


def _recorded(
    campaign: Campaign, found: dict[str, Any], email: str, source: str, using: Using
) -> None:
    campaign_events.record(
        using.database,
        campaign_id=campaign.id,
        operation_id=found["launch_operation_id"],
        connection_id=found["connection_id"],
        external_id=f"opt-out:{source}:{email}",
        kind="optout",
        thread_id="",
        occurred_at=using.clock().isoformat(),
        recipient=email,
        sequence_step_id="provider",
        evidence={
            "provider": found["provider"],
            "provider_campaign_id": found["external_id"],
            "kind": "retained exclusion",
            "campaign_id": source,
        },
        now=using.clock().timestamp(),
    )
