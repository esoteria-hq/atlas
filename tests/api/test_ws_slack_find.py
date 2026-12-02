"""Chat finds people and channels in Slack: FindSlackPeopleAndChannels looks in every connected
workspace for a person by name, email or member id, and a channel by name, saying whether it is
private, whether it is shared with another company and how many people are in it."""

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import Waits
from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack, run_tool
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel

ACME = SlackWorkspace("T0ACME", "Acme", "acme")
PRIYA = SlackMember("U0PRIYA", "priya@acme.com", real_name="Priya Rao", display_name="Priya")
GLOBEX = SlackWorkspace("T0GLOBEX", "Globex", "globex")
VIVEK = SlackMember("U0VIVEK", "vivek@globex.com", real_name="Vivek K", handle="vivek")
RAJ = SlackMember(
    "U0RAJ",
    "raj@acme.com",
    real_name="Raj Patel",
    display_name="raj",
    handle="raj",
    tz="America/New_York",
    title="Head of Procurement",
)


@pytest.fixture
def two_workspaces(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    connect_slack(rpc, browser, fake_slack, GLOBEX, VIVEK)


@pytest.mark.usefixtures("two_workspaces")
def test_people_are_found_by_name_in_every_workspace(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    others = [
        SlackMember(f"U{n:04}", f"person{n}@acme.com", real_name=f"Person {n}") for n in range(250)
    ]
    fake_slack.content(ACME).add(
        *others,
        SlackMember("U0OLD", "old@acme.com", real_name="Raj Old", deleted=True),
        SlackMember("U0BOT", "", real_name="Rajbot", bot=True),
        RAJ,
    )
    fake_slack.content(GLOBEX).add(
        SlackMember(
            "U0SINGH", "raj@globex.com", real_name="Raj Singh", title="CFO", tz="Asia/Kolkata"
        )
    )

    result = run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", {"person": "Raj"})

    assert result["people"] == [
        {
            "workspace": "Acme",
            "name": "Raj Patel",
            "title": "Head of Procurement",
            "email": "raj@acme.com",
            "timezone": "America/New_York",
            "member_id": "U0RAJ",
        },
        {
            "workspace": "Globex",
            "name": "Raj Singh",
            "title": "CFO",
            "email": "raj@globex.com",
            "timezone": "Asia/Kolkata",
            "member_id": "U0SINGH",
        },
    ]
    assert result["message"] == "Found 2 people."
    acme_pages = [r.form for r in fake_slack.calls("users.list") if r.team_id == "T0ACME"]
    assert acme_pages == [{"limit": "200"}, {"limit": "200", "cursor": "200"}]


@pytest.mark.usefixtures("two_workspaces")
@pytest.mark.parametrize(
    ("person", "method", "asked"),
    [
        ("Raj@Acme.com", "users.lookupByEmail", {"email": "raj@acme.com"}),
        ("U0RAJ", "users.info", {"user": "U0RAJ"}),
    ],
)
def test_a_person_is_found_by_email_or_member_id_only_where_they_are(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_slack: FakeSlack,
    person: str,
    method: str,
    asked: dict[str, str],
) -> None:
    fake_slack.content(ACME).add(RAJ)

    result = run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", {"person": person})

    assert [(p["workspace"], p["member_id"]) for p in result["people"]] == [("Acme", "U0RAJ")]
    assert "problems" not in result
    looked_in = sorted(r.team_id for r in fake_slack.calls(method) if r.form == asked)
    assert looked_in == ["T0ACME", "T0GLOBEX"]
    assert fake_slack.calls("users.list") == []


@pytest.mark.usefixtures("two_workspaces")
def test_channels_are_found_by_name_with_whether_shared_and_how_many_are_in_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ACME).add(
        SlackChannel("C0DEAL", "acme-deal", shared=True, people=42),
        SlackChannel("C0INT", "acme-deal-internal", private=True, members=("U0PRIYA", "U0RAJ")),
        SlackChannel("C0SECRET", "acme-deal-board", private=True, members=("U0RAJ",)),
        SlackChannel("C0OLD", "acme-deal-2025", archived=True, people=8),
        SlackChannel("C0BIG", "deal-desk-acme", people=310, counted_in_list=False),
        SlackChannel("C0GEN", "general", people=500),
    )
    fake_slack.content(GLOBEX).add(
        SlackChannel("C0PART", "acme-partnership", shared=True, people=12)
    )

    result = run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", {"channel": "#acme deal"})

    assert result["channels"] == [
        {
            "workspace": "Acme",
            "name": "#acme-deal",
            "channel_id": "C0DEAL",
            "private": False,
            "shared_with_another_company": True,
            "members": 42,
        },
        {
            "workspace": "Acme",
            "name": "#acme-deal-internal",
            "channel_id": "C0INT",
            "private": True,
            "shared_with_another_company": False,
            "members": 2,
        },
        {
            "workspace": "Acme",
            "name": "#deal-desk-acme",
            "channel_id": "C0BIG",
            "private": False,
            "shared_with_another_company": False,
            "members": 310,
        },
    ]
    assert result["message"] == "Found 3 channels."
    [listing] = [r.form for r in fake_slack.calls("conversations.list") if r.team_id == "T0ACME"]
    assert listing == {
        "types": "public_channel,private_channel",
        "exclude_archived": "true",
        "limit": "200",
    }
    [info] = fake_slack.calls("conversations.info")
    assert info.form == {"channel": "C0BIG", "include_num_members": "true"}


@pytest.mark.usefixtures("two_workspaces")
@pytest.mark.parametrize(
    ("arguments", "listed", "said"),
    [
        (
            {"person": "sam"},
            "people",
            "Found 10 people. There are more: give a fuller name or an email to narrow it.",
        ),
        (
            {"channel": "deal"},
            "channels",
            "Found 10 channels. There are more: give more of the channel's name to narrow it.",
        ),
    ],
)
def test_more_found_than_shown_says_how_to_narrow_it(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_slack: FakeSlack,
    arguments: dict[str, str],
    listed: str,
    said: str,
) -> None:
    for workspace in (ACME, GLOBEX):
        fake_slack.content(workspace).add(
            *[
                SlackMember(f"U0{workspace.domain}{n}", f"sam{n}@x.com", real_name=f"Sam {n}")
                for n in range(7)
            ],
            *[SlackChannel(f"C0{workspace.domain}{n}", f"deal-{n}", people=3) for n in range(7)],
        )

    result = run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", arguments)

    assert len(result[listed]) == 10
    assert result["message"] == said


def test_a_huge_workspace_is_looked_through_to_its_end(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    fake_slack.content(ACME).add(
        *[SlackMember(f"U{n:05}", f"p{n}@acme.com", real_name=f"Person {n}") for n in range(2_100)],
        RAJ,
    )

    result = run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", {"person": "Raj Patel"})

    assert [person["name"] for person in result["people"]] == ["Raj Patel"]
    assert result["message"] == "Found 1 person."
    assert len(fake_slack.calls("users.list")) == 11


def test_a_workspace_too_big_to_look_through_in_a_minute_says_how_far_atlas_got(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, waits: Waits
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    fake_slack.content(ACME).add(
        *[SlackMember(f"U{n:05}", f"p{n}@acme.com", real_name=f"Person {n}") for n in range(2_100)],
        RAJ,
    )
    fake_slack.busy("users.list", 2, retry_after=31)

    result = run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", {"person": "Raj Patel"})

    assert result["people"] == []
    assert result["message"] == (
        "Found 0 people. Atlas looked through the first 200 people in Acme, all it could in a"
        " minute; an email or member id finds anyone."
    )
    assert waits == [31, 31]
    assert len(fake_slack.calls("users.list")) == 3


@pytest.mark.parametrize(
    ("connected", "arguments", "error"),
    [
        (
            True,
            {},
            "Say who or what to find: person (a name or email) or channel (a name).",
        ),
        (
            False,
            {"person": "Raj"},
            "No Slack workspace is connected. Ask the user to connect Slack on the Connectors"
            " page.",
        ),
    ],
)
def test_a_find_that_cant_run_says_why(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    connected: bool,
    arguments: dict[str, str],
    error: str,
) -> None:
    if connected:
        connect_slack(rpc, browser, fake_slack, ACME, PRIYA)

    result = run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", arguments)

    assert result == {"error": error}
