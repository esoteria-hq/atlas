"""Basic Graph subscription creation, renewal and cleanup with immutable Outlook identities."""

from datetime import UTC, datetime
from typing import Any

import httpx

from atlas.integrations.errors import provider_error
from atlas.integrations.graph_event_bindings import ONE_DRIVE, Binding
from atlas.integrations.microsoft import GRAPH
from atlas.integrations.url_parts import segment


async def create(
    http: httpx.AsyncClient, token: str, bound: Binding, expires_at: float
) -> dict[str, Any]:
    resource = ONE_DRIVE if bound.own_drive else bound.resource
    body = {
        "changeType": "updated"
        if bound.product == "drive"
        else "created"
        if bound.product == "transcripts"
        else "created,updated,deleted",
        "resource": resource,
        "notificationUrl": bound.notification_url,
        "lifecycleNotificationUrl": bound.notification_url,
        "expirationDateTime": datetime.fromtimestamp(expires_at, UTC).isoformat(),
        "clientState": bound.client_state,
        "includeResourceData": False,
    }
    return await _send(http, token, "POST", "/subscriptions", body)


async def renew(
    http: httpx.AsyncClient, token: str, bound: Binding, expires_at: float
) -> dict[str, Any]:
    return await _send(
        http,
        token,
        "PATCH",
        "/subscriptions/" + segment(bound.subscription_id),
        {"expirationDateTime": datetime.fromtimestamp(expires_at, UTC).isoformat()},
    )


async def reauthorize(http: httpx.AsyncClient, token: str, bound: Binding) -> None:
    await _send(
        http, token, "POST", "/subscriptions/" + segment(bound.subscription_id) + "/reauthorize", {}
    )


async def delete(http: httpx.AsyncClient, token: str, subscription_id: str) -> None:
    await _send(http, token, "DELETE", "/subscriptions/" + segment(subscription_id), None)


async def _send(
    http: httpx.AsyncClient, token: str, method: str, path: str, body: dict[str, Any] | None
) -> dict[str, Any]:
    response = await http.request(
        method,
        GRAPH + path,
        json=body,
        headers={"Authorization": "Bearer " + token, "Prefer": 'IdType="ImmutableId"'},
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.json() if response.content else {}
