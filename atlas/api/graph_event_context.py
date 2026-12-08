"""Refresh Graph evidence around current protected binding, source and Task ownership fences: the
Microsoft family's fresh-read adapter (`fresh_reads`), which only reads."""

import sqlite3

from atlas.api import (
    graph_calendar_wakes,
    graph_current,
    graph_observers,
    graph_state_receipts,
    source_authority,
)
from atlas.api.fresh_reads import Fresh, Gone, Settled
from atlas.connections.graph_event_setup import allowed
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.graph_event_bindings import Binding, load, same_scope
from atlas.store import connections, observations, tasks

CHANGED = "the Microsoft connection, its permissions or the binding changed"


def _load_binding(
    database: sqlite3.Connection, observation: observations.Observation, route: str | None
) -> Binding | None:
    if not route:
        return None
    if route in graph_observers.UNTOLD_ROUTES:
        account = connections.find_connection(database, observation.connection_id)
        if account is None or account.provider != "microsoft" or account.state != "connected":
            return None
        return graph_observers.untold_binding(
            database, observation.connection_id, route, observation.resource
        )
    return load(route)


def bound(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """Whether the binding the observation was admitted under is still the account's, at its
    revision."""
    admission = observations.admission_of(observation)
    accepted = _load_binding(database, observation, admission.route)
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
    accepted = _load_binding(using.database, observation, route)

    def still_bound() -> bool:
        if accepted is None:
            return False
        current = _load_binding(using.database, observation, route)
        same = (
            current == accepted
            if route in graph_observers.UNTOLD_ROUTES
            else same_scope(current, accepted)
        )
        return (
            same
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
    approaching = observation.version.startswith("approaching:")
    if not approaching and graph_state_receipts.duplicate(using, task, observation, context):
        raise Settled
    return Fresh(context)
