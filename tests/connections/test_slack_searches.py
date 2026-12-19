"""Searching Slack resolves full names and display names to member ids instead of broken handles."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest

from atlas.connections import slack_searches
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.connections.slack_searches import Wanted
from atlas.integrations.providers import Providers, account, exchange_code
from atlas.integrations.tokens import save_tokens
from atlas.store import connections, db
from tests.fakes.clock import MovableClock
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel, SlackPost

pytestmark = pytest.mark.anyio

ACME = SlackWorkspace("T0ACME", "Acme", "acme")
USER = SlackMember("U0USER", "user@acme.com", real_name="Alex User", handle="alex")
PRIYA = SlackMember(
    "U0PRIYA",
    "priya@acme.com",
    real_name="Priya Shah",
    display_name="Priya",
    handle="pshah",
)
RAJ = SlackMember("U0RAJ", "raj@acme.com", real_name="Raj Patel", handle="raj")
TS = "1791558000.000100"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))


@pytest.fixture
def fake_slack(clock: MovableClock) -> FakeSlack:
    return FakeSlack(clock)


@pytest.fixture
async def using(fake_slack: FakeSlack, clock: MovableClock) -> AsyncIterator[Using]:
    providers = Providers(fake_slack.provider())
    database = db.connect()
    try:
        yield Using(database, providers, clock)
    finally:
        database.close()
        await providers.aclose()


async def _connected(using: Using, fake_slack: FakeSlack) -> Reach:
    provider = using.providers.get("slack")
    assert provider is not None
    fake_slack.accept_code("code-search", ACME, USER)
    now = using.clock().timestamp()
    tokens = await exchange_code(
        provider,
        code="code-search",
        verifier="",
        redirect_uri="https://atlas.test/back",
        now=now,
    )
    signed_in = await account(provider, tokens)
    assert signed_in.workspace is not None
    where = signed_in.workspace
    connection = connections.save_connection(
        using.database,
        provider="slack",
        address=signed_in.address,
        name=signed_in.name,
        scopes=tokens.scopes,
        now=now,
        key=signed_in.key,
        workspace=connections.Workspace(where.id, where.name, where.address),
    )
    save_tokens(connection.id, tokens)
    reach = reach_by_id(using, connection.id)
    assert reach is not None
    return reach


async def test_full_person_name_resolves_to_member_id(using: Using, fake_slack: FakeSlack) -> None:
    fake_slack.content(ACME).add(
        USER,
        PRIYA,
        SlackChannel("C0DEAL", "acme-deal", members=("U0USER", "U0PRIYA")),
        SlackPost("C0DEAL", "U0PRIYA", TS, "Pricing looks ready."),
    )
    reach = await _connected(using, fake_slack)

    found = await slack_searches.search(
        reach, Wanted(words="pricing", person="Priya Shah"), limit=10
    )

    assert fake_slack.searches(ACME) == ["pricing from:<@U0PRIYA>"]
    assert [message.text for message in found.messages] == ["Pricing looks ready."]


async def test_single_word_name_not_matching_handle_resolves_to_member_id(
    using: Using, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ACME).add(
        USER,
        PRIYA,
        SlackChannel("C0DEAL", "acme-deal", members=("U0USER", "U0PRIYA")),
        SlackPost("C0DEAL", "U0PRIYA", TS, "Contract approved."),
    )
    reach = await _connected(using, fake_slack)

    found = await slack_searches.search(reach, Wanted(person="Priya"), limit=10)

    assert fake_slack.searches(ACME) == ["from:<@U0PRIYA>"]
    assert [message.text for message in found.messages] == ["Contract approved."]


async def test_unknown_multi_word_name_returns_empty_without_broken_from_query(
    using: Using, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ACME).add(
        USER,
        PRIYA,
        SlackChannel("C0DEAL", "acme-deal", members=("U0USER", "U0PRIYA")),
        SlackPost("C0DEAL", "U0PRIYA", TS, "Pricing looks ready."),
    )
    reach = await _connected(using, fake_slack)

    found = await slack_searches.search(reach, Wanted(person="Nobody Here"), limit=10)

    assert found == slack_searches.Found([], 0)
    assert fake_slack.searches(ACME) == []


async def test_handle_and_explicit_at_handle_keep_slack_handle_modifier(
    using: Using, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ACME).add(
        USER,
        RAJ,
        SlackChannel("C0DEAL", "acme-deal", members=("U0USER", "U0RAJ")),
        SlackPost("C0DEAL", "U0RAJ", TS, "Renewal sent."),
    )
    reach = await _connected(using, fake_slack)

    await slack_searches.search(reach, Wanted(person="@raj"), limit=10)
    await slack_searches.search(reach, Wanted(person="raj"), limit=10)
    await slack_searches.search(reach, Wanted(person="ghost"), limit=10)

    assert fake_slack.searches(ACME) == ["from:@raj", "from:@raj", "from:@ghost"]
