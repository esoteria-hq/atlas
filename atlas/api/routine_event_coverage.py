"""An event trigger's exact item must be inside the installed coverage of an app that tells Atlas of
a change."""

import sqlite3

from atlas.api.contracts.routines import EventTrigger
from atlas.integrations import google_event_bindings, graph_event_bindings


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
