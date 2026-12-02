"""Refresh business and declared-resource observations before Atlas judges private outcomes: the
business family's fresh-read adapter (`fresh_reads`), which only reads."""

from atlas.api import (
    business_crm_context,
    business_invoices,
    business_observers,
    declared_current,
    source_authority,
)
from atlas.api.fresh_reads import Fresh, Gone
from atlas.connections.reach import Using, reach_by_id
from atlas.devices.devices import Devices
from atlas.integrations.errors import ProviderError
from atlas.store import observations, tasks

GONE = "the record can no longer be read, or the connection changed"


async def read(
    using: Using,
    _task: tasks.Task,
    observation: observations.Observation,
    _devices: Devices | None,
) -> Fresh:
    """The record as its app has it now; raises Gone once it can no longer be read."""
    context = await _current(using, observation)
    if context is None:
        raise Gone(GONE)
    return Fresh(context)


async def _current(using: Using, observation: observations.Observation) -> dict[str, object] | None:
    original = reach_by_id(using, observation.connection_id)
    if original is None:
        return None
    reach = business_observers.guarded(original)
    if reach is None:
        return None
    if observation.source == "declared.changed":
        return await declared_current.observation(using, observation)
    prefix, name, identifier = observation.resource.split(":", 2)
    if prefix == "finance" and reach.connection.provider in business_invoices.PROVIDERS:
        current_finance = await business_invoices.current(reach, name, identifier)
        if not source_authority.permits(reach):
            return None
        if not current_finance:
            raise ProviderError(
                "not_found", "This payment record is outside the current read bound."
            )
        return {
            "provider": reach.connection.provider,
            "current_record": current_finance,
            "complete_history": False,
            "instruction": (
                "Invoice sent, payment authorized, invoice paid and refund "
                "confirmed are different stages. Financial writes still use "
                "existing authority gates. Missing rates or historical coverage "
                "remain unknown."
            ),
        }
    if prefix != "crm" or reach.connection.provider not in business_observers.CRM_PROVIDERS:
        raise ProviderError("not_allowed", "This business source reference is unsupported.")
    return await business_crm_context.read(reach, observation, name, identifier)
