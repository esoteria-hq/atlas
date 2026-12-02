"""Refresh Graph evidence around current protected binding, source and Task ownership fences: the
Microsoft family's fresh-read adapter (`fresh_reads`), which only reads."""

import sqlite3

from atlas.api import graph_calendar_wakes, graph_current, graph_state_receipts, source_authority
from atlas.api.fresh_reads import Fresh, Gone, Settled
from atlas.connections.graph_event_setup import allowed
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.graph_event_bindings import load, same_scope
from atlas.store import observations, tasks

CHANGED = "the Microsoft connection, its permissions or the binding changed"


def bound(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """Whether the binding the observation was admitted under is still the account's, at its
    revision."""
    admission = observations.admission_of(observation)
    accepted = load(admission.route) if admission.route else None
    return (
        accepted is not None
        and accepted.revision == admission.binding_revision
        and accepted.connection_id == observation.connection_id
    )


async def read(
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    _devices: Devices | None,
) -> Fresh:
    """The resource as Graph has it now. Raises Settled when there is nothing new for Atlas: mail
    the user's rules pass over, or the same state another live task already handles."""
    admission = observations.admission_of(observation)
    route = admission.route
    accepted = load(route) if route is not None else None

    def still_bound() -> bool:
        return (
            accepted is not None
            and same_scope(load(str(route)), accepted)
            and accepted.revision == admission.binding_revision
            and accepted.connection_id == observation.connection_id
        )

    reach, authorize = source_authority.guarded(
        using,
        observation.connection_id,
        admission.account_grants,
        still_bound,
        "The Graph binding, grant or Task ownership changed.",
        task=task,
    )
    authorize()
    if reach is None or accepted is None or not allowed(reach, accepted):
        raise Gone(CHANGED)
    context = await graph_current.snapshot(reach, accepted, observation.resource)
    authorize()
    if context.get("ignored_mail"):
        graph_current.record_passed_over(reach, observation.resource, context)
        raise Settled
    if accepted.product == "calendar" and observation.resource != accepted.resource:
        graph_calendar_wakes.remember(
            reach,
            str(route),
            observation.resource,
            context.get("current_event") or {},
            graph_current.fingerprint(context),
        )
    # A meeting coming near is news even when the event itself hasn't changed.
    approaching = observation.version.startswith("approaching:")
    if not approaching and graph_state_receipts.duplicate(using, task, observation, context):
        raise Settled
    return Fresh(context)
