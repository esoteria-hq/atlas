"""A draft through an app the user hasn't connected puts up that app's Connect card itself, as Grok
Bot's InstallPlugin emits its own connect card (~/code/atlas-studies/grokbot/skills/managed/
add-connector/SKILL.md:18,24): the chat waits on it like any Connect card, and Not now carries the
same work on (A34: an email asked for with no mailbox got a prose offer instead). When the user
named no app and several this server offers fit, no card goes up: Atlas asks which first, as Grok
Bot does "only when the user named no service and several plugins fit (Gmail or Outlook, ...)"
(SKILL.md:18)."""

import pytest

from atlas.integrations.providers import Provider
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import tool_output
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

EMAIL = {
    "platform": "email",
    "to": ["priya@acme.com"],
    "subject": "Security review",
    "body": "Hi Priya, can we hold Thursday at 2 for the security review?",
}
SLACK = {"platform": "slack", "channel": "#deals", "body": "Acme signed the pilot."}


def _cards(events: list[Json]) -> list[Json]:
    return [event["payload"]["card"] for event in events if event["type"] == "connect.card"]


def _draft(rpc: Rpc, fake_openai: FakeOpenAI, draft: Json, asked: str) -> tuple[str, list[Json]]:
    """A chat where the user asks `asked` and the model drafts `draft`: its session and events."""
    fake_openai.reply(ToolCall("DraftExternalMessage", draft, call_id="draft"))
    fake_openai.reply("Over to you.")
    session = rpc.call("session.create")["session_id"]
    return session, rpc.submit(session, asked)


def _asks_with_its_card(
    rpc: Rpc, fake_openai: FakeOpenAI, draft: Json, connector: str, asked: str
) -> None:
    session, events = _draft(rpc, fake_openai, draft, asked)

    [card] = _cards(events)
    assert (card["connector"], card["tool_call_id"], card["state"]) == (
        connector,
        "draft",
        "waiting",
    )
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")
    # The card is the ask: Not now carries the same work on.
    fake_openai.reply("I'll keep the draft here for you to paste.")
    rpc.call("connect_card.not_now", {"card_id": card["id"]})
    rpc.events_until_complete(session_id=session)
    [resumed] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (resumed["id"], resumed["status"]) == (waiting["id"], "completed")


def test_a_slack_message_with_no_workspace_asks_with_slacks_connect_card(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _asks_with_its_card(rpc, fake_openai, SLACK, "slack", "Write that up and send it.")


def test_an_email_with_no_mailbox_where_google_and_microsoft_fit_asks_which_first(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, events = _draft(rpc, fake_openai, EMAIL, "Write a follow-up email to Priya.")

    assert _cards(events) == []
    asked = tool_output(fake_openai, "draft")
    assert asked["connect_card"] is None
    assert [(each["connector"], each["product"]) for each in asked["options"]] == [
        ("google", "Gmail"),
        ("microsoft", "Outlook"),
    ]
    assert "question widget" in asked["next"]
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"


def test_an_email_the_user_asked_for_in_outlook_asks_with_microsofts_connect_card(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _asks_with_its_card(
        rpc, fake_openai, EMAIL, "microsoft", "Draft a follow-up to Priya in Outlook."
    )


class TestWhereOnlyGoogleIsOffered:
    @pytest.fixture
    def fake_providers(self, fake_providers: dict[str, Provider]) -> dict[str, Provider]:
        return {name: each for name, each in fake_providers.items() if name != "microsoft"}

    def test_an_email_with_no_mailbox_asks_with_googles_connect_card(
        self, rpc: Rpc, fake_openai: FakeOpenAI
    ) -> None:
        _asks_with_its_card(rpc, fake_openai, EMAIL, "google", "Write a follow-up email to Priya.")
