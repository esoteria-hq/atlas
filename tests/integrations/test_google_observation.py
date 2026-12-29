"""Google observation uses provider-owned cursors and current resources through HTTP."""

import httpx
import pytest

from atlas.integrations import gmail, google_calendar_reading, google_drive, google_observation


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
