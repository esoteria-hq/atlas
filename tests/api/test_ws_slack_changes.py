"""Slack's small extras, as Grok Bot has them (.scratch/ui-map-and-slack-extras/): Atlas fixes the
words of a message it sent, reacts to a message, and sets the user's status, each going once Auto
Review lets it; it takes back a message it sent only on the user's yes on its card, whatever the
action's level (docs/adr/2026-11-02-taking-back-a-slack-message-keeps-its-card.md); it never edits
or deletes a message it didn't send; and a workspace connected before the new scopes is told to
connect again."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.config import save_rep_timezone
from tests.api.rpc import Rpc
from tests.api.slack_cards import (
    ANSWERED_LINK,
    ASKED,
    ASKED_LINK,
    ESOTERIA,
    TEAM,
    VIVEK,
    connect_esoteria,
    propose,
)
from tests.api.slack_chat import connect_slack, slack_state
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_slack import SLACK_SCOPES, FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.reviewer import reviewed
from tests.fakes.slack_content import SlackChannel

type Json = dict[str, Any]

TYPO = {"channel": "#deals", "text": "Acme signs Thrusday."}


def _sent(fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack) -> str:
    """A message Atlas sent to #deals on the user's Send: its link."""
    _, events = propose(fake_openai, rpc, TYPO)
    card = next(e for e in reversed(events) if e["type"] == "approval.update")["payload"]["card"]
    assert card["status"] == "sent"
    [post] = [p for p in fake_slack.content(ESOTERIA).posts if p.channel_id == "C0DEALS"]
    return f"https://esoteria.slack.com/archives/C0DEALS/p{post.ts.replace('.', '')}"


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json) -> tuple[list[Json], Json]:
    """A chat turn in which the model calls `tool` once: its events and what the tool answered."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="change-1"))
    fake_openai.reply("Done.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "Please do that in Slack")
    output = next(
        item["output"]
        for request in reversed(fake_openai.requests)
        for item in conversation(request)
        if item.get("call_id") == "change-1" and item["type"] == "function_call_output"
    )
    return events, json.loads(output)


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def _posts(fake_slack: FakeSlack, channel: str) -> list[str]:
    return [p.text for p in fake_slack.content(ESOTERIA).posts if p.channel_id == channel]


def _slack_connection(rpc: Rpc) -> str:
    [found] = [
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "slack"
    ]
    return found


@pytest.fixture
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


@pytest.mark.usefixtures("esoteria")
def test_atlas_fixes_the_words_of_a_message_it_sent_once_auto_review_lets_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    sent = _sent(fake_openai, rpc, fake_slack)
    before = len(reviewed(fake_openai))

    events, answer = _chat(
        fake_openai, rpc, "EditSlackMessage", {"link": sent, "text": "Acme signs Thursday."}
    )

    assert _cards(events) == []
    assert "error" not in answer
    assert _posts(fake_slack, "C0DEALS") == ["Acme signs Thursday."]
    [asked] = reviewed(fake_openai)[before:]
    assert "Acme signs Thursday." in json.dumps(asked["input"], ensure_ascii=False)
    # Slack reads an edit's words as written, as it does a new message: a plain "@channel" stays
    # words, never a mention the floor didn't see.
    [update] = fake_slack.calls("chat.update")
    assert update.form["parse"] == "none"


@pytest.mark.usefixtures("esoteria")
def test_a_take_back_slack_cant_reach_the_channel_for_is_not_called_gone(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    sent = _sent(fake_openai, rpc, fake_slack)
    fake_slack.fail("chat.delete", "channel_not_found")

    events, _ = _chat(fake_openai, rpc, "DeleteSlackMessage", {"link": sent})
    decide(rpc, _cards(events)[0], "approve")

    assert updates_until_settled(rpc)[-1]["status"] != "sent"
    assert _posts(fake_slack, "C0DEALS") == ["Acme signs Thrusday."]


@pytest.mark.usefixtures("esoteria")
def test_a_message_already_gone_counts_as_taken_back(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    sent = _sent(fake_openai, rpc, fake_slack)
    fake_slack.fail("chat.delete", "message_not_found")

    events, _ = _chat(fake_openai, rpc, "DeleteSlackMessage", {"link": sent})
    decide(rpc, _cards(events)[0], "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"


@pytest.mark.usefixtures("esoteria")
@pytest.mark.parametrize("tool", ["EditSlackMessage", "DeleteSlackMessage"])
@pytest.mark.parametrize("link", [ASKED_LINK, ANSWERED_LINK], ids=["someone-elses", "users-own"])
def test_a_message_atlas_didnt_send_is_never_edited_or_taken_back(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, tool: str, link: str
) -> None:
    arguments = {"link": link, **({"text": "Changed."} if tool == "EditSlackMessage" else {})}

    events, answer = _chat(fake_openai, rpc, tool, arguments)

    assert _cards(events) == []
    assert "Atlas didn't send" in answer["error"]
    assert _posts(fake_slack, "C0ACME") == [post.text for post in TEAM[4:]]
    assert not fake_slack.calls("chat.update") and not fake_slack.calls("chat.delete")


@pytest.mark.usefixtures("esoteria")
def test_an_edit_that_tells_the_whole_channel_keeps_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    sent = _sent(fake_openai, rpc, fake_slack)

    events, answer = _chat(
        fake_openai,
        rpc,
        "EditSlackMessage",
        {"link": sent, "text": "<!channel> Acme signs Thursday."},
    )

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("tool.action", "pending")
    assert "approval_id" in answer
    assert _posts(fake_slack, "C0DEALS") == ["Acme signs Thrusday."]


@pytest.mark.usefixtures("esoteria")
def test_a_reaction_goes_on_a_message_and_comes_off_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    _, added = _chat(
        fake_openai, rpc, "ReactToSlackMessage", {"link": ASKED_LINK, "emoji": ":eyes:"}
    )
    on = {at: list(each) for at, each in fake_slack.content(ESOTERIA).reactions.items()}
    _, taken = _chat(
        fake_openai,
        rpc,
        "ReactToSlackMessage",
        {"link": ASKED_LINK, "emoji": "eyes", "remove": True},
    )

    assert "error" not in added and "error" not in taken
    assert on == {("C0ACME", ASKED): [("eyes", VIVEK.member_id)]}
    assert fake_slack.content(ESOTERIA).reactions == {("C0ACME", ASKED): []}


@pytest.mark.usefixtures("esoteria")
def test_the_users_status_is_set_until_a_time_and_cleared(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    _, set_ = _chat(
        fake_openai,
        rpc,
        "SetSlackStatus",
        {"text": "At the Acme offsite", "emoji": ":palm_tree:", "minutes": 90},
    )
    status = dict(fake_slack.content(ESOTERIA).statuses[VIVEK.member_id])
    _, cleared = _chat(fake_openai, rpc, "SetSlackStatus", {"clear": True})

    assert "error" not in set_ and "error" not in cleared
    assert (status["status_text"], status["status_emoji"]) == ("At the Acme offsite", ":palm_tree:")
    assert int(status["status_expiration"]) > 0
    assert fake_slack.content(ESOTERIA).statuses[VIVEK.member_id] == {
        "status_text": "",
        "status_emoji": "",
        "status_expiration": 0,
    }


@pytest.mark.usefixtures("esoteria")
def test_taking_back_a_message_waits_on_its_card_even_when_the_user_always_allows_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    sent = _sent(fake_openai, rpc, fake_slack)
    level = {"connection_id": _slack_connection(rpc), "action": "DeleteSlackMessage"}
    rpc.call("permission_levels.set", {**level, "level": "always_allow"})

    events, answer = _chat(fake_openai, rpc, "DeleteSlackMessage", {"link": sent})

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("tool.action", "pending")
    assert "approval_id" in answer
    assert _posts(fake_slack, "C0DEALS") == ["Acme signs Thrusday."]
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _posts(fake_slack, "C0DEALS") == []


def test_a_workspace_connected_before_the_new_scopes_is_told_to_connect_again(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    older = [s for s in SLACK_SCOPES if s not in ("reactions:write", "users.profile:write")]
    code = "code-older"
    fake_slack.accept_code(code, ESOTERIA, VIVEK, scopes=older)
    state = slack_state(rpc)
    browser.get("/oauth/callback", params={"code": code, "state": state})
    fake_slack.content(ESOTERIA).add(*TEAM)

    _, answer = _chat(
        fake_openai, rpc, "ReactToSlackMessage", {"link": ASKED_LINK, "emoji": "eyes"}
    )

    assert "Connect Slack on the Connectors page" in answer["error"]
    assert fake_slack.content(ESOTERIA).reactions == {}


@pytest.mark.usefixtures("esoteria")
@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("ReactToSlackMessage", {"link": ASKED_LINK, "emoji": "not an emoji!"}),
        ("SetSlackStatus", {"text": "Out", "minutes": 0}),
        ("SetSlackStatus", {}),
    ],
)
def test_a_call_that_could_never_run_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, tool: str, arguments: Json
) -> None:
    events, answer = _chat(fake_openai, rpc, tool, arguments)

    assert _cards(events) == []
    assert "error" in answer
    assert fake_slack.content(ESOTERIA).reactions == {}
    assert fake_slack.content(ESOTERIA).statuses == {}


GLOBEX = SlackWorkspace("T0GLOBEX", "Globex", "globex")
VIVEK_AT_GLOBEX = SlackMember("U0VK", "vivek@globex.com", real_name="Vivek K")


def _connection_of(rpc: Rpc, workspace: str) -> str:
    [found] = [
        c["id"]
        for c in rpc.call("connection.list")["connections"]
        if c["provider"] == "slack" and workspace in json.dumps(c)
    ]
    return found


@pytest.fixture
def two_workspaces(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)
    connect_slack(rpc, browser, fake_slack, GLOBEX, VIVEK_AT_GLOBEX)
    fake_slack.content(GLOBEX).add(SlackChannel("C0GENERAL", "general", members=("U0VK",)))


@pytest.mark.usefixtures("two_workspaces")
def test_a_reaction_named_by_channel_follows_its_own_workspaces_switch(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    at_acme = {"channel": "#acme-deal", "ts": ASKED, "emoji": "eyes"}
    rpc.call(
        "permission_levels.set",
        {
            "connection_id": _connection_of(rpc, "Globex"),
            "action": "ReactToSlackMessage",
            "enabled": False,
        },
    )
    _, went = _chat(fake_openai, rpc, "ReactToSlackMessage", at_acme)
    rpc.call(
        "permission_levels.set",
        {
            "connection_id": _connection_of(rpc, "Esoteria"),
            "action": "ReactToSlackMessage",
            "enabled": False,
        },
    )
    _, refused = _chat(fake_openai, rpc, "ReactToSlackMessage", {**at_acme, "emoji": "tada"})

    assert "error" not in went
    assert "switched" in refused["error"] and "Esoteria" in refused["error"]
    assert fake_slack.content(ESOTERIA).reactions == {
        ("C0ACME", ASKED): [("eyes", VIVEK.member_id)]
    }


@pytest.mark.usefixtures("two_workspaces")
@pytest.mark.parametrize(
    ("channel", "said"), [("#general-both", "Esoteria and Globex"), ("#nowhere", "nowhere")]
)
def test_a_channel_in_both_workspaces_or_neither_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, channel: str, said: str
) -> None:
    fake_slack.content(ESOTERIA).add(SlackChannel("C0BOTH1", "general-both", members=("U0VIVEK",)))
    fake_slack.content(GLOBEX).add(SlackChannel("C0BOTH2", "general-both", members=("U0VK",)))

    events, answer = _chat(
        fake_openai, rpc, "ReactToSlackMessage", {"channel": channel, "ts": ASKED, "emoji": "eyes"}
    )

    assert _cards(events) == []
    assert said in answer["error"]
    assert fake_slack.content(ESOTERIA).reactions == {}
    assert fake_slack.content(GLOBEX).reactions == {}


@pytest.mark.usefixtures("esoteria")
def test_a_change_card_names_the_conversation_and_the_message_not_their_ids(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    save_rep_timezone("Asia/Kolkata")
    level = {"connection_id": _slack_connection(rpc), "action": "ReactToSlackMessage"}
    rpc.call("permission_levels.set", {**level, "level": "needs_approval"})

    events, _ = _chat(
        fake_openai, rpc, "ReactToSlackMessage", {"link": ASKED_LINK, "emoji": "eyes"}
    )

    [card] = _cards(events)
    assert card["tool_action"]["lines"] == [
        {"label": "Conversation", "value": "#acme-deal", "before": None},
        {
            "label": "Message",
            "value": "“Can we meet @Vivek Kashyap on Thursday?” Priya Rao, Oct 9, 7:30 pm",
            "before": None,
        },
        {"label": "Emoji", "value": "eyes", "before": None},
    ]
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert fake_slack.content(ESOTERIA).reactions == {
        ("C0ACME", ASKED): [("eyes", VIVEK.member_id)]
    }
