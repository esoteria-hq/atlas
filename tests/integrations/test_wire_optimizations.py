"""Connector wire optimizations: partial response masks, ETag revalidation, schema caching,
streaming early abort, and compact JSON payloads."""

import gzip
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from atlas.api import graph_delta_recovery
from atlas.integrations import (
    dataverse_api,
    github_http,
    gmail,
    google_calendar,
    google_documents,
    google_observation,
    google_push_auth,
    mcp_stream,
    outlook,
    outlook_calendar,
    outlook_calendar_reading,
    outlook_people,
    search_providers,
    web_pictures,
    youtube,
)
from atlas.integrations.calendar_types import EventFields
from atlas.integrations.graph_event_bindings import Binding
from atlas.integrations.mail_types import Outgoing
from atlas.web_providers import PROVIDERS

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _google_handler(seen: list[httpx.Request], request: httpx.Request) -> httpx.Response:
    seen.append(request)
    path = request.url.path
    if path.endswith("/calendarList"):
        return httpx.Response(
            200,
            json={"items": [{"id": "primary", "summary": "Main", "primary": True}]},
        )
    if path.endswith("/events"):
        if request.method == "POST":
            return httpx.Response(200, json={"id": "ev-new"})
        return httpx.Response(200, json={"items": [{"id": "ev-1"}], "nextSyncToken": "s1"})
    if "/events/" in path:
        return httpx.Response(
            200,
            json={
                "id": "ev-1",
                "summary": "Sync",
                "start": {"dateTime": "2026-12-10T12:00:00Z"},
                "end": {"dateTime": "2026-12-10T13:00:00Z"},
                "attendees": [{"email": "dan@acme.com", "self": True}],
                "organizer": {"email": "other@acme.com"},
            },
        )
    if path.endswith("/threads"):
        return httpx.Response(200, json={"threads": [{"id": "t1"}]})
    if "/threads/" in path:
        return httpx.Response(
            200,
            json={
                "id": "t1",
                "messages": [
                    {
                        "id": "m1",
                        "labelIds": ["INBOX"],
                        "snippet": "hi",
                        "internalDate": "1700000000000",
                        "payload": {
                            "headers": [
                                {"name": "From", "value": "a@example.com"},
                                {"name": "Subject", "value": "Hi"},
                                {"name": "Date", "value": "Thu, 10 Dec 2026 12:00:00 +0000"},
                                {"name": "Message-ID", "value": "<m1@example.com>"},
                            ]
                        },
                    }
                ],
            },
        )
    if "/messages/" in path:
        return httpx.Response(
            200,
            json={
                "id": "m1",
                "threadId": "t1",
                "internalDate": "1700000000000",
                "labelIds": ["INBOX"],
                "payload": {
                    "headers": [{"name": "From", "value": "a@example.com"}],
                    "parts": [
                        {
                            "partId": "1",
                            "filename": "deck.pdf",
                            "mimeType": "application/pdf",
                            "body": {"attachmentId": "att-1", "size": 1234},
                        }
                    ],
                },
            },
        )
    if path.endswith("/profile"):
        return httpx.Response(200, json={"historyId": "99"})
    if path.endswith("/labels"):
        return httpx.Response(200, json={"labels": [{"id": "L1", "name": "Atlas"}]})
    if path.endswith("/settings/sendAs"):
        return httpx.Response(
            200, json={"sendAs": [{"sendAsEmail": "dan@acme.com", "isPrimary": True}]}
        )
    if "/v1/documents/" in path:
        return httpx.Response(200, json={"title": "Doc"})
    if "/v1/presentations/" in path:
        return httpx.Response(200, json={"title": "Deck"})
    if path.endswith(("/youtube/v3/search", "/youtube/v3/videos", "/youtube/v3/playlistItems")):
        return httpx.Response(200, json={"items": []})
    raise AssertionError(f"Unexpected request: {request.method} {request.url}")


@pytest.mark.anyio
async def test_google_partial_response_fields_masks() -> None:
    seen: list[httpx.Request] = []
    transport = httpx.MockTransport(lambda request: _google_handler(seen, request))
    async with httpx.AsyncClient(transport=transport) as http:
        await google_observation.calendar_page(http, "tok", "primary", None, None)
        await google_calendar.events(http, "tok", start=NOW, end=NOW)
        await google_calendar.event(http, "tok", "primary", "ev-1")
        await google_calendar.create(
            http, "tok", "primary", EventFields(title="Test"), notify=False
        )
        await google_calendar.made(http, "tok", "primary", "ev-1")
        await google_calendar.respond(
            http, "tok", "primary", "ev-1", account="dan@acme.com", response="accepted"
        )
        await gmail.thread_ids(http, "tok", "hello", limit=5)
        await gmail.thread_summary(http, "tok", "t1")
        await gmail.reply_to(http, "tok", "t1", account="dan@acme.com")
        await gmail.attachment_info(http, "tok", "m1", "att-1")
        await gmail.message_headers(http, "tok", "m1")
        await gmail.find_label(http, "tok")
        await gmail.send_as_addresses(http, "tok")
        await gmail.signature(http, "tok", "dan@acme.com")
        await gmail.history_id(http, "tok")
        await google_documents.item(http, "tok", "doc-1")
        await youtube.search(http, "key", "atlas", "video", 5, None)
        await youtube.detail(http, "key", "video", "dQw4w9WgXcQ")
        await youtube.playlist(http, "key", "PL1234567890", 5, None)

    assert len(seen) >= 19
    assert all("fields" in req.url.params for req in seen)
    one_platform = {"docs.googleapis.com", "slides.googleapis.com", "sheets.googleapis.com"}
    assert all("/" not in req.url.params["fields"] for req in seen if req.url.host in one_platform)


@pytest.mark.anyio
async def test_google_push_certificates_honor_cache_control_and_etag_304() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.headers.get("if-none-match") == '"certs-v1"':
            return httpx.Response(
                304, headers={"ETag": '"certs-v1"', "Cache-Control": "public, max-age=1800"}
            )
        return httpx.Response(
            200,
            json={"k1": "pem-data"},
            headers={"ETag": '"certs-v1"', "Cache-Control": "public, max-age=1800"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        certs = google_push_auth.Certificates(http)
        first = await certs._current(1000.0)  # pyright: ignore[reportPrivateUsage] - tests cache TTL and ETag revalidation
        within_max_age = await certs._current(2000.0)  # pyright: ignore[reportPrivateUsage] - tests cache TTL and ETag revalidation
        revalidated = await certs._current(3000.0)  # pyright: ignore[reportPrivateUsage] - tests cache TTL and ETag revalidation

    assert first == ({"k1": "pem-data"}, True)
    assert within_max_age == ({"k1": "pem-data"}, True)
    assert revalidated == ({"k1": "pem-data"}, True)
    assert len(calls) == 2
    assert calls[1].headers.get("if-none-match") == '"certs-v1"'


@pytest.mark.anyio
async def test_microsoft_graph_select_masks_and_lightweight_reply_to() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path.endswith("/calendarView/delta"):
            return httpx.Response(
                200,
                json={"value": [], "@odata.deltaLink": "https://graph.microsoft.com/v1.0/delta"},
            )
        if path.endswith("/calendarView"):
            return httpx.Response(200, json={"value": []})
        if "/me/events/" in path:
            return httpx.Response(
                200,
                json={
                    "id": "e1",
                    "subject": "Call",
                    "start": {"dateTime": "2026-12-10T12:00:00", "timeZone": "UTC"},
                    "end": {"dateTime": "2026-12-10T13:00:00", "timeZone": "UTC"},
                },
            )
        if path.endswith("/me/events") and request.method == "POST":
            return httpx.Response(201, json={"id": "e-new"})
        if "/attachments/" in path:
            return httpx.Response(
                200,
                json={"id": "a1", "name": "doc.pdf", "size": 50, "contentType": "application/pdf"},
            )
        if path.endswith("/me/messages") and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "id": "m1",
                            "subject": "Proposal",
                            "from": {
                                "emailAddress": {"address": "buyer@acme.com", "name": "Buyer"}
                            },
                            "toRecipients": [{"emailAddress": {"address": "dan@acme.com"}}],
                            "receivedDateTime": "2026-12-10T10:00:00Z",
                            "isDraft": False,
                        }
                    ]
                },
            )
        if path.endswith("/me/messages") and request.method == "POST":
            return httpx.Response(201, json={"id": "draft-1"})
        if path.endswith("/me/people"):
            return httpx.Response(200, json={"value": []})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await outlook_calendar_reading.delta_page(http, "tok", since=100.0, until=200.0, link=None)
        await outlook_calendar.events(http, "tok", start=NOW, end=NOW)
        await outlook_calendar.event(http, "tok", "e1")
        await outlook_calendar.create(http, "tok", EventFields(title="Hi"), zone=None)
        await outlook.attachment_info(http, "tok", "m1", "a1")
        reply = await outlook.reply_to(http, "tok", "conv-1", account="dan@acme.com")
        await outlook.create_draft(
            http,
            "tok",
            Outgoing(
                sender_name="Dan",
                sender="dan@acme.com",
                to=["buyer@acme.com"],
                cc=[],
                bcc=[],
                subject="Hi",
                body="Hello",
            ),
        )
        await outlook_people.search(http, "tok", "buyer", limit=5)

    assert reply.in_reply_to == "m1"
    assert reply.subject == "Re: Proposal"
    select_unsupported = [
        req
        for req in seen
        if req.method in ("POST", "PATCH")
        or req.url.path.endswith("/calendarView/delta")
        or "/attachments/" in req.url.path
    ]
    select_supported = [req for req in seen if req not in select_unsupported]
    assert select_unsupported and all("$select" not in req.url.params for req in select_unsupported)
    assert select_supported and all("$select" in req.url.params for req in select_supported)
    assert not any(req.url.path.endswith("/attachments") for req in seen)

    drive_binding = Binding("c1", "drives/d1/root", "drive", "s", "sub", 1, "https://a.test", 0.0)
    cal_binding = Binding("c1", "me/events", "calendar", "s", "sub", 1, "https://a.test", 0.0)
    assert graph_delta_recovery.start(drive_binding, 1000.0)[1]["$select"] == "id"
    assert "$select" not in graph_delta_recovery.start(cal_binding, 1000.0)[1]


@pytest.mark.anyio
async def test_github_http_strips_encoding_headers_and_reuses_etag_304() -> None:
    calls: list[httpx.Request] = []
    body = json.dumps({"id": 1, "full_name": "acme/private"}).encode()
    gz = gzip.compress(body)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.headers.get("if-none-match") == '"gh-etag-1"':
            return httpx.Response(304, headers={"ETag": '"gh-etag-1"'})
        return httpx.Response(
            200,
            content=gz,
            headers={
                "Content-Type": "application/json",
                "Content-Encoding": "gzip",
                "Content-Length": str(len(gz)),
                "ETag": '"gh-etag-1"',
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        first = await github_http.request(
            http, "tok-etag-test", "GET", "/repos/acme/private", now=1.0
        )
        second = await github_http.request(
            http, "tok-etag-test", "GET", "/repos/acme/private", now=2.0
        )

    assert first == {"id": 1, "full_name": "acme/private"}
    assert second == first
    assert len(calls) == 2
    assert calls[1].headers.get("if-none-match") == '"gh-etag-1"'


@pytest.mark.anyio
async def test_dataverse_caches_table_schema_per_client() -> None:
    metadata_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal metadata_calls
        path = request.url.path
        if "EntityDefinitions" in path:
            metadata_calls += 1
            if path.endswith("EntityDefinitions(LogicalName='lead')"):
                return httpx.Response(
                    200,
                    json={
                        "LogicalName": "lead",
                        "EntitySetName": "leads",
                        "PrimaryIdAttribute": "leadid",
                        "IsOptimisticConcurrencyEnabled": True,
                    },
                )
            if path.endswith("/Attributes"):
                return httpx.Response(
                    200,
                    json={
                        "value": [
                            {
                                "LogicalName": "leadid",
                                "AttributeType": "Uniqueidentifier",
                                "IsValidForRead": True,
                            },
                            {
                                "LogicalName": "subject",
                                "AttributeType": "String",
                                "IsValidForRead": True,
                                "IsValidForCreate": True,
                                "IsValidForUpdate": True,
                            },
                        ]
                    },
                )
            return httpx.Response(
                200, json={"value": [{"LogicalName": "subject", "MaxLength": 300}]}
            )
        return httpx.Response(200, json={"value": [{"leadid": "1", "subject": "Deal"}]})

    settings = {
        "environment": "https://org.crm.dynamics.com",
        "tenant": "11111111-2222-3333-4444-555555555555",
    }
    args: dict[str, Any] = {"table": "lead", "select": ["leadid", "subject"]}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await dataverse_api.send(http, "tok", "query_records", args, settings=settings)
        first_count = metadata_calls
        await dataverse_api.send(http, "tok", "query_records", args, settings=settings)

    assert first_count == 3
    assert metadata_calls == 3


@pytest.mark.anyio
async def test_web_pictures_aborts_streaming_non_image_on_first_chunk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chunks_read = 0

    class NonImageStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            nonlocal chunks_read
            for i in range(100):
                chunks_read += 1
                yield b"<html>not a picture here</html>" + bytes([i])

        async def aclose(self) -> None:
            pass

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=NonImageStream())

    monkeypatch.setattr(web_pictures, "transport", lambda: httpx.MockTransport(handler))
    with pytest.raises(web_pictures.NotAPicture, match="PNG, JPEG, GIF or WebP"):
        await web_pictures.download("https://cdn.example/not-pic.png", 10_000_000)

    assert chunks_read == 1


@pytest.mark.anyio
async def test_mcp_stream_sends_compact_json_and_search_providers_pass_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mcp_payloads: list[bytes] = []

    def mcp_handler(request: httpx.Request) -> httpx.Response:
        mcp_payloads.append(request.content)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"ok": True}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(mcp_handler)) as http:
        await mcp_stream.post(
            http,
            "https://tools.example/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"a": 1, "b": 2}},
            {},
        )

    assert mcp_payloads == [
        b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{"a":1,"b":2}}'
    ]

    search_requests: list[httpx.Request] = []

    def search_handler(request: httpx.Request) -> httpx.Response:
        search_requests.append(request)
        if "brave.com" in request.url.host:
            return httpx.Response(200, json={"web": {"results": []}})
        return httpx.Response(200, json={"results": [{"url": "https://a.test", "text": "hello"}]})

    monkeypatch.setattr(search_providers, "transport", lambda: httpx.MockTransport(search_handler))
    search_providers.clear_caches()
    await search_providers.search(
        PROVIDERS["brave"], "k", "atlas", limit=5, time_range=None, now=NOW
    )
    await search_providers.read(PROVIDERS["exa"], "k", ["https://a.test"], now=NOW)

    assert search_requests[0].url.params["result_filter"] == "web"
    assert json.loads(search_requests[1].content)["text"] == {"maxCharacters": 32_000}
