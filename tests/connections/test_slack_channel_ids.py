"""Slack channel-ID and archive-link handling across standard and non-standard channel IDs."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest

from atlas.connections import slack_conversations, slack_finds
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.connections.slack_conversations import Asked
from atlas.integrations.providers import Providers, account, exchange_code
from atlas.integrations.slack_web import MessageLink, is_channel_id, message_link, permalink
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import Workspace, save_connection
from atlas.store.db import connect
from atlas.tools import slack_results, slack_send
from tests.fakes.clock import MovableClock
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel, SlackPost

pytestmark = pytest.mark.anyio

BENCH = SlackWorkspace("T0BENCH", "Bench", "bench")
PRIYA = SlackMember("U0PRIYA", "priya@bench.com", real_name="Priya Rao", handle="priya")
RAJ = SlackMember("U0RAJ", "raj@bench.com", real_name="Raj Patel", handle="raj")
MSG_TS = "1773997200.000000"
REPLY_TS = "1773997260.000000"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))


@pytest.fixture
def fake_slack(clock: MovableClock) -> FakeSlack:
    return FakeSlack(clock)


@pytest.fixture
async def reach(fake_slack: FakeSlack, clock: MovableClock) -> AsyncIterator[Reach]:
    providers = Providers(fake_slack.provider())
    using = Using(connect(), providers, clock)
    try:
        provider = using.providers.get("slack")
        assert provider is not None
        fake_slack.accept_code("code-1", BENCH, PRIYA)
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
        found = reach_by_id(using, connection.id)
        assert found is not None
        fake_slack.content(BENCH).add(
            RAJ,
            SlackChannel("C0GEN", "general", members=("U0PRIYA", "U0RAJ")),
            SlackChannel("C_HELPDESK", "helpdesk", members=("U0PRIYA", "U0RAJ")),
            SlackChannel("C_FIN_ALERTS", "finance-alerts", members=("U0PRIYA", "U0RAJ")),
            SlackChannel("C_HRL_5115", "hr-legal", members=("U0PRIYA", "U0RAJ")),
            SlackChannel("ch_product", "product", members=("U0PRIYA", "U0RAJ")),
            SlackChannel("ch_sales", "sales", members=("U0PRIYA", "U0RAJ")),
            SlackChannel("ch_archived", "old-sales", archived=True, members=("U0PRIYA",)),
            SlackChannel("dm_raj", kind="im", members=("U0PRIYA", "U0RAJ")),
            SlackPost("C_HELPDESK", "U0RAJ", MSG_TS, "Ticket opened"),
            SlackPost("C_HELPDESK", "U0PRIYA", REPLY_TS, "On it", thread_ts=MSG_TS),
            SlackPost("ch_product", "U0RAJ", MSG_TS, "Roadmap updated"),
            SlackPost("ch_product", "U0PRIYA", REPLY_TS, "Looks good", thread_ts=MSG_TS),
            SlackPost("dm_raj", "U0RAJ", MSG_TS, "Quick ping"),
        )
        yield found
    finally:
        await providers.aclose()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("C0DEAL", True),
        ("G0TRIO", True),
        ("D0RAJ", True),
        ("C_HELPDESK", True),
        ("C_FIN_ALERTS", True),
        ("C_HRL_5115", True),
        ("D_ALICE", True),
        ("G_TEAM_1", True),
        ("general", False),
        ("#general", False),
        ("acme-deal", False),
        ("not-a-channel", False),
        ("ch_product", False),
        ("ch_sales", False),
        ("C", False),
        ("C1", False),
        ("C_", False),
    ],
)
def test_is_channel_id_accepts_uppercase_underscore_ids_and_rejects_names(
    value: str, expected: bool
) -> None:
    assert is_channel_id(value) is expected


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        (
            "https://bench.slack.com/archives/C0DEAL/p1773997200000000",
            MessageLink("bench.slack.com", "C0DEAL", MSG_TS, None),
        ),
        (
            "https://bench.slack.com/archives/C_HELPDESK/p1773997200000000",
            MessageLink("bench.slack.com", "C_HELPDESK", MSG_TS, None),
        ),
        (
            f"https://bench.slack.com/archives/C_HELPDESK/p1773997260000000?thread_ts={MSG_TS}&cid=C_HELPDESK",
            MessageLink("bench.slack.com", "C_HELPDESK", REPLY_TS, MSG_TS),
        ),
        (
            "https://bench.slack.com/archives/ch_product/p1773997200000000/",
            MessageLink("bench.slack.com", "ch_product", MSG_TS, None),
        ),
        (
            f"https://bench.slack.com/archives/ch_sales/p1773997260000000?thread_ts={MSG_TS}&cid=ch_sales",
            MessageLink("bench.slack.com", "ch_sales", REPLY_TS, MSG_TS),
        ),
    ],
)
def test_message_link_parses_standard_underscore_and_lowercase_channel_ids(
    link: str, expected: MessageLink
) -> None:
    assert message_link(link) == expected


@pytest.mark.parametrize("channel_id", ["C0DEAL", "C_HELPDESK", "ch_product"])
def test_permalink_round_trips_through_message_link(channel_id: str) -> None:
    top = permalink("bench.slack.com", channel_id, MSG_TS, None)
    reply = permalink("bench.slack.com", channel_id, REPLY_TS, MSG_TS)

    assert message_link(top) == MessageLink("bench.slack.com", channel_id, MSG_TS, None)
    assert message_link(reply) == MessageLink("bench.slack.com", channel_id, REPLY_TS, MSG_TS)


@pytest.mark.parametrize(
    "link",
    [
        "http://bench.slack.com/archives/C_HELPDESK/p1773997200000000",
        "https://bench.com/archives/C_HELPDESK/p1773997200000000",
        "https://bench.slack.com/archives/C_HELPDESK",
        "https://bench.slack.com/archives/C_HELPDESK/p123456",
        "https://bench.slack.com/archives/C_HELPDESK/not-a-ts",
        "https://bench.slack.com/archives//p1773997200000000",
        "https://bench.slack.com/archives/../p1773997200000000",
        "https://bench.slack.com/archives/C_HELPDESK/extra/p1773997200000000",
        "https://bench.slack.com/messages/C_HELPDESK/p1773997200000000",
    ],
)
def test_message_link_rejects_malformed_links(link: str) -> None:
    assert message_link(link) is None


@pytest.mark.parametrize(
    ("asked", "expected_id", "expected_name"),
    [
        ("C_HELPDESK", "C_HELPDESK", "helpdesk"),
        ("ch_product", "ch_product", "product"),
        ("ch_sales", "ch_sales", "sales"),
        ("ch_archived", "ch_archived", "old-sales"),
        ("#general", "C0GEN", "general"),
        ("general", "C0GEN", "general"),
        ("#helpdesk", "C_HELPDESK", "helpdesk"),
        ("product", "ch_product", "product"),
    ],
)
async def test_channel_named_matches_exact_channel_id_and_channel_name(
    reach: Reach, asked: str, expected_id: str, expected_name: str
) -> None:
    found = await slack_finds.channel_named(reach, asked)

    assert found is not None
    assert (found.channel_id, found.name) == (expected_id, expected_name)


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        ("C_HELPDESK", "C_HELPDESK"),
        ("C_FIN_ALERTS", "C_FIN_ALERTS"),
        ("ch_product", "ch_product"),
        ("ch_sales", "ch_sales"),
        ("#general", "C0GEN"),
        ("finance alerts", "C_FIN_ALERTS"),
    ],
)
async def test_find_channels_matches_nonstandard_ids_and_names(
    reach: Reach, query: str, expected_id: str
) -> None:
    finds = await slack_finds.find_channels(reach, query, limit=10)

    assert [channel.channel_id for channel in finds.found] == [expected_id]


@pytest.mark.parametrize(
    ("asked_channel", "expected_id"),
    [
        ("C_HELPDESK", "C_HELPDESK"),
        ("C_FIN_ALERTS", "C_FIN_ALERTS"),
        ("C_HRL_5115", "C_HRL_5115"),
        ("ch_product", "ch_product"),
        ("ch_sales", "ch_sales"),
        ("dm_raj", "dm_raj"),
        ("#general", "C0GEN"),
        ("general", "C0GEN"),
    ],
)
async def test_locate_resolves_nonstandard_channel_ids_and_names(
    reach: Reach, asked_channel: str, expected_id: str
) -> None:
    place = await slack_conversations.locate(reach, Asked(channel=asked_channel))

    assert place is not None
    assert place.channel.channel_id == expected_id


@pytest.mark.parametrize(
    ("link", "expected_id", "expected_text"),
    [
        (
            "https://bench.slack.com/archives/C_HELPDESK/p1773997200000000",
            "C_HELPDESK",
            "Ticket opened",
        ),
        (
            f"https://bench.slack.com/archives/ch_product/p1773997260000000?thread_ts={MSG_TS}&cid=ch_product",
            "ch_product",
            "Roadmap updated",
        ),
        (
            "https://bench.slack.com/archives/dm_raj/p1773997200000000",
            "dm_raj",
            "Quick ping",
        ),
    ],
)
async def test_archive_links_with_nonstandard_ids_locate_and_read(
    reach: Reach, link: str, expected_id: str, expected_text: str
) -> None:
    asked, there = slack_results.in_link([reach], link)
    found_reach, place = await slack_results.located(there, asked)
    page = await slack_conversations.read(found_reach, place, after=None, before=None, cursor="")

    assert place.channel.channel_id == expected_id
    assert page.messages[0].text == expected_text


@pytest.mark.parametrize(
    ("args", "expected_id"),
    [
        ({"channel": "C_HELPDESK"}, "C_HELPDESK"),
        ({"channel": "ch_sales"}, "ch_sales"),
        ({"link": "https://bench.slack.com/archives/C_HELPDESK/p1773997200000000"}, "C_HELPDESK"),
        ({"link": "https://bench.slack.com/archives/ch_product/p1773997200000000"}, "ch_product"),
    ],
)
async def test_slack_send_destination_accepts_nonstandard_channel_ids_and_links(
    reach: Reach, args: dict[str, str], expected_id: str
) -> None:
    _, place = await slack_send.destination(args, [reach])

    assert isinstance(place, slack_conversations.Place)
    assert place.channel.channel_id == expected_id


async def test_missing_uppercase_underscore_id_is_reported_without_hash_prefix(
    reach: Reach,
) -> None:
    with pytest.raises(slack_results.Refused) as refused:
        await slack_results.located([reach], Asked(channel="C_MISSING"))

    assert str(refused.value) == (
        "Atlas found no channel C_MISSING in Bench: there is none, or it is private and the user"
        " isn't in it."
    )
