"""Google investigations reread current resources under the original protected selection: the
Google family's fresh-read adapter (`fresh_reads`), which only reads."""

import sqlite3

from atlas.api import drive_comments, google_current, google_observers, source_authority
from atlas.api.fresh_reads import Fresh, Gone
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations import google_event_bindings
from atlas.store import connections, observations, tasks

CHANGED = "the Google connection, its permissions or the binding changed"


def _load_binding(
    database: sqlite3.Connection, observation: observations.Observation, route: str | None
) -> google_event_bindings.Binding | None:
    if not route:
        return None
    if route in google_observers.UNTOLD_ROUTES:
        account = connections.find_connection(database, observation.connection_id)
        if account is None or account.provider != "google" or account.state != "connected":
            return None
        return google_observers.untold_binding(observation.connection_id, route)
    return google_event_bindings.load(route)


def bound(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """Whether the binding the observation was admitted under is still the account's, at its
    revision, for its product."""
    admission = observations.admission_of(observation)
    accepted = _load_binding(database, observation, admission.route)
    return (
        accepted is not None
        and accepted.revision == admission.binding_revision
        and accepted.connection_id == observation.connection_id
        and observation.source == "google." + accepted.product
    )


async def read(
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    _devices: Devices | None,
) -> Fresh:
    """The selected item as it is now; raises Gone when it is outside what the binding watches."""
    admission = observations.admission_of(observation)
    route = admission.route
    accepted = _load_binding(using.database, observation, route)
    resource, item = observation.context.get("selected_resource"), observation.context.get("item")

    def selected() -> bool:
        return (
            accepted is not None
            and _load_binding(using.database, observation, route) == accepted
            and accepted.revision == admission.binding_revision
            and accepted.connection_id == observation.connection_id
            and observation.source == "google." + accepted.product
            and resource in accepted.resources
        )

    reach, authorize = source_authority.guarded(
        using,
        observation.connection_id,
        admission.account_grants,
        selected,
        "The Google source selection or task ownership changed.",
        task=task,
    )
    if (
        reach is None
        or accepted is None
        or (
            route in google_observers.UNTOLD_ROUTES
            and not reach.allows(google_observers.PRODUCT_NAMES[accepted.product])
        )
        or not isinstance(resource, str)
        or not isinstance(item, str)
        or (
            accepted.product == "drive"
            and resource != google_event_bindings.WHOLE_DRIVE
            and item != resource
        )
    ):
        raise Gone("the Google item is outside what the binding watches, or the binding changed")
    authorize()
    current = await google_current.snapshot(reach, accepted.product, resource, item)
    if accepted.product == "drive" and (
        comments := await drive_comments.open_now(reach, item, current)
    ):
        current["open_comments"] = comments
    authorize()
    if observation.version.startswith("approaching:"):
        current["approaching_meeting"] = True
        current["meeting_held"] = False
        current["meaning"] = (
            "A preparation timer woke this investigation. Verify the current "
            "start and cancellation state, and coordinate existing pre-meeting work. "
            "A calendar event does not prove the meeting was held."
        )
    return Fresh(current)
