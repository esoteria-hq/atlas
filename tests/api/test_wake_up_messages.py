"""A wake-up starts with Atlas's own notice of the change, never a message or direction from the
user; the fresh read follows it, and a routine that owns the change hears it in Atlas's words."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import sessions, task_directions, tasks
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from tests.api.event_routine_cases import event_routine, warm
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_slack_events import deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD

THREAD = "C0DEAL:1791558000.000100"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def user_messages(request: dict[str, Any]) -> list[str]:
    return [str(item["content"]) for item in conversation(request) if item.get("role") == "user"]


def test_a_wake_up_starts_with_atlass_notice_then_the_fresh_read_and_takes_no_direction(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    account = warm(rpc, browser, fake_slack, fake_openai, clock)

    notice, fresh, *_ = user_messages(fake_openai.requests[1])
    heading, what_changed = notice.split("\n")[:2]
    assert "Not a message from the user" in heading
    for part in ["slack.thread", "rep@acme.com", account, THREAD, "Warmup", "Asia/Kolkata"]:
        assert part in what_changed
    assert "read again just before you start" in notice
    assert "Not a message from the user" in fresh.split("\n")[0]
    assert "The current PO is approved." in fresh and "replaces the preview" in fresh
    assert "Coverage:" in fresh

    with connect() as database:
        for task in rpc.call("task.list")["tasks"]:
            found = tasks.find(database, task["id"])
            assert found is not None and task_directions.rep_instructions(database, found) == []
        # Until its run writes one, the card names the change, which a stuck card would keep.
        headings = database.execute(
            "SELECT title FROM execution_cards WHERE origin_kind='event'"
        ).fetchall()
        assert {heading for (heading,) in headings} == {"A Slack conversation moved"}
        # Public LinkedIn reads need a routine's accepted targets, which a wake-up never has.
        for (session_id,) in database.execute(
            "SELECT t.session_id FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
            "WHERE c.origin_kind='event'"
        ):
            pinned = frozen_tools(database, session_id) + frozen_tool_catalog(database, session_id)
            assert pinned and not [t for t in pinned if t["name"].startswith("linkedin_")]


def test_a_routine_hears_the_change_it_owns_as_atlass_notice_without_rules_to_ask(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    event_routine(rpc, account, "Invoice")
    fake_openai.reply("Nothing to hand off yet.")
    assert deliver(browser, clock, payload()).status_code == 202
    wait_calls(rpc, fake_openai, 3)

    first, *later = user_messages(fake_openai.requests[2])
    # The routine is read once, in the instructions; its run's first message says what changed.
    assert "Prepare only Invoice" in prompt_sent(fake_openai.requests[2])
    assert "Prepare only Invoice" not in first
    change = first[first.index("[A change this routine watches") :]
    assert "not a message from the user" in change.split("\n")[0].lower()
    assert "slack.thread" in change and THREAD in change and "Ev1" in change
    assert "AskUserQuestion" not in first
    assert any("Fresh read by Atlas" in m and "The current PO is approved." in m for m in later)


def test_a_job_waiting_for_the_users_choice_stores_only_its_label_and_the_choice_names_the_change(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    event_routine(rpc, account, "Invoice")
    event_routine(rpc, account, "Discount")
    assert deliver(browser, clock, payload()).status_code == 202
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("execution.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = rpc.call("execution.list")["cards"][0]
    with connect() as database:
        waiting = tasks.find(database, card["task"]["id"])
        assert waiting is not None
        [label] = [
            message.content
            for message in sessions.active_messages(database, waiting.session_id)
            if message.role == "user"
        ]
        assert task_directions.rep_instructions(database, waiting) == []
    assert "choose" in label.lower() and THREAD not in label
    assert len(fake_openai.requests) == 2

    pending = rpc.call("task.questions", {"task_id": card["task"]["id"]})
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Invoice ready",
                "text": "The accepted invoice handoff is ready.",
                "category": "grow",
                "reason": "Advances the customer purchase.",
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {"task_id": card["task"]["id"], "question_id": pending["question_id"], "text": "Invoice"},
    )["accepted"]
    wait_calls(rpc, fake_openai, 3)
    first = user_messages(fake_openai.requests[-1])[0]
    change = first[first.index("[A change this routine watches") :]
    assert "slack.thread" in change and THREAD in change and "AskUserQuestion" not in first
