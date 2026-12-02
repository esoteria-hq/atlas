"""A Clay connection keeps working, and says when it stops: a call carries the rep's key, a busy
Clay is waited on for as long as it asks, a key Clay refuses later (401, or 403 on who it is)
turns the connection to Reconnect with words naming the workspace, a 403 on anything else (the
balance, for a member without billing access) is Clay's refusal of that alone and leaves it
connected, and connecting the same workspace again with a new key mends it. A call here is what
Clay's tools make: one request through the connection's `request`."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.connections.reach import Reach, Using, nothing_does, reach_by_id, reach_for
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers, check_key
from atlas.integrations.tokens import save_key
from atlas.store.connections import list_connections, save_connection
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_clay import FakeClay

pytestmark = pytest.mark.anyio

KEY = "clay-key-acme"


@pytest.fixture
def fake_clay() -> FakeClay:
    fake = FakeClay()
    fake.add_workspace("ws-acme", "Acme Research", key=KEY, user="u-priya")
    fake.add_function("ws-acme", "t_research")
    fake.set_balance("ws-acme", 2_500, actions=10_000)
    return fake


@pytest.fixture
def waits() -> list[float]:
    return []


@pytest.fixture
async def using(fake_clay: FakeClay, waits: list[float]) -> AsyncIterator[Using]:
    async def wait(seconds: float) -> None:
        waits.append(seconds)

    providers = Providers(fake_clay.provider(), wait=wait)
    clock = MovableClock(datetime(2026, 10, 10, 9, 0, tzinfo=UTC))
    yield Using(connect(), providers, clock)
    await providers.aclose()


async def connected(using: Using, key: str = KEY) -> Reach:
    """Acme's Clay, connected as the key drawer connects it: the key tested, then the connection
    and its key stored."""
    provider = using.providers.get("clay")
    assert provider is not None
    account = await check_key(provider, key, {"function_id": "t_research"})
    connection = save_connection(
        using.database,
        provider="clay",
        address=account.address,
        name=account.name,
        scopes=(),
        now=using.clock().timestamp(),
        key=account.key,
        notice=account.notice,
    )
    save_key(connection.id, key)
    reach = reach_by_id(using, connection.id)
    assert reach is not None
    return reach


async def balance(reach: Reach) -> dict[str, Any]:
    return await reach.clay().request(reach, "GET", "/credits/balance")


async def test_a_call_reaches_clay_with_the_reps_key(using: Using, fake_clay: FakeClay) -> None:
    reach = await connected(using)
    fake_clay.requests.clear()

    answered = await balance(reach)

    assert answered == {"balance": 2_500, "action_execution_balance": 10_000}
    (request,) = fake_clay.requests
    assert (request.method, request.path, request.key) == ("GET", "/credits/balance", KEY)


async def test_the_connection_is_reached_for_clays_work_alone(using: Using) -> None:
    assert "connect Clay on the Connectors page" in nothing_does("clay")

    reach = await connected(using)

    assert reach_for(using, None, "clay").connection.id == reach.connection.id
    assert not reach.does("mail")
    assert not reach.does("instantly")


async def test_a_busy_clay_is_waited_on_as_long_as_it_asks(
    using: Using, fake_clay: FakeClay, waits: list[float]
) -> None:
    reach = await connected(using)
    fake_clay.busy(1, retry_after=4)

    await balance(reach)

    assert waits == [4.0]


@pytest.mark.parametrize("refusal", ["revoked", "shut_out"])
async def test_a_key_refused_later_turns_the_connection_to_reconnect(
    using: Using, fake_clay: FakeClay, refusal: str
) -> None:
    reach = await connected(using)
    if refusal == "revoked":
        fake_clay.revoke(KEY)
        read = balance
    else:
        fake_clay.shut_out(KEY)

        async def read(reach: Reach) -> dict[str, Any]:
            return await reach.clay().request(reach, "GET", "/me")

    fake_clay.requests.clear()

    with pytest.raises(ProviderError) as refused:
        await read(reach)

    assert refused.value.kind == "needs_reconnect"
    assert str(refused.value).startswith("Acme Research in Clay needs reconnecting:")
    (lost,) = list_connections(using.database)
    assert lost.state == "needs_reconnect"
    assert lost.problem is not None and lost.problem.startswith(
        "Clay no longer accepts Atlas's key"
    )
    # One request: a key is never refreshed, so it isn't tried again.
    assert len(fake_clay.requests) == 1


async def test_a_balance_clay_wont_show_this_member_leaves_the_connection_connected(
    using: Using, fake_clay: FakeClay
) -> None:
    reach = await connected(using)
    fake_clay.no_billing_access(KEY)

    with pytest.raises(ProviderError) as refused:
        await balance(reach)

    assert refused.value.kind == "not_allowed"
    assert str(refused.value) == "Clay didn't allow this: Billing-management access required."
    (still,) = list_connections(using.database)
    assert (still.state, still.problem) == ("connected", None)


async def test_a_connection_needing_reconnecting_is_mended_by_a_new_key(
    using: Using, fake_clay: FakeClay
) -> None:
    reach = await connected(using)
    fake_clay.revoke(KEY)
    with pytest.raises(ProviderError):
        await balance(reach)
    fake_clay.requests.clear()

    with pytest.raises(ProviderError):
        await balance(reach_by_id(using, reach.connection.id) or reach)
    assert fake_clay.requests == []

    fake_clay.add_key("ws-acme", "clay-key-new", user="u-priya")
    mended = await connected(using, "clay-key-new")

    assert mended.connection.id == reach.connection.id
    assert mended.connection.state == "connected"
    assert (await balance(mended))["balance"] == 2_500
