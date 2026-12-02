"""A Slack connection keeps working: its 12-hour token is refreshed before it runs out, two calls
never spend the same single-use refresh token, a token Slack refuses is refreshed once, and a
sign-in Slack has ended turns into Reconnect with the reason in plain words. A call here is what
the Slack tools make: a Web API method through the connection's `call`."""

import asyncio
import base64
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations import slack
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers, account, exchange_code
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import Workspace, list_connections, save_connection
from atlas.store.db import connect
from tests.fakes.clock import MovableClock
from tests.fakes.fake_slack import CLIENT_ID, CLIENT_SECRET, FakeSlack, SlackMember, SlackWorkspace

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]

ACME = SlackWorkspace("T0ACME", "Acme", "acme")
PRIYA = SlackMember("U0PRIYA", "priya@acme.com", display_name="Priya")


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))


@pytest.fixture
def fake_slack(clock: MovableClock) -> FakeSlack:
    return FakeSlack(clock)


@pytest.fixture
async def using(fake_slack: FakeSlack, clock: MovableClock) -> AsyncIterator[Using]:
    providers = Providers(fake_slack.provider())
    yield Using(connect(), providers, clock)
    await providers.aclose()


async def connected(using: Using, fake_slack: FakeSlack) -> Reach:
    """Priya's Acme workspace, connected as Settings connects it: Slack's code exchanged, who
    signed in read, then the connection and its tokens stored."""
    provider = using.providers.get("slack")
    assert provider is not None
    fake_slack.accept_code("code-1", ACME, PRIYA)
    now = using.clock().timestamp()
    tokens = await exchange_code(
        provider, code="code-1", verifier="", redirect_uri="https://atlas.test/back", now=now
    )
    signed_in = await account(provider, tokens)
    assert signed_in.workspace is not None
    where = signed_in.workspace
    connection = save_connection(
        using.database,
        provider="slack",
        address=signed_in.address,
        name=signed_in.name,
        scopes=tokens.scopes,
        now=now,
        key=signed_in.key,
        workspace=Workspace(where.id, where.name, where.address),
    )
    save_tokens(connection.id, tokens)
    reach = reach_by_id(using, connection.id)
    assert reach is not None
    return reach


async def who_am_i(reach: Reach) -> Json:
    """One Web API call through the connection, as the Slack tools make them: `auth.test`."""
    return await reach.call(lambda token: slack.call(reach.http, token, "auth.test"))


async def refused(reach: Reach) -> str:
    """What the connection's call is refused with, as the model is told."""
    with pytest.raises(ProviderError) as refusal:
        await who_am_i(reach)
    return str(refusal.value)


def state(using: Using) -> tuple[str, str | None]:
    """The connection's state and problem, as Settings lists them."""
    [connection] = list_connections(using.database)
    return connection.state, connection.problem


@pytest.mark.parametrize("nested", [False, True], ids=["flat", "under authed_user"])
async def test_a_token_with_under_a_minute_left_is_refreshed_and_its_refresh_token_replaced(
    using: Using, fake_slack: FakeSlack, clock: MovableClock, nested: bool
) -> None:
    fake_slack.refreshes_nested = nested
    reach = await connected(using, fake_slack)

    clock.now += timedelta(hours=11, minutes=59, seconds=30)
    await who_am_i(reach)
    clock.now += timedelta(hours=12)
    answer = await who_am_i(reach)

    assert answer["user_id"] == "U0PRIYA"
    first, second = fake_slack.refreshes
    basic = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    assert {first.headers["authorization"], second.headers["authorization"]} == {f"Basic {basic}"}
    assert (first.form, second.form) == (
        {"grant_type": "refresh_token", "refresh_token": "xoxe-1-refresh-1"},
        {"grant_type": "refresh_token", "refresh_token": "xoxe-1-refresh-2"},
    )
    _, *used = [call.headers["authorization"] for call in fake_slack.calls("auth.test")]
    assert used == ["Bearer xoxe.xoxp-1-2", "Bearer xoxe.xoxp-1-3"]


async def test_two_calls_needing_a_refresh_at_once_make_one_and_both_go_on_with_its_token(
    using: Using, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    reach = await connected(using, fake_slack)
    clock.now += timedelta(hours=13)

    first, second = await asyncio.gather(who_am_i(reach), who_am_i(reach))

    assert first["user_id"] == second["user_id"] == "U0PRIYA"
    assert len(fake_slack.refreshes) == 1
    _, *used = [call.headers["authorization"] for call in fake_slack.calls("auth.test")]
    assert used == ["Bearer xoxe.xoxp-1-2", "Bearer xoxe.xoxp-1-2"]


@pytest.mark.parametrize("error", ["invalid_refresh_token", "token_revoked", "account_inactive"])
async def test_a_refresh_slack_refuses_needs_reconnecting(
    using: Using, fake_slack: FakeSlack, clock: MovableClock, error: str
) -> None:
    reach = await connected(using, fake_slack)
    fake_slack.refuse_refreshes("U0PRIYA", error)
    clock.now += timedelta(hours=13)

    told = await refused(reach)

    assert told == (
        "priya@acme.com in Acme needs reconnecting: Slack no longer accepts Atlas's sign-in. Ask"
        " the user to press Reconnect on the Connectors page."
    )
    assert state(using) == (
        "needs_reconnect",
        "Slack no longer accepts Atlas's sign-in. Press Reconnect.",
    )


async def test_a_refresh_that_fails_for_another_reason_leaves_the_connection_connected(
    using: Using, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    reach = await connected(using, fake_slack)
    fake_slack.refuse_refreshes("U0PRIYA", "invalid_client_id")
    clock.now += timedelta(hours=13)

    told = await refused(reach)

    assert told == "Slack couldn't refresh Atlas's sign-in just now."
    assert state(using) == ("connected", None)


async def test_a_token_slack_stopped_accepting_is_refreshed_once_and_the_call_made_again(
    using: Using, fake_slack: FakeSlack
) -> None:
    reach = await connected(using, fake_slack)
    fake_slack.expire_access("U0PRIYA")

    answer = await who_am_i(reach)

    assert answer["user_id"] == "U0PRIYA"
    assert len(fake_slack.refreshes) == 1
    _, *used = [call.headers["authorization"] for call in fake_slack.calls("auth.test")]
    assert used == ["Bearer xoxe.xoxp-1-1", "Bearer xoxe.xoxp-1-2"]


async def test_a_token_still_refused_after_a_refresh_needs_reconnecting(
    using: Using, fake_slack: FakeSlack
) -> None:
    reach = await connected(using, fake_slack)
    fake_slack.refuse("U0PRIYA", "invalid_auth")

    told = await refused(reach)

    assert told == (
        "priya@acme.com in Acme needs reconnecting: Slack no longer accepts Atlas's sign-in. Ask"
        " the user to press Reconnect on the Connectors page."
    )
    assert len(fake_slack.refreshes) == 1
    assert state(using) == (
        "needs_reconnect",
        "Slack no longer accepts Atlas's sign-in. Press Reconnect.",
    )


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (
            "token_revoked",
            "You were signed out of this Slack workspace, or its admin removed Atlas.",
        ),
        ("account_inactive", "Your account in this Slack workspace was deactivated."),
        (
            "team_access_not_granted",
            "This Slack workspace's admin hasn't given Atlas access to it.",
        ),
        ("org_login_required", "Slack wants you to sign in to this workspace again."),
    ],
)
async def test_a_sign_in_slack_has_ended_needs_reconnecting_at_once_with_the_reason(
    using: Using, fake_slack: FakeSlack, error: str, reason: str
) -> None:
    reach = await connected(using, fake_slack)
    fake_slack.refuse("U0PRIYA", error)
    before = len(fake_slack.requests)

    told = await refused(reach)

    assert told == (
        f"priya@acme.com in Acme needs reconnecting: {reason} Ask the user to press Reconnect on"
        " the Connectors page."
    )
    assert [r.url.path for r in fake_slack.requests[before:]] == ["/api/auth.test"]
    assert state(using) == ("needs_reconnect", f"{reason} Press Reconnect.")


async def test_a_connection_needing_reconnecting_is_logged_by_workspace_never_by_token(
    using: Using, fake_slack: FakeSlack, caplog: pytest.LogCaptureFixture
) -> None:
    reach = await connected(using, fake_slack)
    fake_slack.refuse("U0PRIYA", "token_revoked")

    await refused(reach)

    logged = [r.getMessage() for r in caplog.records if r.name.startswith("atlas")]
    assert logged == [
        "a slack connection in workspace T0ACME needs reconnecting: You were signed out of this"
        " Slack workspace, or its admin removed Atlas."
    ]
    assert "xoxe" not in caplog.text and "priya@acme.com" not in caplog.text


async def test_refreshing_and_its_failure_are_logged_by_workspace_never_by_token(
    using: Using, fake_slack: FakeSlack, clock: MovableClock, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    reach = await connected(using, fake_slack)
    clock.now += timedelta(hours=13)
    await who_am_i(reach)
    fake_slack.refuse_refreshes("U0PRIYA", "internal_error")
    clock.now += timedelta(hours=13)

    await refused(reach)

    logged = [r.getMessage() for r in caplog.records if r.name.startswith("atlas")]
    assert "refreshed the token of a slack connection in workspace T0ACME" in logged
    assert (
        "refreshing the token of a slack connection in workspace T0ACME failed: internal_error"
        in logged
    )
    assert "xoxe" not in caplog.text and "priya@acme.com" not in caplog.text
