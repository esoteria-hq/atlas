"""Google observation uses provider-owned cursors and current resources through HTTP."""

import json

import httpx
import pytest

from atlas.integrations import gmail, google_calendar_reading, google_drive, google_observation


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


@pytest.mark.anyio
async def test_empty_body_google_responses_return_empty_results() -> None:
    empty = httpx.MockTransport(lambda _request: httpx.Response(200, content=b""))
    async with httpx.AsyncClient(transport=empty) as http:
        assert await gmail.thread_ids(http, "access", "contract followup", limit=10) == []
        assert await gmail.message_ids(
            http, "access", after=1000.0, before=None, page_token=None, size=10
        ) == ([], None)
        assert await google_observation.drive_modified_since(http, "access", 1000.0) == ([], False)
        assert await google_observation.calendar_page(http, "access", "primary", "tok", None) == {}
        assert await google_observation.drive_page(http, "access", "tok") == {}
        changed = await google_calendar_reading.changes(http, "access", "tok", page_token=None)
        assert changed is not None and changed.meetings == []
        assert await google_drive.search(http, "access", "trashed = false", limit=10) == []
