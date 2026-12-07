"""Current exact CRM record evidence retains account ownership and the Rolodex pages linking it."""

from dataclasses import asdict

from atlas.api import business_observers, source_authority
from atlas.connections import crm_changes, crm_reading
from atlas.connections.reach import Reach
from atlas.integrations.crm_types import as_json
from atlas.integrations.errors import ProviderError
from atlas.store import observations
from atlas.store.rolodex_people import accounts_of, crm_links_in


async def read(
    reach: Reach, observation: observations.Observation, name: str, identifier: str
) -> dict[str, object] | None:
    crm_object = next((o for o in crm_reading.objects(reach) if o.name == name), None)
    if crm_object is None:
        raise ProviderError("not_allowed", "This CRM crm_object is no longer readable.")
    if crm_object.kind in {"person", "deal"}:
        current = await crm_changes.record_now(reach, crm_object.word, identifier)
        record = current.record
    else:
        cursor = None
        record = None
        for _ in range(10):
            page = await crm_reading.page(
                reach,
                crm_object,
                since=max(0, observation.occurred_at - 1),
                until=None,
                newest_first=False,
                cursor=cursor,
                on=business_observers.read_in(reach),
            )
            record = next((r for r in page.records if r.id == identifier), None)
            if record or not page.cursor:
                break
            cursor = page.cursor
        if record is None:
            raise ProviderError(
                "not_found",
                (
                    "This CRM record is unavailable within the current read bound; "
                    "absence does not prove completion."
                ),
            )
    if not source_authority.permits(reach):
        return None
    if not record.rep_owns and crm_object.kind != "activity":
        raise ProviderError("not_allowed", "This CRM record is now owned by a teammate.")
    linked = [
        asdict(link)
        for link in crm_links_in(accounts_of(reach.connection))
        if (link.word, link.record_id) == (crm_object.word.lower(), identifier)
    ]
    return {
        "provider": reach.connection.provider,
        "current_record": as_json(record),
        "rolodex_link": linked or None,
        "complete_history": False,
        "instruction": (
            "CRM stages and logged actions are evidence, not fulfilment "
            "of an unrelated goal. Current provider facts do not overwrite "
            "explicit user corrections."
        ),
    }
