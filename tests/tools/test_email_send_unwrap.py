"""Drafted email cards unwrap hard-wrapped bodies so card preview and sent email match."""

from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_proposed_email_card_unwraps_hard_wrapped_body_to_match_sent_email(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com", name="Rowan Holland")
    wrapped = (
        "Hi Priya,\n\n"
        "We finished reviewing the revised security questionnaire with our legal\n"
        "team and signed off on the redlines.\n\n"
        "Best,\n"
        "Rowan"
    )
    fake_openai.reply(
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "to": ["priya@acme.com"],
                "subject": "Security review",
                "body": wrapped,
            },
            call_id="call-1",
        )
    )
    fake_openai.reply("Drafted for your review.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Draft an email to Priya")

    [card] = rpc.call("approval.list")["cards"]
    assert card["body"]["email"]["body"] == (
        "Hi Priya,\n\n"
        "We finished reviewing the revised security questionnaire with our legal "
        "team and signed off on the redlines.\n\n"
        "Best,\n"
        "Rowan"
    )
