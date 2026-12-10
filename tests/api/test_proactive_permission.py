"""Work Atlas starts itself waits for the user's click on every external effect it prepares."""

import asyncio
import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.tavily import KEY_NAME
from atlas.tools.tool_context import RunContext
from tests.api.google_accounts import connect_google
from tests.api.review_assertions import assert_prepared_reviews
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.tool_runs import tool_output
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.waits import HANG_GUARD, until


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_a_connection_review_cannot_send_sales_email_without_the_reps_click(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
            call_id="send",
        )
    )
    fake_openai.reply("Prepared the follow-up for review.")
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("approval.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [card] = rpc.call("approval.list")["cards"]
    assert card["kind"] == "email.send"
    assert fake_google.sent(mailbox) == []


def test_a_connection_reviews_send_goes_once_on_the_reps_click_inside_its_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
            call_id="send",
        )
    )
    fake_openai.reply("Prepared the follow-up for review.")
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["reviews"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [draft] = rpc.call("approval.list")["cards"]
    assert cards[0]["origin"]["kind"] == "connection"
    assert_prepared_reviews(cards[0]["reviews"], [draft])
    assert fake_google.sent(mailbox) == []
    fake_openai.reply("Sent the pricing follow-up.")
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    with pytest.raises(RpcError):
        rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_google.sent(mailbox)) < 1:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = rpc.call("execution.get", {"task_id": cards[0]["id"]})["card"]
    assert [review["id"] for review in card["reviews"]] == [draft["id"]]
    assert len(fake_google.sent(mailbox)) == 1


def test_a_connection_review_cannot_save_a_mailbox_draft(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "SaveEmailDraft",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
            call_id="draft",
        )
    )
    fake_openai.reply("Prepared nothing in your mailbox.")
    connect_google(rpc, browser, fake_google, mailbox)

    def draft_result() -> Json | None:
        try:
            return tool_output(fake_openai, "draft")
        except StopIteration:
            return None

    output = until(draft_result)
    assert "error" in output, output
    assert fake_google.drafts(mailbox) == []
    assert fake_google.sent(mailbox) == []


def _non_chat_draft_tasks(database: Any, now: float) -> tuple[tuple[Any, ...], Any]:
    from atlas.store import sessions, tasks
    from atlas.store.sessions import DisplayMetadata, Message

    sessions.create_session(database, "chat-sess", source="chat", model="", now=now)
    user_msg = sessions.add_message(database, "chat-sess", Message("user", "Draft it"), now=now)
    chat_task = tasks.begin(
        database,
        session_id="chat-sess",
        message_id=user_msg,
        instruction="Draft it",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=now,
    )
    child_task = tasks.begin(
        database,
        session_id="chat-sess",
        message_id=user_msg,
        instruction="Draft it",
        trigger="job",
        toolset="child",
        owner="test",
        parent_id=chat_task.id,
        subagent_type="executor",
        now=now,
    )
    sessions.create_session(database, "routine-sess", source="job", model="", now=now)
    routine_msg = sessions.add_message(database, "routine-sess", Message("user", "Run"), now=now)
    routine_task = tasks.begin(
        database,
        session_id="routine-sess",
        message_id=routine_msg,
        instruction="Run",
        trigger="job",
        toolset="routine",
        subagent_type="routineRun",
        owner="test",
        now=now,
    )
    sessions.create_session(database, "wake-sess", source="event", model="", now=now)
    wake_msg = sessions.add_message(database, "wake-sess", Message("user", "Mail arrived"), now=now)
    wake_task = tasks.begin(
        database,
        session_id="wake-sess",
        message_id=wake_msg,
        instruction="Mail arrived",
        trigger="event",
        toolset="wake_up",
        owner="test",
        now=now,
    )
    atlas_msg = sessions.add_message(
        database,
        "chat-sess",
        Message("user", "Follow up", display_metadata=DisplayMetadata(from_atlas=True)),
        now=now + 1,
    )
    atlas_chat_task = tasks.begin(
        database,
        session_id="chat-sess",
        message_id=atlas_msg,
        instruction="Follow up",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=now + 1,
    )
    return (routine_task, wake_task, atlas_chat_task), child_task


def _save_draft_as(database: Any, task: Any, args: Json) -> Json:
    from atlas.memory.store import MemoryStore
    from atlas.tools.email_send import email_save_draft
    from atlas.tools.registry import ToolContext

    context = ToolContext(
        session_id=task.session_id,
        memory=MemoryStore(),
        database=database,
        run_state=RunContext(trigger=task.trigger, tool_call_id="call-test", task=task),
    )
    return json.loads(asyncio.run(email_save_draft(args, context)))


def test_email_save_draft_refuses_background_and_subagent_runs_at_runtime(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    from atlas.store.db import connect

    mailbox = "user@acme.com"
    connect_google(rpc, browser, fake_google, mailbox)
    database = connect()
    background_tasks, child_task = _non_chat_draft_tasks(database, 1_800_000_000.0)
    args = {
        "account": mailbox,
        "to": ["priya@acme.com"],
        "subject": "Pricing",
        "body": "Here is the pricing we discussed.",
    }
    for task in background_tasks:
        result = _save_draft_as(database, task, args)
        assert "error" in result, (task, result)
        assert "DraftExternalMessage" in result["error"], (task, result)
        assert "SendEmail" not in result["error"], (task, result)
    child_result = _save_draft_as(database, child_task, args)
    assert "error" in child_result, child_result
    assert "subagents cannot save mailbox drafts" in child_result["error"], child_result
    assert "parent run" in child_result["error"], child_result
    assert "SendEmail" not in child_result["error"], child_result
    assert "DraftExternalMessage" not in child_result["error"], child_result
    assert fake_google.drafts(mailbox) == []


def test_a_connection_review_reads_a_web_page_without_asking_the_user(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_tavily: FakeTavily,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    fake_tavily.page("https://acme.com/pricing", "Team: $40 a seat")
    fake_openai.reply(
        ToolCall("WebFetch", {"urls": ["https://acme.com/pricing"]}, call_id="pricing")
    )
    fake_openai.reply("Read the current pricing page privately.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")

    def pricing_read() -> Json | None:
        try:
            return tool_output(fake_openai, "pricing")
        except StopIteration:
            return None

    output = until(pricing_read)
    assert any(r.path == "/extract" for r in fake_tavily.requests)
    [page] = output["pages"]
    assert page["url"] == "https://acme.com/pricing"
    assert page["text"] == "Team: $40 a seat"
    assert rpc.call("approval.list")["cards"] == []
