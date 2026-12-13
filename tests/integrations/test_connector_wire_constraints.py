"""Provider protocol constraints for Microsoft Graph `$select`, YouTube empty JSON, and Gmail
masked empty-body 200 responses."""

import httpx
import pytest

from atlas.api import graph_delta_recovery
from atlas.integrations import (
    gmail,
    outlook,
    outlook_calendar,
    outlook_calendar_reading,
    research_http,
    youtube,
)
from atlas.integrations.calendar_types import EventFields
from atlas.integrations.graph_event_bindings import Binding
from atlas.integrations.mail_types import Outgoing
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail


@pytest.mark.anyio
async def test_microsoft_graph_avoids_unsupported_select_parameters() -> None:
    fake = FakeMicrosoft()
    tokens = fake.signed_in("dan@acme.com")
    fake.mailbox("dan@acme.com").add(
        OutlookMail(
            message_id="m1",
            conversation_id="conv-1",
            sender="buyer@acme.com",
            subject="Proposal",
            text="See attached",
            to=["dan@acme.com"],
            files={"quote.pdf": b"pdf-bytes"},
        )
    )

    async with httpx.AsyncClient(transport=fake) as http:
        next_link, delta_link = await outlook_calendar_reading.delta_page(
            http, tokens.access_token, since=100.0, until=200.0, link=None
        )
        new_draft = await outlook.create_draft(
            http,
            tokens.access_token,
            Outgoing("Dan", "dan@acme.com", ["buyer@acme.com"], [], [], "Hello", "Body"),
        )
        reply_draft = await outlook.create_draft(
            http,
            tokens.access_token,
            Outgoing(
                "Dan",
                "dan@acme.com",
                ["buyer@acme.com"],
                [],
                [],
                "Re: Proposal",
                "Thanks",
                thread_id="conv-1",
                in_reply_to="m1",
            ),
        )
        event_id = await outlook_calendar.create(
            http, tokens.access_token, EventFields(title="Contract sync"), zone=None
        )
        info = await outlook.attachment_info(http, tokens.access_token, "m1", "att-quote.pdf")

    assert next_link is None and delta_link
    assert new_draft and reply_draft and event_id
    assert (info.name, info.mime_type) == ("quote.pdf", "application/pdf")


def test_graph_delta_recovery_keeps_select_for_drive_and_omits_it_for_calendar() -> None:
    drive = Binding("c1", "drives/d1/root", "drive", "s", "sub", 1, "https://a.test", 0.0)
    calendar = Binding("c1", "me/events", "calendar", "s", "sub", 1, "https://a.test", 0.0)

    assert graph_delta_recovery.start(drive, 1000.0)[1]["$select"] == "id"
    assert "$select" not in graph_delta_recovery.start(calendar, 1000.0)[1]


@pytest.mark.anyio
async def test_research_http_and_youtube_handle_empty_200_body() -> None:
    def empty_200(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"")

    async with httpx.AsyncClient(transport=httpx.MockTransport(empty_200)) as http:
        assert (
            await research_http.read_json(http, "https://www.googleapis.com/youtube/v3/search")
            == {}
        )
        found = await youtube.search(http, "key", "nothing", "video", 5, None)
        missing = await youtube.detail(http, "key", "video", "dQw4w9WgXcQ")
        empty_playlist = await youtube.playlist(http, "key", "PL1234567890", 5, None)

    assert found["items"] == []
    assert found["next_cursor"] is None
    assert missing["availability"] == "unavailable"
    assert empty_playlist["items"] == []


@pytest.mark.anyio
async def test_fake_google_returns_empty_body_on_masked_zero_match_gmail_lists() -> None:
    fake = FakeGoogle()
    tokens = fake.signed_in("dan@acme.com")

    async with httpx.AsyncClient(transport=fake) as http:
        raw_threads = await http.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/threads",
            params={"q": "nonexistent", "fields": "threads(id)"},
            headers={"Authorization": f"Bearer {tokens.access_token}"},
        )
        raw_messages = await http.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages",
            params={"q": "after:1000", "fields": "nextPageToken,messages(id)"},
            headers={"Authorization": f"Bearer {tokens.access_token}"},
        )
        threads = await gmail.thread_ids(http, tokens.access_token, "nonexistent", limit=5)
        messages, next_page = await gmail.message_ids(
            http, tokens.access_token, after=1000.0, before=None, page_token=None, size=10
        )

    assert raw_threads.status_code == 200 and raw_threads.content == b""
    assert raw_messages.status_code == 200 and raw_messages.content == b""
    assert threads == []
    assert (messages, next_page) == ([], None)
