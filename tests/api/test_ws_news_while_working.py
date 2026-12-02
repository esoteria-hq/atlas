"""What the user does while Atlas works reaches its next step once, written into the
conversation (docs/adr/2026-10-22-the-conversation-is-written-once.md): engine-owned atlas_news
on the newest tool result, never in the app's voice and never a note rebuilt on every call."""

import json
import time

from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.waits import HANG_GUARD


def test_a_card_the_user_decides_while_atlas_works_reaches_its_next_step_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    mailbox = "rep@acme.com"
    connect_google(rpc, browser, fake_google, mailbox)
    send = {"account": mailbox, "to": ["priya@acme.com"], "subject": "Pricing", "body": "Hi."}
    working = Hold()
    fake_openai.reply(ToolCall("email_send", send, call_id="send"))
    fake_openai.reply(working, ToolCall("SearchPastChats", {"query": "Priya"}, call_id="look"))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Pricing"}, call_id="again"))
    fake_openai.reply("Looked Priya up; the email was dismissed.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Email Priya, then look her up"})
    working.wait_reached()
    [card] = rpc.call("approval.list")["cards"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    working.release()
    rpc.events_until_complete(session_id=session)

    def prompt_sent(request: Json) -> list[str]:
        sent: list[Json] = request["input"]
        return [
            line
            for item in sent
            if item["type"] == "function_call_output"
            for line in json.loads(item["output"]).get("atlas_news", [])
            if line.startswith("[Cards decided since the user's last message: ")
        ]

    after_it, last = fake_openai.requests[-2:]
    [line] = prompt_sent(after_it)
    assert line.startswith("[Cards decided since the user's last message: ")
    assert f"card {card['id']}" in line and "dismissed by the user" in line
    assert not any("dismissed by the user" in str(i) for i in after_it["input"] if i.get("role"))
    assert prompt_sent(last) == [line]
    assert last["input"][: len(after_it["input"])] == after_it["input"]


def test_a_subagent_that_finishes_while_its_parent_works_reaches_the_next_step_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    def delegated(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    working = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Analyze renewal terms",
            },
        )
    )
    fake_openai.reply(working, ToolCall("SearchPastChats", {"query": "Acme"}, call_id="look"))
    fake_openai.reply("Renewal is annual.", when=delegated)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Globex"}, call_id="again"))
    fake_openai.reply("Acme renews yearly, the helper found.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Have a helper read Acme's terms"})
    working.wait_reached()
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        task["parent_id"] and task["status"] == "completed"
        for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)

    working.release()
    rpc.events_until_complete(session_id=session)

    parents = [body for body in fake_openai.requests if not delegated(body)]
    news = [
        line
        for item in parents[2]["input"]
        if item["type"] == "function_call_output"
        for line in json.loads(item["output"]).get("atlas_news", [])
        if line.startswith("[Subagent ")
    ]
    assert len(news) == 1 and "completed after 0 seconds of work: Renewal is annual." in news[0]
    assert str(parents[-1]["input"]).count("Renewal is annual.") == 1
