"""A superseded Calendar or Drive notification channel is stopped at Google, not left to expire."""

import json

import httpx
import pytest

from atlas.integrations import google_channel_bindings as channels

CHANNEL = channels.Channel(
    "a" * 32, "b" * 32, "primary", "google-resource-1", "token", 2.0, "connection", 1
)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("product", "path"),
    [("calendar", "/calendar/v3/channels/stop"), ("drive", "/drive/v3/channels/stop")],
)
async def test_stopping_a_channel_names_it_and_its_resource(product: str, path: str) -> None:
    seen: list[httpx.Request] = []

    def receive(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    async with httpx.AsyncClient(transport=httpx.MockTransport(receive)) as http:
        await channels.stop(http, "access", product, CHANNEL)
    assert [(request.method, request.url.path) for request in seen] == [("POST", path)]
    assert json.loads(seen[0].content) == {"id": "a" * 32, "resourceId": "google-resource-1"}
    assert seen[0].headers["authorization"] == "Bearer access"
