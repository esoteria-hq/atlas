"""What Atlas is thinking about before its next step reaches the app as a short line: the headings
of the reasoning summaries OpenAI streams, in the user's words (live 2026-10-21 a step line read
"Working out the next step." through minutes of thinking)."""

import pytest

from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Reasoning

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_the_heading_of_each_thought_reaches_the_app_and_one_naming_a_tool_does_not(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    thinking = Reasoning(
        "enc-1",
        summary=(
            "**Checking when Acme renews**\n\nThe contract date decides what to draft next.",
            "**Calling tool_describe**\n\nLoad exact parameters before the call.",
        ),
    )
    fake_openai.reply(thinking, "Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "When does Acme renew?")

    thoughts = [event["payload"] for event in events if event["type"] == "reasoning.thought"]
    assert [thought["text"] for thought in thoughts] == ["Checking when Acme renews"]
    assert fake_openai.requests[0]["reasoning"] == {"effort": "high", "summary": "auto"}
    assert events[-1]["payload"]["text"] == "Acme renews in March."


def test_a_thought_is_shown_but_never_sent_back_to_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        Reasoning("enc-1", summary=("**Checking when Acme renews**\n\nThe contract decides.",)),
        "Acme renews in March.",
    )
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "When does Acme renew?")

    rpc.submit(session_id, "And Globex?")

    [resent] = [item for item in fake_openai.requests[-1]["input"] if item["type"] == "reasoning"]
    assert resent["encrypted_content"] == "enc-1"
    assert resent["summary"] == []


def test_when_openai_refuses_summaries_the_run_goes_on_without_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # OpenAI gives reasoning summaries only to a verified organization.
    fake_openai.fail(
        400,
        "unsupported_value",
        "Your organization must be verified to generate reasoning summaries.",
        when=lambda body: body["reasoning"].get("summary") == "auto",
    )
    fake_openai.reply("Acme renews in March.")
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]

    first = rpc.submit(session_id, "When does Acme renew?")
    later = rpc.submit(session_id, "And Globex?")

    assert first[-1]["payload"]["text"] == "Acme renews in March."
    assert later[-1]["payload"]["text"] == "Globex is stalled."
    asked = [request["reasoning"] for request in fake_openai.requests]
    assert asked == [{"effort": "high", "summary": "auto"}, {"effort": "high"}, {"effort": "high"}]
