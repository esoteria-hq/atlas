"""Atlas keeps within Gmail's per-user quota (250 units a second, a thread read costing 10)."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from atlas.connections import mail
from atlas.connections.reach import Using, reachable
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.mail_types import SearchFields
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes import google_drafts
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.gmail_quota import GmailQuota
from tests.fakes.google_data import Mail

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 3, 14, 0, tzinfo=UTC)
REP = "rep@gmail.com"


async def test_searches_that_fan_out_to_many_thread_reads_stay_within_gmails_quota() -> None:
    clock = MovableClock(NOW)
    fake = FakeGoogle(clock)
    fake.gmail_quota = GmailQuota()
    for n in range(40):
        fake.mailbox(REP).add(Mail(f"t{n}", sender="Kush <kush@brace.so>", subject=f"Note {n}"))
    database = connect()
    connection = save_connection(
        database, provider="google", address=REP, name="Rep", scopes=GOOGLE_SCOPES, now=0.0
    )
    save_tokens(connection.id, fake.signed_in(REP))

    async def wait(seconds: float) -> None:
        clock.now += timedelta(seconds=seconds)

    providers = Providers(fake.provider(), wait=wait)
    [reach] = reachable(Using(database, providers, lambda: clock.now), "mail")

    found = await asyncio.gather(
        mail.search(reach, SearchFields(), limit=25),
        mail.search(reach, SearchFields(words="note"), limit=25),
    )
    await providers.aclose()

    assert [len(threads) for threads in found] == [25, 25]
    assert fake.gmail_quota.refused == 0


async def test_saving_and_updating_a_gmail_draft_labels_it_atlas_within_quota() -> None:
    from atlas.integrations.mail_types import Outgoing

    account = "user@gmail.com"
    clock = MovableClock(NOW)
    fake = FakeGoogle(clock)
    fake.gmail_quota = GmailQuota()
    database = connect()
    connection = save_connection(
        database, provider="google", address=account, name="User", scopes=GOOGLE_SCOPES, now=0.0
    )
    save_tokens(connection.id, fake.signed_in(account))

    async def wait(seconds: float) -> None:
        clock.now += timedelta(seconds=seconds)

    providers = Providers(fake.provider(), wait=wait)
    [reach] = reachable(Using(database, providers, lambda: clock.now), "mail")
    first = await mail.save_draft(
        reach,
        Outgoing(
            sender_name="User",
            sender=account,
            to=["buyer@acme.com"],
            cc=[],
            bcc=[],
            subject="Pricing",
            body="First version",
        ),
    )
    assert google_drafts.label_names(fake.mailbox(account)) == [{"DRAFT", "Atlas"}]
    await mail.save_draft(
        reach,
        Outgoing(
            sender_name="User",
            sender=account,
            to=["buyer@acme.com"],
            cc=[],
            bcc=[],
            subject="Pricing",
            body="Second version",
        ),
        replacing=first,
    )
    await providers.aclose()

    assert google_drafts.label_names(fake.mailbox(account)) == [{"DRAFT", "Atlas"}]
    assert fake.gmail_quota.refused == 0


async def test_label_creation_conflict_relists_and_applies_atlas_label() -> None:
    from atlas.integrations import gmail

    account = "user@gmail.com"
    fake = FakeGoogle(MovableClock(NOW))
    mailbox = fake.mailbox(account)
    token = fake.signed_in(account).access_token
    calls = 0

    class RacingConflict(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            nonlocal calls
            if request.url.path.endswith("/labels") and request.method == "POST":
                calls += 1
                mailbox.label_names_by_id["Label_race"] = "Atlas"
                return httpx.Response(
                    409,
                    json={
                        "error": {
                            "code": 409,
                            "message": "Label name exists or conflicts.",
                            "errors": [{"reason": "conflict"}],
                        }
                    },
                )
            return await fake.handle_async_request(request)

    async with httpx.AsyncClient(transport=RacingConflict()) as http:
        label_id = await gmail.ensure_label(http, token)

    assert calls == 1
    assert label_id == "Label_race"
