"""Gmail spam search/unspam, explicit GmailQuotaExceeded classification, and relaxed historical
search fallback."""

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from atlas.connections import google
from atlas.connections.reach import Using, reachable
from atlas.crm_account import CrmAccount
from atlas.integrations import gmail
from atlas.integrations.errors import ProviderError
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.limits import Limit
from atlas.integrations.mail_types import SearchFields
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]


class _FakeLine:
    def __init__(self, http: httpx.AsyncClient, token: str = "tok-gmail") -> None:
        self.http = http
        self.account = "alex@gmail.com"
        self.crm: CrmAccount | None = None
        self.settings: Mapping[str, str] = {}
        self.scopes: tuple[str, ...] = ()
        self._token = token
        self.calls = 0
        self.units: list[int] = []

    def now(self) -> float:
        return 0.0

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T:
        self.calls += 1
        return await request(self._token)

    def presents(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    async def keep_within(self, limits: tuple[Limit, ...], kind: str, *, units: int = 1) -> None:
        self.units.append(units)

    def at_once(self, most: int) -> asyncio.Semaphore:
        return asyncio.Semaphore(most)


def _thread_payload(thread_id: str, subject: str, sender: str, *, spam: bool = False) -> Json:
    labels = ["SPAM", "UNREAD"] if spam else ["INBOX"]
    return {
        "id": thread_id,
        "messages": [
            {
                "id": f"{thread_id}-m1",
                "labelIds": labels,
                "snippet": f"Snippet for {subject}",
                "internalDate": "1700000000000",
                "payload": {
                    "headers": [
                        {"name": "From", "value": sender},
                        {"name": "Subject", "value": subject},
                        {"name": "Date", "value": "Tue, 14 Nov 2023 22:13:20 +0000"},
                    ]
                },
            }
        ],
    }


async def test_search_spam_scopes_query_and_sets_include_spam_trash() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"threads": [{"id": "sp-1"}, {"id": "sp-2"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        bare = await gmail.search_spam(http, "tok")
        filtered = await gmail.search_spam(http, "tok", "from:promo@shop.test", limit=5)
        already = await gmail.search_spam(http, "tok", "in:spam receipt", limit=10)

    assert bare == ["sp-1", "sp-2"]
    assert filtered == ["sp-1", "sp-2"]
    assert already == ["sp-1", "sp-2"]
    assert seen[0].url.params["q"] == "in:spam"
    assert seen[0].url.params["includeSpamTrash"] == "true"
    assert seen[0].url.params["maxResults"] == "20"
    assert seen[1].url.params["q"] == "in:spam from:promo@shop.test"
    assert seen[1].url.params["maxResults"] == "5"
    assert seen[2].url.params["q"] == "in:spam receipt"


async def test_unspam_message_removes_spam_and_adds_inbox() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "msg-spam-9"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await gmail.unspam_message(http, "tok", "msg-spam-9")

    assert len(seen) == 1
    assert seen[0].method == "POST"
    assert seen[0].url.path == "/gmail/v1/users/me/messages/msg-spam-9/modify"
    assert json.loads(seen[0].content) == {
        "removeLabelIds": ["SPAM"],
        "addLabelIds": ["INBOX"],
    }


@pytest.mark.parametrize(
    ("status", "reason", "hard_limit"),
    [
        (429, "userRateLimitExceeded", False),
        (403, "userRateLimitExceeded", False),
        (403, "quotaExceeded", True),
        (403, "dailyLimitExceeded", True),
    ],
)
async def test_gmail_quota_exceeded_classifies_quota_and_rate_limit_responses(
    status: int, reason: str, hard_limit: bool
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status,
            headers={"Retry-After": "12"},
            json={
                "error": {
                    "code": status,
                    "message": "Quota limit hit.",
                    "errors": [{"reason": reason}],
                }
            },
        )

    assert issubclass(gmail.GmailQuotaExceeded, RuntimeError)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(gmail.GmailQuotaExceeded) as exc:
            await gmail.thread_ids(http, "tok", "invoice", limit=5)

    assert exc.value.status == status
    assert exc.value.reason == reason
    assert exc.value.retry_after == 12.0
    assert exc.value.hard_limit is hard_limit


@pytest.mark.parametrize("status", [500, 502, 503])
async def test_transient_5xx_is_not_classified_as_gmail_quota_exceeded(status: int) -> None:
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            status, json={"error": {"code": status, "message": "Backend Error"}}
        )
    )
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(ProviderError) as exc:
            await gmail.thread_ids(http, "tok", "invoice", limit=5)

    assert not isinstance(exc.value, gmail.GmailQuotaExceeded)
    assert exc.value.status == status


async def test_hard_quota_exhaustion_stops_retrying_through_reach() -> None:
    clock = MovableClock(datetime(2026, 12, 16, 12, 0, tzinfo=UTC))
    fake = FakeGoogle(clock)
    account = "alex@gmail.com"
    database = connect()
    connection = save_connection(
        database, provider="google", address=account, name="Alex", scopes=GOOGLE_SCOPES, now=0.0
    )
    save_tokens(connection.id, fake.signed_in(account))
    attempts = 0
    waits: list[float] = []

    class _QuotaExhaustedTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(
                403,
                json={
                    "error": {
                        "code": 403,
                        "message": "Daily Limit Exceeded",
                        "errors": [{"reason": "dailyLimitExceeded"}],
                    }
                },
            )

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    base_provider = fake.provider()
    exhausted_provider = base_provider.__class__(
        app=base_provider.app,
        http=httpx.AsyncClient(transport=_QuotaExhaustedTransport()),
    )
    providers = Providers(exhausted_provider, wait=wait)
    [reach] = reachable(Using(database, providers, lambda: clock.now), "mail")

    assert google.CLIENTS.mail is not None
    with pytest.raises(gmail.GmailQuotaExceeded) as exc:
        await google.CLIENTS.mail.search(reach, SearchFields(words="hello"), limit=5)
    await providers.aclose()
    await base_provider.http.aclose()

    assert attempts == 1
    assert waits == []
    assert exc.value.reason == "dailyLimitExceeded"
    assert "quota" in str(exc.value).lower()


async def test_gmail_search_falls_back_when_strict_query_returns_zero_threads() -> None:
    queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/threads"):
            query = request.url.params["q"]
            queries.append(query)
            if "in:anywhere" in query:
                return httpx.Response(200, json={"threads": [{"id": "t-historic"}]})
            return httpx.Response(200, json={})
        if request.url.path.endswith("/threads/t-historic"):
            return httpx.Response(
                200,
                json=_thread_payload("t-historic", "Q4 Budget Notes", "Alice <alice@acme.com>"),
            )
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    fields = SearchFields(
        sender="alice@acme.com",
        subject="Q4 Budget",
        after=date(2022, 1, 1),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        found = await gmail.search(http, "tok", fields, zone=UTC, limit=10)

    assert len(queries) == 2
    assert queries[0].startswith('from:alice@acme.com subject:"Q4 Budget"')
    assert "from:alice@acme.com" in queries[1]
    assert "Q4 Budget" in queries[1]
    assert "subject:" not in queries[1]
    assert "in:anywhere -in:trash -in:spam" in queries[1]
    assert len(found) == 1
    assert found[0].thread_id == "t-historic"


async def test_gmail_fallback_relaxes_quoted_phrase_and_preserves_native_from() -> None:
    queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/threads"):
            query = request.url.params["q"]
            queries.append(query)
            if "in:anywhere" in query:
                return httpx.Response(200, json={"threads": [{"id": "t-2"}]})
            return httpx.Response(200, json={})
        return httpx.Response(200, json=_thread_payload("t-2", "Wire info", "Bob <bob@co.com>"))

    fields = SearchFields(native='from:bob@co.com in:inbox "wire transfer"')
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        line = _FakeLine(http)
        assert google.CLIENTS.mail is not None
        found = await google.CLIENTS.mail.search(line, fields, limit=10)

    assert len(queries) == 2
    assert queries[1] == "from:bob@co.com wire transfer in:anywhere -in:trash -in:spam"
    assert [thread.thread_id for thread in found] == ["t-2"]


async def test_gmail_search_skips_fallback_for_simple_word_or_explicit_spam_queries() -> None:
    queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        queries.append(request.url.params["q"])
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        plain = await gmail.search(http, "tok", SearchFields(words="invoice"), zone=UTC, limit=5)
        empty = await gmail.search(http, "tok", SearchFields(), zone=UTC, limit=5)
        spam_fields = SearchFields(native="in:spam lottery")
        spam = await gmail.search(http, "tok", spam_fields, zone=UTC, limit=5)
        labeled = await gmail.search(
            http, "tok", SearchFields(words="contract", native="label:clients"), zone=UTC, limit=5
        )

    assert (plain, empty, spam, labeled) == ([], [], [], [])

    assert queries == ["invoice", "", "in:spam lottery", "contract label:clients"]


async def test_google_connection_exposes_search_spam_and_unspam_message() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/threads"):
            return httpx.Response(200, json={"threads": [{"id": "sp-7"}]})
        if request.url.path.endswith("/threads/sp-7"):
            return httpx.Response(
                200, json=_thread_payload("sp-7", "Receipt", "Billing <b@shop.test>", spam=True)
            )
        if request.url.path.endswith("/messages/sp-7-m1/modify"):
            return httpx.Response(200, json={"id": "sp-7-m1"})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        line = _FakeLine(http)
        spam_threads = await google.search_spam(line, "receipt", limit=10)
        await google.unspam_message(line, "sp-7-m1")

    assert len(spam_threads) == 1
    assert spam_threads[0].thread_id == "sp-7"
    assert spam_threads[0].subject == "Receipt"
    assert seen[0].url.params["q"] == "in:spam receipt"
    assert seen[0].url.params["includeSpamTrash"] == "true"
    assert seen[-1].method == "POST"
    assert json.loads(seen[-1].content) == {
        "removeLabelIds": ["SPAM"],
        "addLabelIds": ["INBOX"],
    }
    assert line.units == [gmail.THREAD_UNITS, gmail.THREAD_UNITS, gmail.MODIFY_UNITS]
