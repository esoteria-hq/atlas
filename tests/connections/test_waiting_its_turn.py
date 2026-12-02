"""A request that waits its turn in a provider's pace is checked again when its turn comes: what
the user took back meanwhile (a campaign paused or stopped, the work stopped) never goes, though
it was allowed when it began to wait (formal/campaigns, NothingLeavesAfterPause)."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest

from atlas.authority import AuthorityChanged
from atlas.connections import mail
from atlas.connections.reach import Using, reach_by_id, reachable
from atlas.integrations import instantly
from atlas.integrations.errors import ProviderError
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.mail_types import Outgoing
from atlas.integrations.providers import Providers, check_key
from atlas.integrations.tokens import save_key, save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_instantly import FakeInstantly

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 3, 14, 0, tzinfo=UTC)
USER = "user@gmail.com"
KEY = "inst-key-acme"


def campaign_check(campaign: dict[str, str]) -> Callable[[], None]:
    """What `campaign_cards.check` asks of each request: the campaign is still running."""

    def check() -> None:
        if campaign["status"] != "running":
            raise AuthorityChanged("This campaign changed or paused/stopped; prepare current work.")

    return check


async def test_an_email_waiting_its_turn_in_gmails_quota_doesnt_go_once_the_campaign_pauses() -> (
    None
):
    clock = MovableClock(NOW)
    fake = FakeGoogle(clock)
    database = connect()
    connection = save_connection(
        database, provider="google", address=USER, name="User", scopes=GOOGLE_SCOPES, now=0.0
    )
    save_tokens(connection.id, fake.signed_in(USER))
    campaign = {"status": "running"}

    async def wait(seconds: float) -> None:
        # The user pauses the campaign while an email waits its turn.
        campaign["status"] = "paused"
        clock.now += timedelta(seconds=seconds)

    providers = Providers(fake.provider(), wait=wait)
    [reach] = reachable(
        Using(database, providers, lambda: clock.now, before_request=campaign_check(campaign)),
        "mail",
    )
    emails = [
        Outgoing("User", USER, [f"person{n}@example.com"], [], [], f"Hello {n}", "Hi")
        for n in range(3)
    ]

    # Gmail takes 200 units a second and a send costs 100: the third waits its turn.
    sent = await asyncio.gather(
        *(mail.send(reach, email) for email in emails), return_exceptions=True
    )
    await providers.aclose()

    assert len(fake.sent(USER)) == 2
    refused = sent[2]
    assert isinstance(refused, ProviderError)
    assert refused.kind == "not_allowed"


async def test_a_launch_waiting_its_turn_in_instantlys_pace_doesnt_go_once_the_campaign_pauses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeInstantly()
    fake.add_workspace("ws-acme", "Acme Outbound", key=KEY)
    made = fake.add_campaign("ws-acme", "Atlas: sustainability leads")
    campaign = {"status": "running"}
    now = [0.0]

    launching = [False]

    async def sleep(seconds: float) -> None:
        if launching[0]:
            # The user pauses the campaign while its launch waits its turn.
            campaign["status"] = "paused"
        now[0] += seconds

    pace = instantly.Pace(now=lambda: now[0], sleep=sleep)

    def workspace_pace(_key: str) -> instantly.Pace:
        return pace

    monkeypatch.setattr(instantly, "_pace", workspace_pace)
    providers = Providers(fake.provider())
    database = connect()
    clock = MovableClock(NOW)
    using = Using(database, providers, clock, before_request=campaign_check(campaign))
    provider = providers.get("instantly")
    assert provider is not None
    account = await check_key(provider, KEY)
    connection = save_connection(
        database,
        provider="instantly",
        address=account.address,
        name=account.name,
        scopes=(),
        now=0.0,
        key=account.key,
    )
    save_key(connection.id, KEY)
    reach = reach_by_id(using, connection.id)
    assert reach is not None
    # A minute on, the key's check has left the pace; then a second's worth of requests fills it.
    now[0] += 60
    for _ in range(instantly.LIMITS[0][0]):
        await pace.turn()
    launching[0] = True

    with pytest.raises(ProviderError) as refused:
        await reach.instantly().request(reach, "POST", f"/campaigns/{made}/activate")
    await providers.aclose()

    assert refused.value.kind == "not_allowed"
    assert [r.path for r in fake.requests if r.path.endswith("/activate")] == []
