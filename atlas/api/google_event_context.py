"""Google investigations reread current resources under the original protected selection: the
Google family's fresh-read adapter (`fresh_reads`), which only reads."""

import sqlite3

from atlas.api import drive_comments, google_current, source_authority
from atlas.api.fresh_reads import Fresh, Gone
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations import google_event_bindings
from atlas.store import observations, tasks

CHANGED = "the Google connection, its permissions or the binding changed"


def bound(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """Whether the binding the observation was admitted under is still the account's, at its
    revision, for its product."""
    admission = observations.admission_of(observation)
    accepted = google_event_bindings.load(admission.route) if admission.route else None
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
    accepted = google_event_bindings.load(route) if route is not None else None
    resource, item = observation.context.get("selected_resource"), observation.context.get("item")

    def selected() -> bool:
        return (
            accepted is not None
            and google_event_bindings.load(str(route)) == accepted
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
        or not isinstance(resource, str)
        or not isinstance(item, str)
        or (accepted.product == "chat" and not item.startswith(resource + "/messages/"))
        or (
            accepted.product == "drive"
            and resource != google_event_bindings.WHOLE_DRIVE
            and item != resource
        )
    ):
        raise Gone("the Google item is outside what the binding watches, or the binding changed")
    authorize()
    current = await google_current.snapshot(reach, accepted.product, resource, item)
    # A document is read again with its open comments, as a comment may be the change that woke
    # Atlas (ESO-243).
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
