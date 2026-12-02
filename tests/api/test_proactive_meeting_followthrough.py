"""Transcript rewrites and scheduled blockers preserve one private outcome and communication."""

import json
import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.proactive.event_messages import FRESH_READ
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_meeting_promises import PARTS, recorded_meeting, wait_write_up
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_write_up_parts_call
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True, "observe_sources": True}


def settled(rpc: Rpc) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while any(task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)


def follow_meeting(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    google: FakeGoogle,
    fake: FakeOpenAI,
    transcriber: FakeMeetingTranscriber,
    clock: MovableClock,
) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    fake.reply("Connected source reviewed quietly.")
    meeting, recording = recorded_meeting(rpc, browser, google, transcriber)
    deadline = time.monotonic() + HANG_GUARD
    while not fake.requests:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    settled(rpc)
    fake.reply("## Outcome\nPrepare pricing and follow renewal acceptance.")
    fake.reply(PARTS, when=is_write_up_parts_call)
    fake.reply(ToolCall("ReadMeetingTranscript", {"recording_id": recording}))
    fake.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "renewal:" + meeting,
                    "text": "Pricing is owed for renewal.",
                    "done_when": "The renewal is accepted.",
                    "next": "Prepare current pricing.",
                    "waiting_on": "user",
                    "check_at": clock().timestamp() + 60,
                    "evidence": (
                        "Validated transcript promise: send the multi-year price in writing."
                    ),
                }
            ),
        )
    )
    fake.reply("Tracked privately; the renewal remains pending.")
    client.put(f"/recordings/{recording}/audio", content=b"audio")
    write_up = wait_write_up(rpc, meeting)["recording"]["write_up"]
    deadline = time.monotonic() + HANG_GUARD
    while len(fake.requests) < 5:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    settled(rpc)
    item = next(
        json.loads(part["output"])["item"]
        for request in reversed(fake.requests)
        for part in reversed(request["input"])
        if part.get("type") == "function_call_output" and '"item"' in part["output"]
    )
    return meeting, recording, item, write_up


def test_rewrite_reuses_promise_identity_and_keeps_a_resolved_outcome_archived(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
    clock: MovableClock,
) -> None:
    meeting, recording, item, first = follow_meeting(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber, clock
    )
    session = rpc.call("session.create")["session_id"]
    perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": item["revision"],
            "resolution": "dropped",
            "evidence": "Rep explicitly dropped this renewal outcome.",
        },
    )
    fake_openai.reply("## Revised outcome\nPrepare the agreed multi-year pricing.")
    fake_openai.reply(
        {**PARTS, "summary": "The agreed multi-year pricing is due."}, when=is_write_up_parts_call
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call({"action": "search", "query": "renewal:" + meeting, "include_closed": True}),
        )
    )
    fake_openai.reply("The already dropped outcome remains archived; no new obligation.")
    rewrite = rpc.call("write_up.rewrite", {"recording_id": recording})
    deadline = time.monotonic() + HANG_GUARD
    while True:
        current = rpc.call("meeting.get", {"meeting_id": meeting})
        parts = current["recording"]["write_up"]
        if parts and parts["write_up_id"] == rewrite["document_id"]:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    while not any(
        rewrite["document_id"] in str(request["input"])
        and "meeting.write_up.ready" in str(request["input"])
        for request in fake_openai.requests
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    settled(rpc)

    def promises(write_up_id: str) -> list[tuple[str, str]]:
        for request in fake_openai.requests:
            for message in request["input"]:
                content = message.get("content", "")
                if FRESH_READ in content:
                    snapshot = json.loads(content.split("\n", 2)[2])
                    if snapshot.get("write_up_id") == write_up_id:
                        return [
                            (promise["task"], promise["quote"])
                            for promise in snapshot["validated_parts"]["promises"]
                        ]
        raise AssertionError("The current write-up evidence was not read by Atlas.")

    assert promises(parts["write_up_id"]) == promises(first["write_up_id"])
    state = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})
    assert state["item"]["status"] == "dropped"
    assert state["item"]["revision"] == 2
    assert len(state["history"]) == 2
    assert perform(fake_openai, rpc, session, {"action": "search"})["total"] == 0


def test_scheduled_meeting_followthrough_asks_and_delivers_on_the_same_card(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
    clock: MovableClock,
) -> None:
    _, recording, item, _ = follow_meeting(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber, clock
    )
    fake_openai.reply(ToolCall("ReadMeetingTranscript", {"recording_id": recording}))
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "heading": "Send the pricing draft?",
                "questions": [
                    {
                        "question": "The pricing draft is prepared. "
                        "Which term should I quote for the renewal?",
                        "options": ["Three years", "One year"],
                    }
                ],
            },
        )
    )
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = [
            card
            for card in rpc.call("execution.list")["cards"]
            if card["origin"]["kind"] == "check"
        ]
        if cards and cards[0]["task"]["status"] == "waiting":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert len(cards) == 1
    question = rpc.call("task.questions", {"task_id": cards[0]["id"]})
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Renewal pricing ready",
                "text": "The three-year pricing proposal is ready to review.",
                "category": "grow",
                "reason": "The proposal can advance this supported renewal opportunity.",
                "intent": "prepared_action",
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {"task_id": cards[0]["id"], "question_id": question["question_id"], "text": "Three years"},
    )["accepted"]
    settled(rpc)
    result = rpc.call("execution.get", {"task_id": cards[0]["id"]})["card"]
    assert result["task"]["status"] == "completed"
    assert "three-year pricing proposal" in result["communication"]
    assert result["category"] == "grow"
    assert (
        len(
            [
                card
                for card in rpc.call("execution.list")["cards"]
                if card["origin"]["kind"] == "check"
            ]
        )
        == 1
    )
    assert rpc.call("session.list")["sessions"] == []


def test_a_check_rereads_its_meeting_and_leaves_the_user_s_own_job_to_them(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
    clock: MovableClock,
) -> None:
    # Live 2026-10-24: a check on the user's own promise from a call tried the work itself, was
    # refused its own meeting, and brought a Paused card with Try again.
    _, recording, item, _ = follow_meeting(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber, clock
    )
    assert item["waiting_on"] == "user"
    asked = len(fake_openai.requests)
    fake_openai.reply(ToolCall("ReadMeetingTranscript", {"recording_id": recording}))
    fake_openai.reply("Not done yet and not due; nothing to say.")
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < asked + 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    settled(rpc)
    check = fake_openai.requests[asked]
    assert item["id"] in str(check["input"])
    assert "never do it yourself" in str(check)
    read = next(
        json.loads(part["output"])
        for part in fake_openai.requests[asked + 1]["input"]
        if part.get("type") == "function_call_output"
    )
    assert "error" not in read and read["recording_id"] == recording
    assert [
        card for card in rpc.call("execution.list")["cards"] if card["origin"]["kind"] == "check"
    ] == []
