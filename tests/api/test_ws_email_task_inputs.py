"""A file the rep gave with the answer to a card's question goes in an email from that card's
discussion, as `ReadMessageFile` reads it there; another chat can't attach it."""

import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.linear import linear_app
from atlas.integrations.providers import Provider, Providers
from tests.api.google_accounts import connect_google
from tests.api.open_item_cards import an_open_item
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post, upload_pricing
from tests.api.test_ws_linear import Linear
from tests.api.test_ws_linear import linear as linear
from tests.api.tool_runs import tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
PRICING = b"Pilot pricing: 12 seats at USD 100 per month."
EMAIL = {"to": ["sam@acme.com"], "subject": "Pilot pricing", "body": "Here it is, Sam."}


@pytest.fixture
def client(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, linear: Linear
) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(linear.answer))
    providers = Providers(fake_google.provider(), Provider(linear_app("client", "secret"), http))
    app = create_app(
        openai=fake_openai.client(),
        providers=providers,
        learn_your_voice=False,
    )
    with rep_client(app) as client:
        yield client


def until(found: Any, what: str) -> Any:
    """`found()` once it is truthy, within a few seconds."""
    deadline = time.monotonic() + HANG_GUARD
    while not (answer := found()):
        assert time.monotonic() < deadline, what
        time.sleep(0.02)
    return answer


def answered_with_a_file(rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI) -> tuple[str, str]:
    """A card Atlas made itself from a Linear event asks for the pricing file, and the rep answers
    with it; the card's task and the file's id."""
    ambient(rpc, browser)
    item = an_open_item()
    question = {
        "question": "Can you provide the pilot pricing file?",
        "options": ["Upload pricing", "Use another source"],
    }
    fake_openai.reply(
        ToolCall("AskUserQuestion", {"open_item": an_open_item(), "questions": [question]})
    )
    assert post(browser, body()).status_code == 200
    [card] = until(
        lambda: [
            c for c in rpc.call("execution.list")["cards"] if c["task"]["status"] == "waiting"
        ],
        "the card asks",
    )
    task = card["task"]
    asked = rpc.call("task.questions", {"task_id": task["id"]})
    pricing = upload_pricing(rpc, task, asked, PRICING)["file_id"]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot pricing received",
                "text": "The pilot pricing file is in.",
                "category": "grow",
                "reason": "The pilot proposal needs the supplied pricing.",
                "open_item": item,
            },
        )
    )
    answer = {
        "task_id": task["id"],
        "question_id": asked["question_id"],
        "text": "Here it is.",
        "file_ids": [pricing],
    }
    assert rpc.call("task.answer", answer)["accepted"]
    until(
        lambda: (
            rpc.call("execution.get", {"task_id": task["id"]})["card"]["task"]["status"]
            == "completed"
        ),
        "the card finishes",
    )
    return task["id"], pricing


def test_a_file_given_with_an_answer_goes_out_from_the_cards_discussion(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT)
    task_id, pricing = answered_with_a_file(rpc, browser, fake_openai)
    email = {**EMAIL, "attachments": [{"message_file_id": pricing}]}
    fake_openai.reply(ToolCall("email_send", email))
    fake_openai.reply("It's waiting for your Send.")

    rpc.call("execution.ask", {"task_id": task_id, "text": "Email the pricing file to Sam."})

    [card] = until(lambda: rpc.call("approval.list")["cards"], "the Send card")
    assert card["email"]["attached"] == [
        {"name": "pricing.txt", "size": len(PRICING), "source": "message_file"}
    ]
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    [sent] = until(lambda: fake_google.sent(ACCOUNT), "the email goes")
    assert [
        (part.get_filename(), part.get_payload(decode=True))
        for part in sent.message.iter_attachments()
    ] == [("pricing.txt", PRICING)]


def test_a_file_given_with_an_answer_is_refused_in_another_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT)
    _, pricing = answered_with_a_file(rpc, browser, fake_openai)
    fake_openai.reply(
        ToolCall(
            "email_send", {**EMAIL, "attachments": [{"message_file_id": pricing}]}, call_id="send"
        )
    )
    fake_openai.reply("Atlas can't attach that here.")

    rpc.submit(rpc.call("session.create")["session_id"], "Email the pricing file to Sam.")

    said = tool_output(fake_openai, "send")["error"]
    assert said.startswith(f"No file '{pricing}' was sent in this chat")
    assert rpc.call("approval.list")["cards"] == []
    assert fake_google.sent(ACCOUNT) == []
