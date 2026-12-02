"""Google observation uses provider-owned cursors and current resources through HTTP."""

import json

import httpx
import pytest

from atlas.integrations import google_observation


@pytest.mark.anyio
async def test_gmail_watch_selects_the_project_topic_and_leaves_out_spam_and_the_bin() -> None:
    seen: list[httpx.Request] = []

    def receive(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"historyId": "42", "expiration": "1792000000000"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(receive)) as http:
        result = await google_observation.watch_gmail(http, "access", "projects/atlas/topics/mail")
    assert result == {"historyId": "42", "expiration": "1792000000000"}
    assert seen[0].url.path == "/gmail/v1/users/me/watch"
    assert json.loads(seen[0].content) == {
        "topicName": "projects/atlas/topics/mail",
        "labelIds": ["SPAM", "TRASH"],
        "labelFilterBehavior": "exclude",
    }
