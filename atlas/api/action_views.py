"""A tool.action card's write as the rep reads it, drawn from its exact stored call: by its tool's
declared card (`tools.action_cards`) its app, heading, labelled lines and yes word; or, for a raw
Google or Microsoft request, the exact request it sends, whose yes is Run."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlencode

from atlas.api.contracts.approvals import ActionLine, ApiRequest, ToolAction
from atlas.api.yes_words import RUN
from atlas.integrations import api_catalogue, provider_catalogues
from atlas.integrations.api_catalogue import BadCall
from atlas.store.approvals import Card
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools import action_cards, registry


@dataclass(frozen=True)
class ActionView:
    # The write's lines, or None for a raw request.
    action: ToolAction | None
    request: ApiRequest | None
    yes: str
    # What it does from its call, for a card Atlas gave no heading; "" to say its summary.
    heading: str
    no: str = "Dismiss"


def action_view(card: Card, apps: Mapping[str, str]) -> ActionView:
    """The tool.action `card` as drawn from the call stored on it; `apps` are each connection's
    app by its id (`action_cards.Call.apps`)."""
    tool = str(card.payload["tool"])
    arguments = cast(dict[str, Any], card.payload.get("arguments") or {})
    if tool in action_cards.RAW_REQUESTS:
        return ActionView(None, _raw_request(tool, arguments), RUN, "")
    target = card.payload.get("context")
    names = cast(dict[str, str], card.payload.get("names") or {})
    call = action_cards.Call(arguments, cast(dict[str, Any], target or {}), names, apps)
    declared = registry.action_card(tool)
    drawn = action_cards.drawn(declared, call)
    app = (drawn.app if declared is not None else "") or _app_reached(tool)
    lines = [ActionLine(label=label, value=value, before=was) for label, value, was in drawn.lines]
    return ActionView(ToolAction(app=app, lines=lines), None, drawn.yes, drawn.heading, drawn.no)


def _app_reached(tool: str) -> str:
    """The app a tool that doesn't say how its card reads reached: its namespace's
    (CreateLinearComment reached Linear), or, for a tool gone since, its name's first word."""
    first = registry.namespace_of(tool) or tool.split("_", 1)[0]
    return PROVIDER_NAMES.get(first) or first.capitalize() or "Atlas"


def _raw_request(tool: str, arguments: dict[str, Any]) -> ApiRequest:
    """A Google or Microsoft call made in a task, as the request it sends."""
    provider = action_cards.RAW_REQUESTS[tool]
    method_id = str(arguments.get("method") or "")
    method = provider_catalogues.methods(provider).get(method_id)
    url = ""
    if method is not None:
        try:
            url, query = api_catalogue.request(method, dict(arguments.get("parameters") or {}))
            url = f"{url}?{urlencode(query, doseq=True)}" if query else url
        except BadCall:
            url = method.url
    body = arguments.get("body")
    return ApiRequest(
        app=PROVIDER_NAMES[provider],
        method_id=method_id,
        http_method=method.http_method if method else "",
        url=url,
        body=json.dumps(body, indent=2, ensure_ascii=False) if body else "",
    )
