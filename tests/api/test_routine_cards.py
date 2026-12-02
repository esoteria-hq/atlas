"""Routine results and saved routines through the authenticated engine socket."""

import time

import pytest
from fastapi.testclient import TestClient

from tests.api.atlas_goals import make_open_item_check
from tests.api.model_calls import deciding
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_notifications import stalls
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.waits import HANG_GUARD


def test_execution_card_survives_routine_removal(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Three quiet deals, with evidence.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Monday pipeline",
            "instruction": "Review my pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    started = rpc.call("routine.run", {"routine_id": routine["id"]})
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["task"]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert cards[0]["id"] == started["task_id"]
    assert cards[0]["title"] == "Monday pipeline"
    assert cards[0]["task"]["result"] == "Three quiet deals, with evidence."
    rpc.call("routine.delete", {"routine_id": routine["id"]})
    retained = rpc.call("execution.get", {"task_id": started["task_id"]})["card"]
    assert retained["title"] == "Monday pipeline"
    assert retained["task"]["result"] == "Three quiet deals, with evidence."
    assert rpc.call("session.list")["sessions"] == []


def test_an_edit_does_not_overwrite_a_newer_change(rpc: Rpc) -> None:
    import pytest

    from tests.api.rpc import RpcError

    definition = {
        "name": "Monday pipeline",
        "instruction": "Review pipeline",
        "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
    }
    original = rpc.call("routine.save", definition)["routine"]
    rpc.call("routine.set", {"routine_id": original["id"], "enabled": False})
    with pytest.raises(RpcError, match="changed"):
        rpc.call(
            "routine.save",
            {
                **definition,
                "id": original["id"],
                "expected_revision": original["revision"],
                "instruction": "Review pipeline and mail",
            },
        )
    [routine] = rpc.call("routine.list")["routines"]
    assert (routine["instruction"], routine["enabled"]) == ("Review pipeline", False)


def test_execution_answers_are_scoped_to_the_current_question(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.fakes.fake_openai import ToolCall

    fake_openai.reply(
        "Choose sources.",
        ToolCall(
            "AskUserQuestion",
            {
                "questions": [
                    {"question": "Which region?", "options": ["India", "Europe"]},
                    {"question": "Which segment?", "options": ["Enterprise", "Startup"]},
                ]
            },
        ),
    )
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline",
            "instruction": "Review pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] == "waiting":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    asked = rpc.call("task.questions", {"task_id": task_id})
    assert len(asked["questions"]) == 2
    assert asked["question_id"]
    assert (
        rpc.call(
            "task.answer", {"task_id": task_id, "question_id": "old-question", "text": "India"}
        )["accepted"]
        is False
    )
    fake_openai.reply("India enterprise pipeline reviewed.")
    assert rpc.call(
        "task.answer",
        {
            "task_id": task_id,
            "question_id": asked["question_id"],
            "text": "Which region?: India; Which segment?: Enterprise",
        },
    )["accepted"]
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert card["id"] == task_id
    assert card["answers"][0]["question_id"] == asked["question_id"]
    assert card["answers"][0]["questions"][1]["question"] == "Which segment?"
    assert "India" in card["answers"][0]["answer"]
    assert "India" in str(fake_openai.requests[-1]["input"])
    assert (
        rpc.call(
            "task.answer",
            {"task_id": task_id, "question_id": asked["question_id"], "text": "Europe"},
        )["accepted"]
        is False
    )


def wait_for_card(rpc: Rpc, task_id: str, status: str) -> Json:
    """The card once its work is `status` and no report waits on the Coordinator. The deadline
    only catches a hang: a run's few steps take seconds on a machine busy with parallel tests."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] == status and not deciding():
            return card
        assert time.monotonic() < deadline, card
        time.sleep(0.02)


@pytest.mark.parametrize(
    "followup_text",
    [
        "Update Acme's CRM next step and the shared renewal document.",
        "Send Acme the renewal email, and prepare any payment for my review.",
    ],
)
def test_execution_followup_uses_ordinary_work_scope_and_keeps_outbound_and_protected_review(
    fake_openai: FakeOpenAI, rpc: Rpc, followup_text: str
) -> None:
    fake_openai.reply("Acme renewal is next month.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Renewals",
            "instruction": "Review renewals",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for_card(rpc, task_id, "completed")
    fake_openai.reply("Follow-up prepared.")
    followup = rpc.call("execution.ask", {"task_id": task_id, "text": followup_text})
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["followups"] and card["followups"][0]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    prompt = prompt_sent(fake_openai.requests[-1])
    # The user's own conversation: the Chat surface and the main instructions' action policy,
    # with this run's discussion said once; asking about it changes nothing of the routine.
    assert "# Chat" in prompt and "# Running a routine" not in prompt
    assert "Questions about this run don't change the routine." in prompt
    assert "never commit them automatically" not in prompt
    assert followup["task_id"] != task_id
    assert card["id"] == task_id


def test_result_discussion_creates_scoped_followup_without_changing_the_routine(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renewal is next month.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Renewals",
            "instruction": "Review renewals",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for_card(rpc, task_id, "completed")
    fake_openai.reply("Acme is the renewal in that result.")
    followup = rpc.call("execution.ask", {"task_id": task_id, "text": "Which account was that?"})
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["followups"] and card["followups"][0]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert followup["task_id"] != task_id
    assert card["task"]["result"] == "Acme renewal is next month."
    assert card["followups"][0]["result"] == "Acme is the renewal in that result."
    assert rpc.call("session.list")["sessions"] == []
    assert rpc.call("routine.list")["routines"][0]["instruction"] == "Review renewals"
    assert "Acme renewal is next month" in str(fake_openai.requests[-1])


def test_a_stuck_routine_notification_opens_its_card_and_focus_suppresses_others(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    stalls(fake_openai)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Renewals",
            "instruction": "Review renewals",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    card = wait_for_card(rpc, task_id, "waiting")
    notices = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert [(n["execution_id"], n["kind"], n["heading"]) for n in notices] == [
        (task_id, "stuck", card["title"])
    ]
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
    assert rpc.call("notification.ack", {"device_id": "mac", "ids": [notices[0]["id"]]})["accepted"]
    stalls(fake_openai)
    other_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for_card(rpc, other_id, "waiting")
    assert (
        rpc.call("notification.claim", {"device_id": "mac", "viewing_execution_id": other_id})[
            "notifications"
        ]
        == []
    )
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []


def test_four_mondays_then_a_wait_skips_the_sixth_without_backfill(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    from datetime import UTC, datetime, timedelta

    from tests.fakes.fake_openai import Hold

    monday = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
    rpc.call(
        "routine.save",
        {
            "name": "Monday pipeline",
            "instruction": "Review pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    weeks: list[str] = []
    for week in range(4):
        fake_openai.reply(f"Week {week + 1} reviewed.")
        clock.now = monday + timedelta(weeks=week)
        deadline = time.monotonic() + HANG_GUARD
        while True:
            cards = rpc.call("execution.list")["cards"]
            if cards and cards[0]["id"] not in weeks and cards[0]["task"]["status"] == "completed":
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        # Last week's result, untouched for more than three days, has left Home.
        assert [card["id"] for card in cards] == [cards[0]["id"]]
        weeks.append(cards[0]["id"])
    # The fifth Monday's run is still going when the sixth comes.
    going = Hold()
    fake_openai.reply(going, "Week five: India reviewed.")
    clock.now = monday + timedelta(weeks=4)
    going.wait_reached()
    fifth = next(
        t["id"]
        for t in rpc.call("task.list")["tasks"]
        if t["id"] not in weeks and t["status"] == "running"
    )
    clock.now = monday + timedelta(weeks=5)
    deadline = time.monotonic() + HANG_GUARD
    while True:
        current = rpc.call("routine.list")["routines"][0]
        if current["skipped"]:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert current["skipped"][0]["reason"] == "The previous occurrence is still active."
    going.release()
    assert wait_for_card(rpc, fifth, "completed")["task"]["result"] == "Week five: India reviewed."
    runs = {r["id"] for r in rpc.call("trail.list")["records"] if r["id"].startswith("run:")}
    assert runs == {"run:" + each for each in [*weeks, fifth]}


def test_routine_sends_with_standing_authority_from_the_account_its_instruction_names(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    from tests.api.google_accounts import connect_google
    from tests.fakes.fake_openai import ToolCall

    connect_google(rpc, browser, fake_google, "maya@example.com")
    connect_google(rpc, browser, fake_google, "other@example.com")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Monday email",
            "instruction": "Send Priya an email saying Monday at 3 works, from maya@example.com",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "pipeline"}))
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": "maya@example.com",
                "to": ["priya@acme.com"],
                "subject": "Monday",
                "body": "Monday at 3 works.",
            },
        )
    )
    fake_openai.reply("Sent from Maya.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for_card(rpc, task_id, "waiting")
    assert fake_google.sent("maya@example.com") == []
    # The draft reaches Approvals once the Coordinator shows it.
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("approval.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    [review] = rpc.call("approval.list")["cards"]
    assert review["account"] == "maya@example.com"
    fake_openai.reply("Sent from Maya after review.")
    rpc.call("approval.decide", {"approval_id": review["id"], "decision": "approve"})
    wait_for_card(rpc, task_id, "completed")
    assert len(fake_google.sent("maya@example.com")) == 1
    assert fake_google.sent("other@example.com") == []
    assert rpc.call("approval.list")["cards"] == []


def test_result_files_survive_removal_and_ground_discussion_without_cloud_reads(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    import base64

    from tests.api.cloud_computers import name_cloud_computer
    from tests.fakes.fake_openai import ToolCall

    name_cloud_computer()
    fake_cloud_computer.file("work/brief.txt", b"Acme revenue is 42; source: quarterly report.")
    fake_openai.reply(ToolCall("PublishFile", {"path": "work/brief.txt"}))
    fake_openai.reply("The morning brief is ready.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Morning brief",
            "instruction": "Publish a morning brief",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    card = wait_for_card(rpc, task_id, "completed")
    file = card["files"][0]
    rpc.call("routine.delete", {"routine_id": routine["id"]})
    before = len(fake_cloud_computer.requests)
    assert (
        base64.b64decode(rpc.call("artifact.read", {"id": file["id"]})["data"])
        == b"Acme revenue is 42; source: quarterly report."
    )
    fake_openai.reply("The report says 42.")
    rpc.call("execution.ask", {"task_id": task_id, "text": "What revenue did the brief report?"})
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["followups"] and card["followups"][0]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "Acme revenue is 42" in str(fake_openai.requests[-1])
    assert len(fake_cloud_computer.requests) == before


def test_waiting_card_and_question_version_survive_engine_restart(fake_openai: FakeOpenAI) -> None:
    from atlas.api.app import create_app
    from tests.api.rep_client import rep_client
    from tests.fakes.fake_openai import ToolCall

    fake_openai.reply(
        "Which region?",
        ToolCall(
            "AskUserQuestion",
            {"questions": [{"question": "Which region?", "options": ["India", "Europe"]}]},
        ),
    )
    with (
        rep_client(create_app(openai=fake_openai.client(), learn_your_voice=False)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        routine = rpc.call(
            "routine.save",
            {
                "name": "Pipeline",
                "instruction": "Review pipeline",
                "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
            },
        )["routine"]
        # No Next check: a due one would start a Wake-up on the item that takes the question.
        make_open_item_check(routine["id"], check_at=None)
        task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
        wait_for_card(rpc, task_id, "waiting")
        question = rpc.call("task.questions", {"task_id": task_id})
    with (
        rep_client(create_app(openai=fake_openai.client(), learn_your_voice=False)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        assert rpc.call("task.questions", {"task_id": task_id}) == question
        assert rpc.call("execution.list")["cards"][0]["id"] == task_id
        fake_openai.reply("India pipeline reviewed.")
        assert rpc.call(
            "task.answer",
            {"task_id": task_id, "question_id": question["question_id"], "text": "India"},
        )["accepted"]
        card = wait_for_card(rpc, task_id, "completed")
        assert card["answers"][0]["answer"] == "India"
        assert len(rpc.call("execution.list")["cards"]) == 1


def test_existing_routine_card_keeps_its_explicit_origin(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Pipeline reviewed.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline",
            "instruction": "Review pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    task = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    card = wait_for_card(rpc, task, "completed")
    assert card["origin"] == {"kind": "routine", "id": routine["id"]}
    assert card["category"] == "answer"
