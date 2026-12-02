"""An Instantly connection keeps working, and says when it stops: a call carries the rep's key, a
busy Instantly is waited on for as long as it asks, a key Instantly refuses later (401, or 403 when
the plan or scopes changed) turns the connection to Reconnect with words naming the workspace,
and connecting the same workspace again with a new key mends it. A call here is what the
Instantly tools make: one request through the connection's `request`."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.connections.reach import Reach, Using, reach_by_id, reach_for
from atlas.integrations.errors import ProviderError
from atlas.integrations.instantly import LIMITS, OWN_LIMITS, Pace
from atlas.integrations.providers import Providers, check_key
from atlas.integrations.tokens import save_key
from atlas.store.connections import list_connections, save_connection
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_instantly import FakeInstantly

pytestmark = pytest.mark.anyio

KEY = "inst-key-acme"


@pytest.fixture
def fake_instantly() -> FakeInstantly:
    fake = FakeInstantly()
    fake.add_workspace("ws-acme", "Acme Outbound", key=KEY)
    fake.add_campaign("ws-acme", "Atlas: sustainability leads")
    return fake


@pytest.fixture
def waits() -> list[float]:
    return []


@pytest.fixture
async def using(fake_instantly: FakeInstantly, waits: list[float]) -> AsyncIterator[Using]:
    async def wait(seconds: float) -> None:
        waits.append(seconds)

    providers = Providers(fake_instantly.provider(), wait=wait)
    clock = MovableClock(datetime(2026, 10, 10, 9, 0, tzinfo=UTC))
    yield Using(connect(), providers, clock)
    await providers.aclose()


async def connected(using: Using, key: str = KEY) -> Reach:
    """Acme's Instantly, connected as the key drawer connects it: the key tested, then the
    connection and its key stored."""
    provider = using.providers.get("instantly")
    assert provider is not None
    account = await check_key(provider, key)
    connection = save_connection(
        using.database,
        provider="instantly",
        address=account.address,
        name=account.name,
        scopes=(),
        now=using.clock().timestamp(),
        key=account.key,
    )
    save_key(connection.id, key)
    reach = reach_by_id(using, connection.id)
    assert reach is not None
    return reach


async def campaigns(reach: Reach) -> dict[str, Any]:
    return await reach.instantly().request(reach, "GET", "/campaigns", params={"limit": 10})


async def test_a_call_reaches_instantly_with_the_reps_key(
    using: Using, fake_instantly: FakeInstantly
) -> None:
    reach = await connected(using)
    fake_instantly.requests.clear()

    answered = await campaigns(reach)

    assert [c["name"] for c in answered["items"]] == ["Atlas: sustainability leads"]
    (request,) = fake_instantly.requests
    assert (request.method, request.path, request.key) == ("GET", "/api/v2/campaigns", KEY)


async def test_the_connection_is_reached_for_instantlys_work_alone(using: Using) -> None:
    reach = await connected(using)

    assert reach_for(using, None, "instantly").connection.id == reach.connection.id
    assert not reach.does("mail")


async def test_a_busy_instantly_is_waited_on_as_long_as_it_asks(
    using: Using, fake_instantly: FakeInstantly, waits: list[float]
) -> None:
    reach = await connected(using)
    fake_instantly.busy(1, retry_after=3)

    await campaigns(reach)

    assert waits == [3.0]


@pytest.mark.parametrize("refusal", ["revoked", "out_of_scope"])
async def test_a_key_refused_later_turns_the_connection_to_reconnect(
    using: Using, fake_instantly: FakeInstantly, refusal: str
) -> None:
    reach = await connected(using)
    if refusal == "revoked":
        fake_instantly.revoke(KEY)
    else:
        fake_instantly.scoped(KEY, "/api/v2/campaigns")
    fake_instantly.requests.clear()

    with pytest.raises(ProviderError) as refused:
        await campaigns(reach)

    assert refused.value.kind == "needs_reconnect"
    assert str(refused.value).startswith("Acme Outbound in Instantly needs reconnecting:")
    (lost,) = list_connections(using.database)
    assert lost.state == "needs_reconnect"
    assert lost.problem is not None and lost.problem.startswith(
        "Instantly no longer accepts Atlas's key"
    )
    assert lost.problem.endswith("Press Reconnect.")
    # One request: a key is never refreshed, so it isn't tried again.
    assert len(fake_instantly.requests) == 1


async def test_a_connection_needing_reconnecting_asks_instantly_nothing_until_mended(
    using: Using, fake_instantly: FakeInstantly
) -> None:
    reach = await connected(using)
    fake_instantly.revoke(KEY)
    with pytest.raises(ProviderError):
        await campaigns(reach)
    fake_instantly.requests.clear()

    with pytest.raises(ProviderError):
        await campaigns(reach_by_id(using, reach.connection.id) or reach)
    assert fake_instantly.requests == []

    fake_instantly.add_key("ws-acme", "inst-key-new")
    mended = await connected(using, "inst-key-new")

    assert mended.connection.id == reach.connection.id
    assert mended.connection.state == "connected"
    assert "items" in await campaigns(mended)


async def test_a_plan_without_what_was_asked_is_refused_in_instantlys_words(
    using: Using, fake_instantly: FakeInstantly
) -> None:
    reach = await connected(using)
    fake_instantly.without_api("ws-acme")

    with pytest.raises(ProviderError) as refused:
        await campaigns(reach)

    assert refused.value.kind == "not_allowed"
    assert str(refused.value) == (
        "Instantly says your plan doesn't include this: Your current plan does not include API"
        " access."
    )


async def test_a_pace_keeps_instantlys_limits_per_second_and_per_minute() -> None:
    now = [0.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    pace = Pace(now=lambda: now[0], sleep=sleep)
    (per_second, second), (per_minute, minute) = LIMITS

    for _ in range(per_second):
        await pace.turn()
    assert slept == []
    await pace.turn()
    assert slept == [second]

    while len(slept) < per_minute // per_second:
        await pace.turn()
    assert now[0] == minute


async def test_listing_emails_keeps_its_own_lower_limit_and_other_requests_go_on() -> None:
    now = [0.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    pace = Pace(now=lambda: now[0], sleep=sleep)
    [(per_minute, minute)] = OWN_LIMITS[("GET", "/emails")]

    for _ in range(per_minute):
        await pace.turn("GET", "/emails")
    await pace.turn("GET", "/campaigns")
    assert (per_minute, slept) == (20, [])
    await pace.turn("GET", "/emails")
    assert slept == [minute]
