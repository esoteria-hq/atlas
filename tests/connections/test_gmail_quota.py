"""Atlas keeps within Gmail's per-user quota (250 units a second, a thread read costing 10) at the
request, however many reads one search fans out to or however many runs search at once, so
Gmail never refuses it as asking too often."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from atlas.connections import mail
from atlas.connections.reach import Using, reachable
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.mail_types import SearchFields
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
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
