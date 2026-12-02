"""Requested Slack sends resolve exact destinations, files and warnings before execution."""

import sqlite3
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import approvals, connections, observations
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.slack_cards import (
    ANSWERED_LINK,
    ASKED,
    ASKED_LINK,
    ESOTERIA,
    action_outcome,
    card_of,
    connect_esoteria,
    propose,
    tool_output,
)
from tests.api.slack_chat import connect_slack
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel, SlackPost

type Json = dict[str, Any]


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


def test_approve_posts_the_message_once_as_the_rep_and_the_card_links_to_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    _, _events = propose(
        fake_openai, rpc, {"channel": "#deals", "text": "Acme signs Thursday, <@U0SAM>."}
    )

    updates = [action_outcome(_events)]

    assert [update["status"] for update in updates] == ["sent"]

    [posted] = fake_slack.calls("chat.postMessage")

    assert posted.form == {"channel": "C0DEALS", "text": "Acme signs Thursday, <@U0SAM>."}

    assert posted.team_id == "T0ESO"

    [linked] = fake_slack.calls("chat.getPermalink")

    assert linked.form == {"channel": "C0DEALS", "message_ts": "1791558000.000001"}

    assert updates[-1]["link"] == "https://esoteria.slack.com/archives/C0DEALS/p1791558000000001"

    assert [
        (p.user, p.text) for p in fake_slack.content(ESOTERIA).posts if p.channel_id == "C0DEALS"
    ] == [("U0VIVEK", "Acme signs Thursday, <@U0SAM>.")]


@pytest.mark.parametrize(
    "where",
    [
        {"link": ASKED_LINK},
        {"link": ANSWERED_LINK},
        {"channel": "C0ACME", "thread_ts": ASKED},
    ],
)
def test_a_reply_goes_into_its_thread_and_the_card_shows_the_message_it_answers(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, where: Json
) -> None:
    _, _events = propose(fake_openai, rpc, {**where, "text": "Thursday works."})

    updates = [action_outcome(_events)]

    [posted] = fake_slack.calls("chat.postMessage")

    assert posted.form == {"channel": "C0ACME", "text": "Thursday works.", "thread_ts": ASKED}

    assert (
        updates[-1]["link"]
        == "https://esoteria.slack.com/archives/C0ACME/p1791558000000001?thread_ts=1791554400.000100&cid=C0ACME"
    )


def test_a_message_to_an_archived_channel_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(
        SlackChannel("C0OLD", "old-deal", members=("U0VIVEK",), archived=True)
    )

    _, events = propose(fake_openai, rpc, {"channel": "#old-deal", "text": "Hi"})

    assert "approval.request" not in [e["type"] for e in events]

    assert tool_output(fake_openai) == {"error": "#old-deal is archived, so nobody can post in it."}


@pytest.mark.parametrize("channel", ["#acme-news", "C0NEWS"])
def test_a_public_channel_the_rep_isnt_in_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, channel: str
) -> None:
    fake_slack.content(ESOTERIA).add(SlackChannel("C0NEWS", "acme-news", members=("U0SAM",)))

    _, events = propose(fake_openai, rpc, {"channel": channel, "text": "Hi"})

    assert "approval.request" not in [e["type"] for e in events]

    assert tool_output(fake_openai) == {
        "error": (
            "The user isn't in #acme-news, so Atlas can't post there. The user can join "
            "it in Slack first, then ask again."
        )
    }


def test_a_reply_to_a_thread_that_isnt_there_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, events = propose(
        fake_openai, rpc, {"channel": "#acme-deal", "thread_ts": "1700000000.000100", "text": "Hi"}
    )

    assert "approval.request" not in [e["type"] for e in events]

    assert tool_output(fake_openai) == {"error": "Slack has no such thread."}


@pytest.mark.parametrize("person", ["priya@acme.com", "U0PRIYA", "Priya Rao", "@priya"])
def test_a_message_to_a_person_the_rep_has_no_dm_with_opens_one_only_once_approved(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, person: str
) -> None:
    _, _events = propose(fake_openai, rpc, {"people": [person], "text": "Thursday works."})

    [opened] = fake_slack.calls("conversations.open")

    assert opened.form == {"users": "U0PRIYA"}

    [posted] = fake_slack.calls("chat.postMessage")

    assert posted.form == {"channel": "DU0PRIYA", "text": "Thursday works."}


def test_a_new_dm_with_someone_from_another_company_warns_it_is_shared(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(
        SlackMember("U0RAJ", "raj@acme.com", real_name="Raj Patel", handle="raj", team_id="T0ACME")
    )

    _, events = propose(fake_openai, rpc, {"people": ["raj@acme.com"], "text": "Thursday?"})

    slack = action_outcome(events)["slack"]
    assert (slack["destination"]["shared"], slack["warnings"]) == (
        True,
        ["Shared with another company"],
    )
    assert tool_output(fake_openai)["warnings"] == ["Shared with another company"]


def test_a_message_to_a_person_goes_in_the_dm_the_rep_has_with_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(
        SlackChannel("D0PRIYA", kind="im", members=("U0VIVEK", "U0PRIYA"))
    )

    _, _events = propose(fake_openai, rpc, {"people": ["Priya Rao"], "text": "Thursday works."})

    assert fake_slack.calls("conversations.open") == []

    [posted] = fake_slack.calls("chat.postMessage")

    assert posted.form == {"channel": "D0PRIYA", "text": "Thursday works."}


@pytest.mark.parametrize("people", [["Priya Rao"], ["Priya Rao", "sam@esoteria.ai"]])
def test_allowing_a_new_dms_people_still_covers_that_dm_once_it_is_open(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, people: list[str]
) -> None:
    """Review of PR #475: Allow these recipients on the first message to Priya saved the rule for
    her member id, and that message opened the DM, so the next card, naming the DM's id, read as
    a conversation no rule covered: the user's yes stopped applying once it was used."""
    _, first = propose(fake_openai, rpc, {"people": people, "text": "Thursday works."})
    rpc.call("approval.save_send_rule", {"approval_id": card_of(first)["id"]})
    assert len(fake_slack.calls("conversations.open")) == 1

    _, again = propose(fake_openai, rpc, {"people": people, "text": "Friday works too."})

    card = card_of(again)
    assert card["slack"]["destination"]["channel_id"] is not None, "the DM is open now"
    assert card["draft_rule_saved"] is True


def test_a_dm_answers_the_newest_message_atlas_heard_from_the_other_person_not_the_users_own(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(
        SlackChannel("D0PRIYA", kind="im", members=("U0VIVEK", "U0PRIYA"))
    )
    with closing(connect()) as database:
        [account] = [c.id for c in connections.list_connections(database) if c.provider == "slack"]
        for ts, from_user in (("1791554400.000100", False), ("1791554500.000100", False)):
            _heard(database, account, f"D0PRIYA:{ts}", from_user=from_user)
        # The user's own message after them, as a send of Atlas's own reads once it went.
        _heard(database, account, "D0PRIYA:1791554600.000100", from_user=True)

    _, _events = propose(fake_openai, rpc, {"people": ["Priya Rao"], "text": "Thanks!"})

    with closing(connect()) as database:
        [card] = [c for c in approvals.recent_actions(database) if c.kind == "slack.send"]
    assert card.payload["replying_to"] == {"message_id": "D0PRIYA:1791554500.000100"}


def test_a_dm_answers_the_newest_message_by_its_own_time_not_an_edit_heard_after_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(
        SlackChannel("D0PRIYA", kind="im", members=("U0VIVEK", "U0PRIYA"))
    )
    with closing(connect()) as database:
        [account] = [c.id for c in connections.list_connections(database) if c.provider == "slack"]
        _heard(database, account, "D0PRIYA:1791554400.000100", from_user=False)
        _heard(database, account, "D0PRIYA:1791554500.000100", from_user=False)
        # Priya edits her first message, heard last.
        _heard(
            database,
            account,
            "D0PRIYA:1791554400.000100",
            from_user=False,
            heard_at=1791554900.0,
            subtype="message_changed",
        )

    _, _events = propose(fake_openai, rpc, {"people": ["Priya Rao"], "text": "Thanks!"})

    with closing(connect()) as database:
        [card] = [c for c in approvals.recent_actions(database) if c.kind == "slack.send"]
    assert card.payload["replying_to"] == {"message_id": "D0PRIYA:1791554500.000100"}


def test_a_post_in_a_channel_answers_no_message(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    with closing(connect()) as database:
        [account] = [c.id for c in connections.list_connections(database) if c.provider == "slack"]
        _heard(database, account, "C0DEALS:1791554400.000100", from_user=False)

    _, _events = propose(fake_openai, rpc, {"channel": "#deals", "text": "Acme signs Thursday."})

    with closing(connect()) as database:
        [card] = [c for c in approvals.recent_actions(database) if c.kind == "slack.send"]
    assert card.payload["replying_to"] is None


def _heard(
    database: sqlite3.Connection,
    account: str,
    resource: str,
    *,
    from_user: bool,
    heard_at: float | None = None,
    subtype: str | None = None,
) -> None:
    """A Slack message's change Atlas was told of in `resource`, its conversation and ts, when
    Slack said so (`heard_at`, else its ts)."""
    channel, ts = resource.split(":")
    at = heard_at or float(ts)
    observations.receive(
        database,
        observations.Observation(
            "slack.thread",
            account,
            resource,
            f"Ev{at}",
            at,
            {"from_user": from_user, "channel_id": channel, "message_ts": ts, "subtype": subtype},
        ),
        at,
    )


def test_a_message_to_a_few_people_goes_in_the_group_dm_they_have(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(
        SlackChannel("G0TRIO", kind="mpim", members=("U0VIVEK", "U0PRIYA", "U0SAM"))
    )

    _, _events = propose(
        fake_openai, rpc, {"people": ["Priya Rao", "sam@esoteria.ai"], "text": "Thursday?"}
    )

    assert fake_slack.calls("conversations.open") == []

    [posted] = fake_slack.calls("chat.postMessage")

    assert posted.form == {"channel": "G0TRIO", "text": "Thursday?"}


def test_a_message_to_a_person_past_the_first_thousands_goes_in_their_dm(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(
        *[
            SlackMember(f"U{n:05}", f"p{n}@esoteria.ai", real_name=f"Person {n}")
            for n in range(2_100)
        ],
        SlackMember("U0LEE", "lee@esoteria.ai", real_name="Lee Ann"),
        SlackChannel("D0LEE", kind="im", members=("U0VIVEK", "U0LEE")),
    )

    _, _events = propose(fake_openai, rpc, {"people": ["Lee Ann"], "text": "Thursday?"})

    [posted] = fake_slack.calls("chat.postMessage")
    assert posted.form == {"channel": "D0LEE", "text": "Thursday?"}


def test_a_message_to_someone_nobody_matches_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, events = propose(fake_openai, rpc, {"people": ["Priya Rao", "Lee Ann"], "text": "Hi"})

    assert "approval.request" not in [e["type"] for e in events]

    assert tool_output(fake_openai) == {
        "error": (
            "Atlas found nobody matching Lee Ann in Esoteria; FindSlackPeopleAndChannels finds "
            "people by name or email."
        )
    }


def test_a_group_dm_takes_at_most_eight_people(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    people = [f"person{n}@acme.com" for n in range(9)]

    _, events = propose(fake_openai, rpc, {"people": people, "text": "Hi all"})

    assert "approval.request" not in [e["type"] for e in events]

    assert tool_output(fake_openai) == {
        "error": "A group DM takes at most 8 people besides the user."
    }


def test_the_card_warns_of_a_shared_channel_and_a_message_that_notifies_everyone(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, _events = propose(
        fake_openai, rpc, {"channel": "#acme-deal", "text": "<!channel> pricing is final."}
    )

    warnings = ["Shared with another company", "Notifies everyone in #acme-deal (42 people)"]

    assert tool_output(fake_openai)["warnings"] == warnings


@pytest.mark.parametrize(
    ("markup", "warning"),
    [
        ("<!everyone> we signed", "Notifies everyone in #deals (2 people)"),
        ("<!here|here> we signed", "Notifies everyone active in #deals (up to 2 people)"),
        ("we signed, @channel", None),
    ],
)
def test_only_slacks_own_markup_notifies_everyone(
    fake_openai: FakeOpenAI, rpc: Rpc, markup: str, warning: str | None
) -> None:
    _, _events = propose(fake_openai, rpc, {"channel": "#deals", "text": markup})

    assert tool_output(fake_openai).get("warnings") == ([warning] if warning else None)


MENTIONS = (
    "<@U0SAM>, <@U0PRIYA> says Acme signs Thursday &amp; <https://acme.com/deal|the deal> is in"
    " <#C0ACME>."
)


ACME = SlackWorkspace("T0ACME", "Acme", "acme")
VIVEK_AT_ACME = SlackMember("U0VIVEKA", "vivek@esoteria.ai", real_name="Vivek K", handle="vivek")
PRIYA_AT_ACME = SlackMember("U0PRIYAA", "priya@acme.com", real_name="Priya Rao", handle="priya")


@pytest.fixture
def acme(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    """Vivek is also a guest in Acme's own workspace, connected second."""
    connect_slack(rpc, browser, fake_slack, ACME, VIVEK_AT_ACME)
    fake_slack.content(ACME).add(
        PRIYA_AT_ACME,
        SlackChannel("C0PRICE", "pricing", members=("U0VIVEKA", "U0PRIYAA")),
        SlackChannel("C0GENA", "general", members=("U0VIVEKA", "U0PRIYAA")),
        SlackPost("C0PRICE", "U0PRIYAA", ASKED, "Final numbers?"),
    )
    fake_slack.content(ESOTERIA).add(SlackChannel("C0GENE", "general", members=("U0VIVEK",)))


@pytest.mark.usefixtures("acme")
@pytest.mark.parametrize(
    "where",
    [
        {"channel": "#pricing"},
        {"link": "https://acme.slack.com/archives/C0PRICE/p1791554400000100"},
        {"people": ["Priya Rao"], "workspace": "Acme"},
    ],
)
def test_with_two_workspaces_a_message_goes_from_the_one_its_conversation_is_in(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, where: Json
) -> None:
    _, _events = propose(fake_openai, rpc, {**where, "text": "Final."})

    [posted] = fake_slack.calls("chat.postMessage")

    assert posted.team_id == "T0ACME"


@pytest.mark.usefixtures("acme")
def test_with_two_workspaces_a_new_dm_goes_from_the_first(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    _, _events = propose(fake_openai, rpc, {"people": ["Priya Rao"], "text": "Hi"})

    [posted] = fake_slack.calls("chat.postMessage")

    assert (posted.team_id, posted.form["channel"]) == ("T0ESO", "DU0PRIYA")


@pytest.mark.usefixtures("acme")
def test_a_channel_in_both_workspaces_is_asked_about(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, events = propose(fake_openai, rpc, {"channel": "#general", "text": "Hi all"})

    assert "approval.request" not in [e["type"] for e in events]

    assert tool_output(fake_openai) == {
        "error": "#general is in Esoteria and Acme: say which with workspace."
    }
