"""An event trigger's exact item must be inside the installed coverage of an app that tells Atlas of
a change, and a Drive file must be one Drive tells Atlas of."""

import sqlite3

import httpx

from atlas.api.contracts.routines import EventTrigger, RoutineTrigger
from atlas.connections import files
from atlas.connections.reach import Using, reach_by_id
from atlas.integrations import google, google_event_bindings, graph_event_bindings
from atlas.integrations.errors import ProviderError


async def drive_file_heard(using: Using, trigger: RoutineTrigger) -> None:
    """ValueError when the trigger names one Drive file Drive doesn't show Atlas. An account that
    holds only `drive.file` hears of changes to the files Atlas made alone, so a routine on any
    other would never start; one that granted all of Drive earlier hears of every file."""
    if (
        trigger.kind != "event"
        or trigger.source != "google.drive"
        or trigger.connection_id is None
        or trigger.resource in (None, google_event_bindings.WHOLE_DRIVE)
    ):
        return
    reach = reach_by_id(using, trigger.connection_id)
    if reach is None or google.all_of_drive(reach.connection.scopes):
        return
    try:
        await files.item(reach, trigger.resource)
    except httpx.HTTPError as error:
        raise ValueError(
            f"Atlas couldn't look at the file in Google Drive just now: {error}"
        ) from None
    except ProviderError as error:
        if error.kind != "not_found":
            raise ValueError(
                f"Atlas couldn't look at the file in Google Drive just now: {error}"
            ) from None
        raise ValueError(
            "Google Drive tells Atlas of changes only to the files Atlas made in this account, so"
            f" a routine can't start when {trigger.resource} changes. Run it on a schedule"
            " instead, reading the file by its link each time."
        ) from None


def account(database: sqlite3.Connection, trigger: EventTrigger) -> None:
    """ValueError when the trigger's exact item is outside its account's installed coverage."""
    resource = trigger.resource
    if resource is None or trigger.connection_id is None:
        return
    connection_id = trigger.connection_id
    if trigger.source.startswith("google."):
        product = trigger.source.removeprefix("google.")
        covered = any(
            binding.product == product
            and any(
                resource == selected
                or product == "drive"
                and selected == google_event_bindings.WHOLE_DRIVE
                or product == "calendar"
                and resource.startswith(selected + "/")
                for selected in binding.resources
            )
            for _, binding in google_event_bindings.for_connection(connection_id)
        )
    elif trigger.source.startswith("graph."):
        product = trigger.source.removeprefix("graph.")
        covered = any(
            binding.product == product
            and (
                graph_event_bindings.canonical_resource(binding, resource) is not None
                or product == "drive"
                and resource.startswith(binding.resource.removesuffix("/root") + "/items/")
            )
            for _, binding in graph_event_bindings.for_connection(connection_id)
        )
    else:
        return
    if not covered:
        raise ValueError("The selected resource is outside installed event coverage.")
