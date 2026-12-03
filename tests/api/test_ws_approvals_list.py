"""Previously saved approval cards remain inspectable and decidable after the policy change."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store import approvals, db
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI

ACCOUNT = "rowan@example.com"


@pytest.fixture
def historical_card(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> str:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Historical conversation.")
    rpc.submit(session, "Hello")
    with closing(db.connect()) as database:
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="old-call",
            connection_id=connection,
            account=ACCOUNT,
            kind="email.send",
            payload={
                "to": ["priya@acme.com"],
                # The user copied in on their own email: the key still names Priya alone.
                "cc": [ACCOUNT],
                "bcc": [],
                "subject": "Contract",
                "body": "Thursday works.",
                "attachments": [],
            },
            summary="Email to priya@acme.com: Contract",
            now=1791558000,
        )
    return card.id


def test_saved_card_can_be_listed_and_dismissed(rpc: Rpc, historical_card: str) -> None:
    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == historical_card
    # The key names who it reaches; what is said to approve it stays the yes word.
    assert (card["yes_word"], card["yes_key"]) == ("Send", "Send to priya@acme.com")
    answer = rpc.call("approval.decide", {"approval_id": historical_card, "decision": "dismiss"})
    assert answer["card"]["status"] == "dismissed"
    assert rpc.call("approval.list")["cards"] == []
    with pytest.raises(RpcError):
        rpc.call("approval.decide", {"approval_id": historical_card, "decision": "approve"})


def test_saved_card_can_be_executed_once_with_the_reps_edits(
    rpc: Rpc, historical_card: str, fake_google: FakeGoogle
) -> None:
    answer = rpc.call(
        "approval.decide",
        {
            "approval_id": historical_card,
            "decision": "approve",
            "edits": {"body": "Signed.", "to": ["legal@acme.com"]},
        },
    )
    assert answer["card"]["status"] == "sending"
    # The key the card comes back with names the people the edit sends to, not the draft's.
    assert answer["card"]["yes_key"] == "Send to legal@acme.com"
    while True:
        event = rpc.event()
        if event["type"] == "approval.update" and event["payload"]["card"]["status"] == "sent":
            break
    with pytest.raises(RpcError):
        rpc.call("approval.decide", {"approval_id": historical_card, "decision": "approve"})
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["To"] == "legal@acme.com"
    assert sent.body() == "Signed.\n"


def test_saved_card_cannot_change_its_account(rpc: Rpc, historical_card: str) -> None:
    with pytest.raises(RpcError):
        rpc.call(
            "approval.decide",
            {
                "approval_id": historical_card,
                "decision": "approve",
                "edits": {"account": "other@example.com"},
            },
        )
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"
