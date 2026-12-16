"""Outlook bulk Graph `$batch` operations, `.eml` export, attachment download, and OData
`$filter` fallback search."""

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from atlas.connections import microsoft
from atlas.crm_account import CrmAccount
from atlas.integrations import outlook
from atlas.integrations.errors import ProviderError
from atlas.integrations.limits import Limit
from atlas.integrations.mail_types import SearchFields

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]


class _FakeLine:
    def __init__(self, http: httpx.AsyncClient, token: str = "tok-outlook") -> None:
        self.http = http
        self.account = "alex@contoso.com"
        self.crm: CrmAccount | None = None
        self.settings: Mapping[str, str] = {}
        self.scopes: tuple[str, ...] = ()
        self._token = token
        self.calls = 0

    def now(self) -> float:
        return 0.0

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T:
        self.calls += 1
        return await request(self._token)

    def presents(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    async def keep_within(self, limits: tuple[Limit, ...], kind: str, *, units: int = 1) -> None:
        return None

    def at_once(self, most: int) -> asyncio.Semaphore:
        return asyncio.Semaphore(most)


async def test_bulk_modify_chunks_over_twenty_ids_into_two_batch_requests() -> None:
    batches: list[list[Json]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1.0/$batch"
        assert request.headers["authorization"] == "Bearer tok"
        payload = json.loads(request.content)
        reqs: list[Json] = payload["requests"]
        batches.append(reqs)
        responses: list[Json] = [
            {"id": item["id"], "status": 200, "body": {}} for item in reversed(reqs)
        ]
        return httpx.Response(200, json={"responses": responses})

    ids = [f"msg-{i}" for i in range(25)]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        result = await outlook.bulk_modify_messages(http, "tok", ids, "archive")

    assert [len(chunk) for chunk in batches] == [20, 5]
    assert result.succeeded == tuple(ids)
    assert result.failed == ()
    first_sub = batches[0][0]
    assert first_sub["method"] == "POST"
    assert first_sub["url"] == "/me/messages/msg-0/move"
    assert first_sub["body"] == {"destinationId": "archive"}


async def test_bulk_modify_reports_partial_failures_across_batches() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        reqs: list[Json] = json.loads(request.content)["requests"]
        responses: list[Json] = []
        for item in reqs:
            url = str(item["url"])
            if url.endswith("/msg-2"):
                responses.append(
                    {
                        "id": item["id"],
                        "status": 404,
                        "body": {"error": {"code": "ErrorItemNotFound", "message": "Gone."}},
                    }
                )
            elif url.endswith("/msg-21"):
                responses.append(
                    {
                        "id": item["id"],
                        "status": 429,
                        "body": {"error": {"code": "ApplicationThrottled", "message": "Busy."}},
                    }
                )
            else:
                responses.append({"id": item["id"], "status": 204})
        return httpx.Response(200, json={"responses": responses})

    ids = [f"msg-{i}" for i in range(22)]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        result = await outlook.bulk_modify_messages(http, "tok", ids, "delete")

    assert calls == 2
    assert len(result.succeeded) == 20
    assert "msg-2" not in result.succeeded
    assert "msg-21" not in result.succeeded
    assert result.failed == (
        ("msg-2", "ErrorItemNotFound: Gone."),
        ("msg-21", "ApplicationThrottled: Busy."),
    )


@pytest.mark.parametrize(
    ("operation", "destination", "method", "suffix", "body"),
    [
        ("archive", None, "POST", "/move", {"destinationId": "archive"}),
        ("move", "folder-42", "POST", "/move", {"destinationId": "folder-42"}),
        ("delete", None, "DELETE", "", None),
        ("flag", None, "PATCH", "", {"flag": {"flagStatus": "flagged"}}),
        ("unflag", None, "PATCH", "", {"flag": {"flagStatus": "notFlagged"}}),
        ("mark_read", None, "PATCH", "", {"isRead": True}),
        ("mark_unread", None, "PATCH", "", {"isRead": False}),
    ],
)
async def test_bulk_modify_builds_expected_graph_subrequest_for_every_operation(
    operation: outlook.BulkMailOp,
    destination: str | None,
    method: str,
    suffix: str,
    body: Json | None,
) -> None:
    seen: list[Json] = []

    def handler(request: httpx.Request) -> httpx.Response:
        reqs: list[Json] = json.loads(request.content)["requests"]
        seen.extend(reqs)
        return httpx.Response(200, json={"responses": [{"id": reqs[0]["id"], "status": 200}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        result = await outlook.bulk_modify_messages(
            http, "tok", ["m-1"], operation, destination_folder_id=destination
        )

    assert result == outlook.BulkMailResult(succeeded=("m-1",), failed=())
    assert seen[0]["method"] == method
    assert seen[0]["url"] == f"/me/messages/m-1{suffix}"
    assert seen[0].get("body") == body


async def test_bulk_modify_validates_move_destination_and_empty_ids() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        assert await outlook.bulk_modify_messages(http, "tok", [], "archive") == (
            outlook.BulkMailResult()
        )
        with pytest.raises(ValueError, match="destination_folder_id"):
            await outlook.bulk_modify_messages(http, "tok", ["m-1"], "move")

    assert calls == 0


async def test_bulk_modify_raises_provider_error_on_outer_batch_failure() -> None:
    transport = httpx.MockTransport(lambda _req: httpx.Response(401, json={"error": {}}))
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(ProviderError) as exc:
            await outlook.bulk_modify_messages(http, "tok", ["m-1"], "mark_read")

    assert exc.value.kind == "token_refused"


async def test_export_eml_returns_raw_rfc822_bytes_and_raises_on_404() -> None:
    raw = b"From: sender@example.com\r\nSubject: Invoice\r\n\r\nHello\r\n"
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/m-missing/$value"):
            return httpx.Response(404, json={"error": {"code": "ErrorItemNotFound"}})
        return httpx.Response(200, content=raw, headers={"Content-Type": "text/plain"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        exported = await outlook.export_eml(http, "tok", "m-123")
        with pytest.raises(ProviderError) as missing:
            await outlook.export_eml(http, "tok", "m-missing")

    assert exported == raw
    assert seen[0].url.path == "/v1.0/me/messages/m-123/$value"
    assert missing.value.kind == "not_found"


async def test_outlook_attachment_download_decodes_base64_bytes() -> None:
    expected = b"%PDF-1.7 sample attachment bytes"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1.0/me/messages/m-1/attachments/att-9"
        return httpx.Response(
            200,
            json={"contentBytes": base64.b64encode(expected).decode()},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        data = await outlook.attachment(http, "tok", "m-1", "att-9")

    assert data == expected


async def test_microsoft_connection_exposes_bulk_modify_and_export_eml() -> None:
    raw = b"Subject: Exported\r\n\r\nBody"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1.0/$batch":
            reqs: list[Json] = json.loads(request.content)["requests"]
            return httpx.Response(
                200, json={"responses": [{"id": r["id"], "status": 200} for r in reqs]}
            )
        if request.url.path == "/v1.0/me/messages/m-7/$value":
            return httpx.Response(200, content=raw)
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        line = _FakeLine(http)
        bulk_result = await microsoft.bulk_modify_messages(line, ["m-7", "m-8"], "mark_read")
        eml = await microsoft.export_eml(line, "m-7")

    assert bulk_result == outlook.BulkMailResult(succeeded=("m-7", "m-8"), failed=())
    assert eml == raw
    assert line.calls == 2


async def test_outlook_search_falls_back_to_odata_filter_with_escaped_quotes() -> None:
    requests: list[httpx.Request] = []
    historic_message = {
        "id": "m-old",
        "conversationId": "conv-old",
        "subject": "O'Brien's 2021 Tax Receipt",
        "from": {"emailAddress": {"name": "Pat O'Brien", "address": "pat@obrien.example"}},
        "receivedDateTime": "2021-04-12T10:00:00Z",
        "isRead": True,
        "bodyPreview": "Attached is O'Brien's receipt.",
        "isDraft": False,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if "$search" in request.url.params:
            return httpx.Response(200, json={"value": []})
        return httpx.Response(200, json={"value": [historic_message]})

    fields = SearchFields(
        sender="pat@obrien.example",
        words="O'Brien's receipt",
        after=date(2021, 1, 1),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        found = await outlook.search(http, "tok", fields, zone=UTC, limit=10)

    assert len(requests) == 2
    assert "$search" in requests[0].url.params
    assert "$search" not in requests[1].url.params
    assert "consistencylevel" not in requests[1].headers
    odata_filter = requests[1].url.params["$filter"]
    assert "contains(subject, 'O''Brien''s receipt')" in odata_filter
    assert "contains(bodyPreview, 'O''Brien''s receipt')" in odata_filter
    assert "contains(from/emailAddress/address, 'pat@obrien.example')" in odata_filter
    assert "receivedDateTime ge 2021-01-01T00:00:00Z" in odata_filter
    assert len(found) == 1
    assert found[0].thread_id == "conv-old"
    assert found[0].subject == "O'Brien's 2021 Tax Receipt"


async def test_outlook_search_skips_fallback_when_search_hits_or_no_text_query() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if "$search" in request.url.params:
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "id": "m-1",
                            "conversationId": "c-1",
                            "subject": "Quarterly review",
                            "from": {"emailAddress": {"address": "a@example.com"}},
                            "receivedDateTime": datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
                            "isRead": False,
                            "bodyPreview": "Hello",
                            "isDraft": False,
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"value": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        hit = await outlook.search(http, "tok", SearchFields(words="Quarterly"), zone=UTC, limit=5)
        empty = await outlook.search(http, "tok", SearchFields(unread=True), zone=UTC, limit=5)

    assert len(hit) == 1
    assert empty == []
    assert len(requests) == 2
