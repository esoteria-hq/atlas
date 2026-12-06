"""Routines to start from, on the socket (`store.routine_templates`): each with the apps it needs,
whether they are connected, in the same words `routine.save` checks a routine's needs by
(`routine_needs`), Atlas's suggestion of the same work while its evidence holds, and Atlas's own
routine that does it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import routine_needs, routine_suggestions
from atlas.api.contracts.routines import (
    RoutineSuggestionView,
    RoutineTemplatesParams,
    RoutineTemplatesResult,
    RoutineTemplateView,
)
from atlas.store.connections import PROVIDER_NAMES, list_connections
from atlas.store.routine_templates import TEMPLATES, RoutineTemplate

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# A need as the uses line names it, by the app serving it (None: no app does) where that isn't
# the app's own name; any other by the app's.
_NAMED: dict[str, dict[str | None, str]] = {
    "email": {"google": "Gmail", "microsoft": "Outlook", None: "Email"},
    "calendar": {"google": "Calendar", "microsoft": "Calendar", None: "Calendar"},
    "crm": {None: "CRM"},
}


def _view(
    template: RoutineTemplate, connected: list[str], suggestion: RoutineSuggestionView | None
) -> RoutineTemplateView:
    serving = {
        need: next((app for app in connected if app in routine_needs.apps_serving(need)), None)
        for need in template.needs
    }
    names = [
        _NAMED.get(need, {}).get(app) or PROVIDER_NAMES[app or need]
        for need, app in serving.items()
    ]
    return RoutineTemplateView(
        id=template.id,
        name=template.name,
        description=template.description,
        instruction=template.instruction,
        schedule=template.schedule,
        needs=list(template.needs),
        fits=None not in serving.values(),
        uses=", ".join(names) or None,
        suggestion=suggestion,
        done_by=template.done_by,
    )


async def list_templates(
    connection: RpcConnection, params: RoutineTemplatesParams
) -> RoutineTemplatesResult:
    live = {view.id: view for view in await routine_suggestions.views(connection, None)}
    connected = [
        each.provider
        for each in sorted(list_connections(connection.database), key=lambda c: c.connected_at)
    ]
    return RoutineTemplatesResult(
        templates=[
            _view(each, connected, live.get(each.suggested_as or each.id)) for each in TEMPLATES
        ]
    )
