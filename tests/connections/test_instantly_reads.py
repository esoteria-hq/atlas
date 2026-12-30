"""Reading an Instantly campaign tolerates unexpected schedule day keys."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest

from atlas.connections import instantly_reads
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations.providers import Providers, check_key
from atlas.integrations.tokens import save_key
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_instantly import FakeInstantly

pytestmark = pytest.mark.anyio

KEY = "inst-key-reads"


@pytest.fixture
def fake_instantly() -> FakeInstantly:
    fake = FakeInstantly()
    fake.add_workspace("ws-acme", "Acme Outbound", key=KEY)
    return fake


@pytest.fixture
async def reach(fake_instantly: FakeInstantly) -> AsyncIterator[Reach]:
    providers = Providers(fake_instantly.provider())
    clock = MovableClock(datetime(2026, 10, 10, 9, 0, tzinfo=UTC))
    using = Using(connect(), providers, clock)
    provider = using.providers.get("instantly")
    assert provider is not None
    account = await check_key(provider, KEY)
    connection = save_connection(
        using.database,
        provider="instantly",
        address=account.address,
        name=account.name,
        scopes=(),
        now=using.clock().timestamp(),
        key=account.key,
    )
    save_key(connection.id, KEY)
    found = reach_by_id(using, connection.id)
    assert found is not None
    yield found
    await providers.aclose()


async def test_campaign_schedule_ignores_non_digit_superscript_and_out_of_range_day_keys(
    reach: Reach, fake_instantly: FakeInstantly
) -> None:
    campaign_id = "cmp-odd-days"
    fake_instantly.answer(
        "GET",
        f"/api/v2/campaigns/{campaign_id}",
        {
            "id": campaign_id,
            "name": "Q4 Outbound",
            "status": 1,
            "campaign_schedule": {
                "schedules": [
                    {
                        "days": {
                            "bad": False,
                            "mon": True,
                            "²": True,
                            "7": True,
                            "3": True,
                            "1": True,
                            "2": False,
                        },
                        "timing": {"from": "09:00", "to": "17:00"},
                        "timezone": "America/New_York",
                    }
                ]
            },
        },
    )

    found = await instantly_reads.campaign(reach, campaign_id)

    assert found.schedule == ("Mon,Wed 09:00-17:00 America/New_York",)
