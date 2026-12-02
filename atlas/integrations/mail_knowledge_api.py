"""Verify a Glean user's identity and keep AgentMail draft edits unscheduled."""

from collections.abc import Mapping
from typing import Any, cast

import httpx

from atlas.apps import App
from atlas.integrations import api_apps
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused


async def check_glean(
    app: App, http: httpx.AsyncClient, key: str, settings: Mapping[str, str]
) -> KeyAccount:
    """Bind one verified tenant self; missing or ambiguous identity refuses setup."""
    try:
        answer = await api_apps.run(app, http, key, "get_self", {}, settings)
    except (ProviderError, httpx.HTTPError) as error:
        raise KeyRefused(f"Glean could not verify your user token: {error}") from error
    people = answer.get("results")
    if not isinstance(people, list) or len(cast(list[Any], people)) != 1 or answer.get("errors"):
        raise KeyRefused("Glean did not return one authenticated user. Nothing was stored.")
    value: object = cast(list[Any], people)[0]
    if not isinstance(value, dict):
        raise KeyRefused("Glean did not return an authenticated user. Nothing was stored.")
    person = cast(dict[str, Any], value)
    person_id, name = person.get("obfuscatedId"), person.get("name")
    if not isinstance(person_id, str) or not person_id or not isinstance(name, str) or not name:
        raise KeyRefused("Glean did not verify your user identity. Nothing was stored.")
    metadata = person.get("metadata")
    email = cast(dict[str, Any], metadata).get("email", "") if isinstance(metadata, dict) else ""
    return KeyAccount(
        key=f"{settings['tenant']}:{person_id}",
        name=name,
        address=email if isinstance(email, str) else "",
    )


async def before_call(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    action: str,
    arguments: dict[str, Any],
    settings: Mapping[str, str],
) -> None:
    """Read the bound inbox draft; refuse edits when it is scheduled or sending."""
    if app.id != "agentmail" or action != "update_draft":
        return
    current = await api_apps.run(
        app, http, key, "get_draft", {"draft_id": arguments["draft_id"]}, settings
    )
    if current.get("draft_id") != arguments["draft_id"] or current.get("inbox_id") != settings.get(
        "inbox"
    ):
        raise ProviderError("not_allowed", "AgentMail did not verify that draft in this inbox.")
    if current.get("send_at") is not None or current.get("send_status") in {
        "scheduled",
        "sending",
    }:
        raise ProviderError(
            "not_allowed", "That draft is scheduled or sending. Atlas did not edit or send it."
        )
