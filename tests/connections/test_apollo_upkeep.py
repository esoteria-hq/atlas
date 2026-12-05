"""An Apollo connection keeps working: a call reaches Apollo's MCP server only for a tool on
Atlas's allow-list, its token is refreshed once it runs out, a token Apollo refuses (401) is
refreshed once, and a sign-in Apollo has ended turns into Reconnect. A call here is what the
Apollo tools make: one allowed tool through the connection's `call`."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations.errors import ProviderError
from atlas.integrations.oauth import pkce
from atlas.integrations.providers import Providers, account, consent_url, exchange_code
from atlas.integrations.tokens import load_tokens, read_private, save_tokens
from atlas.store.connections import list_connections, save_connection
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_apollo import NEVER_CALLED, TOKEN_LIFE, ApolloUser, FakeApollo

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]

PRIYA = ApolloUser("u-priya", "priya@acme.com", name="Priya Rao", team_id="t-acme")
RETURN = "https://atlas.esoteria.ai/oauth/callback"
FOUND = {"people": [{"id": "p1", "name": "Lena Vogel", "title": "Head of Sustainability"}]}


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))


@pytest.fixture
def fake_apollo(clock: MovableClock) -> FakeApollo:
    return FakeApollo(clock)


@pytest.fixture
async def using(fake_apollo: FakeApollo, clock: MovableClock) -> AsyncIterator[Using]:
    providers = Providers(fake_apollo.provider())
    yield Using(connect(), providers, clock)
    await providers.aclose()


async def connected(using: Using, fake_apollo: FakeApollo) -> Reach:
    """Priya's Apollo, connected as the Connectors page connects it: Apollo's page, its code
    exchanged, who signed in read, then the connection and its tokens stored."""
    provider = using.providers.get("apollo")
    assert provider is not None
    challenge = pkce()
    url = await consent_url(
        provider, redirect_uri=RETURN, state="v1.rep.x", challenge=challenge.challenge
    )
    now = using.clock().timestamp()
    tokens = await exchange_code(
        provider,
        code=fake_apollo.sign_in(url, PRIYA),
        verifier=challenge.verifier,
        redirect_uri=RETURN,
        now=now,
    )
    signed_in = await account(provider, tokens)
    connection = save_connection(
        using.database,
        provider="apollo",
        address=signed_in.address,
        name=signed_in.name,
        scopes=tokens.scopes,
        now=now,
        key=signed_in.key,
    )
    save_tokens(connection.id, tokens)
    reach = reach_by_id(using, connection.id)
    assert reach is not None
    fake_apollo.requests.clear()
    return reach


async def find_people(reach: Reach) -> Json:
    """One Apollo call through the connection, as the Apollo tools make them: people search."""
    return await reach.apollo().call(reach, "people_search", {"person_titles": ["sustainability"]})


async def test_an_allowed_tool_reaches_apollos_mcp_server_with_the_reps_token(
    using: Using, fake_apollo: FakeApollo
) -> None:
    reach = await connected(using, fake_apollo)
    fake_apollo.answer("apollo_mixed_people_api_search", FOUND)

    found = await find_people(reach)

    assert found == FOUND
    assert fake_apollo.tool_calls == [
        ("apollo_mixed_people_api_search", {"person_titles": ["sustainability"]})
    ]
    assert {r.headers["authorization"] for r in fake_apollo.mcp_requests} == {
        "Bearer apollo-access-1"
    }


async def test_an_answer_apollo_streams_is_read_the_same(
    using: Using, fake_apollo: FakeApollo
) -> None:
    reach = await connected(using, fake_apollo)
    fake_apollo.answer("apollo_mixed_people_api_search", FOUND)
    fake_apollo.streams = True

    assert await find_people(reach) == FOUND


async def test_reconnect_scope_upgrade_preserves_refresh_for_the_existing_connection(
    using: Using,
    fake_apollo: FakeApollo,
    isolated_home: Path,
) -> None:
    reach = await connected(using, fake_apollo)
    kept = isolated_home / "credentials" / "apollo-registration.json"
    registration = read_private(kept)
    registration.pop("scopes")
    kept.write_text(json.dumps(registration))
    provider = using.providers.get("apollo")
    assert provider is not None
    await consent_url(
        provider, redirect_uri=RETURN, state="v1.rep.upgrade", challenge=pkce().challenge
    )
    fake_apollo.answer("apollo_mixed_people_api_search", FOUND)
    fake_apollo.expire_access(PRIYA.email)

    assert await find_people(reach) == FOUND
    assert len(fake_apollo.registrations) == 1
    assert fake_apollo.refreshes[-1].form["client_id"] == "apollo-client-1"


async def test_a_tool_apollo_says_failed_is_a_failure_in_apollos_words(
    using: Using, fake_apollo: FakeApollo
) -> None:
    reach = await connected(using, fake_apollo)
    fake_apollo.fail("apollo_mixed_people_api_search", "Invalid person_titles.")

    with pytest.raises(ProviderError) as failed:
        await find_people(reach)

    assert (failed.value.kind, str(failed.value)) == (
        "failed",
        "Apollo said: Invalid person_titles.",
    )


@pytest.mark.parametrize("tool", [*NEVER_CALLED, "apollo_mixed_people_api_search", "send"])
async def test_a_tool_off_atlass_allow_list_is_refused_before_any_request(
    using: Using, fake_apollo: FakeApollo, tool: str
) -> None:
    reach = await connected(using, fake_apollo)

    with pytest.raises(ProviderError) as refused:
        await reach.apollo().call(reach, tool, {})  # pyright: ignore[reportArgumentType] - names off the allow list, on purpose

    assert (refused.value.kind, str(refused.value)) == (
        "not_allowed",
        f"Atlas never calls Apollo's {tool}.",
    )
    assert fake_apollo.requests == []


async def test_a_token_that_ran_out_is_refreshed_from_the_profiles_own_client_first(
    using: Using, fake_apollo: FakeApollo, clock: MovableClock
) -> None:
    reach = await connected(using, fake_apollo)
    clock.now += TOKEN_LIFE

    await find_people(reach)

    [refresh] = fake_apollo.refreshes
    assert refresh.form == {
        "grant_type": "refresh_token",
        "refresh_token": "apollo-refresh-1",
        "client_id": "apollo-client-1",
        "resource": "https://mcp.apollo.io/mcp",
    }
    assert {r.headers["authorization"] for r in fake_apollo.mcp_requests} == {
        "Bearer apollo-access-2"
    }
    stored = load_tokens(reach.connection.id)
    assert stored is not None
    assert (stored.refresh_token, stored.client_id) == ("apollo-refresh-2", "apollo-client-1")


async def test_a_token_apollo_refuses_is_refreshed_once_and_the_call_goes_through(
    using: Using, fake_apollo: FakeApollo
) -> None:
    reach = await connected(using, fake_apollo)
    fake_apollo.expire_access("priya@acme.com")
    fake_apollo.answer("apollo_mixed_people_api_search", FOUND)

    assert await find_people(reach) == FOUND
    assert len(fake_apollo.refreshes) == 1
    [(connection_state)] = [c.state for c in list_connections(using.database)]
    assert connection_state == "connected"


async def test_a_refresh_apollo_refuses_marks_the_connection_for_reconnecting(
    using: Using, fake_apollo: FakeApollo, clock: MovableClock
) -> None:
    reach = await connected(using, fake_apollo)
    fake_apollo.refuse_refreshes("priya@acme.com")
    clock.now += TOKEN_LIFE

    with pytest.raises(ProviderError) as refused:
        await find_people(reach)

    assert refused.value.kind == "needs_reconnect"
    assert str(refused.value) == (
        "priya@acme.com needs reconnecting: Apollo no longer accepts Atlas's sign-in. Ask the user"
        " to press Reconnect on the Connectors page."
    )
    [connection] = list_connections(using.database)
    assert (connection.state, connection.problem) == (
        "needs_reconnect",
        "Apollo no longer accepts Atlas's sign-in. Press Reconnect.",
    )
    assert fake_apollo.tool_calls == []


async def test_a_token_still_refused_after_a_refresh_marks_the_connection_for_reconnecting(
    using: Using, fake_apollo: FakeApollo
) -> None:
    reach = await connected(using, fake_apollo)
    fake_apollo.expire_access("priya@acme.com")
    fake_apollo.refuse_refreshes("priya@acme.com")

    with pytest.raises(ProviderError) as refused:
        await find_people(reach)

    assert refused.value.kind == "needs_reconnect"
    [connection] = list_connections(using.database)
    assert connection.state == "needs_reconnect"
