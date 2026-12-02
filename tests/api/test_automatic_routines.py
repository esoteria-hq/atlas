"""Atlas-created routines through authenticated execution and lifecycle controls: from the user's
chat, Compose and Atlas's own runs alike, with the `routine` tool and its goal."""

import time
from contextlib import closing
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atlas.store import routine_recovery, tasks
from atlas.store.db import connect
from tests.api.atlas_goals import make_open_item_check
from tests.api.model_calls import deciding
from tests.api.routine_tool_calls import READ_THE_SKILL, creates
from tests.api.rpc import Json, Rpc
from tests.api.test_routine_tool import results
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.waits import HANG_GUARD


def follow_up(clock: MovableClock, **more: object) -> dict[str, object]:
    """Atlas's own follow-up of invoice 123, as the `routine` tool takes it."""
    return {
        "name": "Invoice reminder",
        "prompt": "Remind me about invoice 123",
        "goal": "invoice:123",
        "at": (clock() + timedelta(days=1)).replace(tzinfo=None).isoformat(timespec="minutes"),
        **more,
    }


def waiting_to_retry(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, routine_id: str
) -> str:
    """Run the routine and have its read fail for a passing reason, as the engine's own source
    reads do (`routine_recovery.defer`): the run waits, quietly, to try again later."""
    hold = Hold()
    fake_openai.reply(hold, "The billing app didn't answer.")
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    hold.wait_reached()
    try:
        with closing(connect()) as database:
            task = tasks.find(database, task_id)
            assert task is not None
            assert routine_recovery.defer(database, task, "Read unavailable", clock().timestamp())
    finally:
        hold.release()
    assert settled(rpc, task_id)["status"] == "waiting"
    return task_id


def settled(rpc: Rpc, task_id: str) -> dict[str, object]:
    """Wait for a public terminal task state within the scenario's explicit budget."""
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = next(
            t for t in rpc.call("task.list", {"task_id": task_id})["tasks"] if t["id"] == task_id
        )
        if task["status"] in {"completed", "failed", "stopped", "waiting"} and not deciding():
            return task
        time.sleep(0.01)
    raise AssertionError("Task did not settle")


def test_atlas_saves_a_goal_bounded_routine_without_confirmation(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply("Seller A costs 100 EUR. The verified sale starts tomorrow.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Help me buy this laptop at a good price.")
    creates(
        fake_openai,
        follow_up(
            clock,
            name="Laptop sale",
            prompt="Compare fresh delivered prices for the laptop",
            goal="The verified seller promotion for laptop model A starts tomorrow",
        ),
    )
    fake_openai.reply("I saved tomorrow's price check.")
    rpc.submit(session, "Keep researching this purchase and check again when the sale starts.")
    routines = rpc.call("routine.list")["routines"]
    assert len(routines) == 1
    assert routines[0]["automation"]["subject"] == (
        "The verified seller promotion for laptop model A starts tomorrow"
    )
    assert routines[0]["automation"]["origins"][0]["request"].startswith("Keep researching")
    assert [r["id"] for r in rpc.call("routine.cards", {"session_id": session})["routines"]] == [
        routines[0]["id"]
    ]
    assert rpc.call("execution.list")["cards"] == []


def test_stop_cancels_future_work_saved_by_the_running_task(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    hold = Hold()
    creates(fake_openai, follow_up(clock))
    fake_openai.reply(hold, "Reminder saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.call(
        "prompt.submit",
        {"session_id": session, "text": "Handle invoice 123 and remind me tomorrow."},
    )
    hold.wait_reached()
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    try:
        assert rpc.call("task.stop", {"task_id": task["id"]})["accepted"]
        routine = rpc.call("routine.list")["routines"][0]
        assert routine["enabled"] is False
        assert routine["automation"]["state"] == "stopped"
    finally:
        hold.release()


def test_a_routine_survives_deleting_its_originating_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Remind me about invoice 123 tomorrow.")
    saved = rpc.call("routine.list")["routines"][0]
    rpc.call("session.delete", {"session_id": session})
    retained = rpc.call("routine.list")["routines"][0]
    assert retained["id"] == saved["id"]
    assert retained["enabled"] is True
    assert "invoice 123" in retained["automation"]["origins"][0]["request"]


@pytest.mark.parametrize("origin", ["compose", "check", "event"])
def test_scheduling_is_available_from_every_root_execution(
    origin: str, fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    if origin == "compose":
        rpc.call(
            "compose.submit",
            {
                "instruction": "Handle invoice 123 and remind me tomorrow",
                "screen": {"app": "Mail", "title": "Invoice 123"},
            },
        )
        rpc.events_until_complete()
    else:
        parent = rpc.call(
            "routine.save",
            {
                "name": "Invoices",
                "instruction": "Find invoice commitments and arrange relevant reminders",
                "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
            },
        )["routine"]
        make_open_item_check(parent["id"])
        method = "event.ingest" if origin == "event" else "routine.run"
        params = {"routine_id": parent["id"]}
        if origin == "event":
            params.update({"event_id": "invoice-arrived", "payload": {"invoice": "123"}})
        started = rpc.call(method, params)
        assert settled(rpc, started["task_id"])["status"] == "completed"
    derived = [r for r in rpc.call("routine.list")["routines"] if r["automation"]]
    assert len(derived) == 1
    assert (
        derived[0]["automation"]["origins"][0]["trigger"]
        == {"compose": "compose", "check": "job", "event": "event"}[origin]
    )


def test_an_owned_occurrence_can_move_its_inferred_next_check(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(
        fake_openai,
        follow_up(
            clock,
            prompt="Remind me about invoice 123\nFinished when: Invoice resolved",
            ends_at=(clock() + timedelta(days=3))
            .replace(tzinfo=None)
            .isoformat(timespec="minutes"),
        ),
    )
    fake_openai.reply("I saved a check.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Resolve invoice 123 and check back when useful.")
    saved = rpc.call("routine.list")["routines"][0]
    later = (clock() + timedelta(days=2)).replace(tzinfo=None).isoformat(timespec="minutes")
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "update", "id": saved["id"], "at": later})
    )
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("Nothing useful changed.")
    task_id = rpc.call("routine.run", {"routine_id": saved["id"]})["task_id"]
    assert settled(rpc, task_id)["status"] == "completed"
    moved = rpc.call("routine.list")["routines"][0]
    assert moved["next_at"] == (clock() + timedelta(days=2)).timestamp()
    assert rpc.call("execution.list")["cards"] == []


def test_matching_discoveries_reuse_one_routine_and_retain_both_origins(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    for _ in range(2):
        creates(fake_openai, follow_up(clock))
        fake_openai.reply("Reminder saved.")
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Remind me about invoice 123 tomorrow.")
    saved = rpc.call("routine.list")["routines"]
    assert len(saved) == 1
    assert len(saved[0]["automation"]["origins"]) == 2


def test_a_subagent_cannot_schedule_and_the_routine_run_schedules_itself(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    """Routines change only through the main agent, as Grok Bot's helpers can't change them."""

    def is_child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Invoice 123's reminder",
                "prompt": "Arrange tomorrow's invoice 123 reminder",
            },
        ),
        when=lambda body: not is_child(body),
    )
    fake_openai.reply("Handed off.", when=lambda body: not is_child(body))
    creates(fake_openai, follow_up(clock), when=lambda body: not is_child(body))
    fake_openai.reply("Reminder arranged.", when=lambda body: not is_child(body))
    fake_openai.reply("Routines are the main agent's to change.", when=is_child)
    parent = rpc.call(
        "routine.save",
        {
            "name": "Invoices",
            "instruction": "Delegate arranging tomorrow's reminder for invoice 123.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(parent["id"])
    rpc.call("routine.run", {"routine_id": parent["id"]})
    deadline = time.monotonic() + HANG_GUARD
    saved: list[Json] = []
    while time.monotonic() < deadline:
        saved = [r for r in rpc.call("routine.list")["routines"] if r["automation"]]
        if saved:
            break
        time.sleep(0.01)
    child_requests = [body for body in fake_openai.requests if is_child(body)]
    assert child_requests
    assert all(
        "routine" not in {tool["name"] for tool in body.get("tools", [])} for body in child_requests
    )
    assert len(saved) == 1
    origin = saved[0]["automation"]["origins"][0]
    assert origin["creator_task_id"] == origin["owner_task_id"]


def test_deleting_a_completed_parent_routine_stops_its_future_reminders(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    parent = rpc.call(
        "routine.save",
        {
            "name": "Invoices",
            "instruction": "Arrange reminders for invoice commitments",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(parent["id"])
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    task_id = rpc.call("routine.run", {"routine_id": parent["id"]})["task_id"]
    assert settled(rpc, task_id)["status"] == "completed"
    rpc.call("routine.delete", {"routine_id": parent["id"]})
    derived = rpc.call("routine.list")["routines"][0]
    assert derived["enabled"] is False
    assert derived["automation"]["state"] == "stopped"


def test_pausing_a_parent_pauses_its_derived_future_work(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    parent = rpc.call(
        "routine.save",
        {
            "name": "Invoices",
            "instruction": "Arrange relevant invoice reminders",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(parent["id"])
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    task_id = rpc.call("routine.run", {"routine_id": parent["id"]})["task_id"]
    assert settled(rpc, task_id)["status"] == "completed"
    rpc.call("routine.set", {"routine_id": parent["id"], "enabled": False})
    child = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    assert child["enabled"] is False
    assert child["automation"]["state"] == "paused"
    rpc.call("routine.set", {"routine_id": parent["id"], "enabled": True})
    child = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    assert child["enabled"] is True


def test_explicit_routine_stop_keeps_it_visible_and_cancels_future_checks(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Remind me about invoice 123 tomorrow UTC.")
    saved = rpc.call("routine.list")["routines"][0]
    assert rpc.call("routine.stop", {"routine_id": saved["id"]})["accepted"]
    stopped = rpc.call("routine.list")["routines"][0]
    assert stopped["enabled"] is False
    assert stopped["next_at"] is None
    assert stopped["automation"]["state"] == "stopped"


def test_a_rep_changed_goal_is_independent_of_its_old_origin(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    parent = rpc.call(
        "routine.save",
        {
            "name": "Invoice 123",
            "instruction": "Arrange invoice 123 reminders",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(parent["id"])
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    task_id = rpc.call("routine.run", {"routine_id": parent["id"]})["task_id"]
    assert settled(rpc, task_id)["status"] == "completed"
    child = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    rpc.call(
        "routine.save",
        {
            "id": child["id"],
            "name": "Invoice 999",
            "instruction": "Remind me about invoice 999",
            "trigger": {"kind": "once", "at": child["next_at"]},
        },
    )
    rpc.call("routine.stop", {"routine_id": parent["id"]})
    changed = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == child["id"])
    assert changed["enabled"] is True
    assert changed["automation"]["goal"] == "Remind me about invoice 999"
    assert changed["automation"]["origins"][0]["active"] is False


def test_a_paused_origin_cannot_be_bypassed_by_resuming_its_child(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    from tests.api.rpc import RpcError

    parent = rpc.call(
        "routine.save",
        {
            "name": "Invoices",
            "instruction": "Arrange invoice reminders",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(parent["id"])
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    settled(rpc, rpc.call("routine.run", {"routine_id": parent["id"]})["task_id"])
    child = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    rpc.call("routine.set", {"routine_id": parent["id"], "enabled": False})
    with pytest.raises(RpcError, match="originating goal"):
        rpc.call("routine.set", {"routine_id": child["id"], "enabled": True})


def test_a_forged_authority_cannot_save_routines(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    creates(fake_openai, follow_up(clock, owner_task_id="some-other-task"))
    fake_openai.reply("An arbitrary authority ID cannot be supplied.")
    rpc.submit(session, "Remind me about invoice 123 tomorrow UTC.")
    assert rpc.call("routine.list")["routines"] == []


def test_matching_chat_and_routine_discoveries_share_one_reminder_and_both_origins(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Remind me about invoice 123 tomorrow UTC.")
    first = rpc.call("routine.list")["routines"][0]
    parent = rpc.call(
        "routine.save",
        {
            "name": "Commitments",
            "instruction": "Find invoice commitments and arrange reminders",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(parent["id"])
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("The same invoice reminder is already saved.")
    settled(rpc, rpc.call("routine.run", {"routine_id": parent["id"]})["task_id"])
    saved = [r for r in rpc.call("routine.list")["routines"] if r["automation"]]
    assert len(saved) == 1
    assert saved[0]["id"] == first["id"]
    assert len(saved[0]["automation"]["origins"]) == 2
    rpc.call("routine.stop", {"routine_id": parent["id"]})
    saved = [r for r in rpc.call("routine.list")["routines"] if r["automation"]]
    assert saved[0]["automation"]["state"] == "stopped"


def test_an_expired_goals_unfinished_run_is_a_result_saying_it_ended_not_a_stuck_card(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(fake_openai, follow_up(clock, ends_at=(clock() + timedelta(days=2)).isoformat()))
    fake_openai.reply("Check saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Resolve invoice 123 before the day after tomorrow.")
    saved = rpc.call("routine.list")["routines"][0]
    task_id = waiting_to_retry(fake_openai, rpc, clock, saved["id"])
    clock.now += timedelta(days=3)
    deadline = time.monotonic() + HANG_GUARD
    while (
        rpc.call("task.list", {"task_id": task_id})["tasks"][0]["status"] != "failed" or deciding()
    ):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    [card] = rpc.call("execution.list")["cards"]
    assert card["id"] == task_id
    # Nothing is left the rep can fix: it reads as a result saying it ended before finishing.
    assert (card["stuck_reason"], card["stuck_fix"], card["needs_you"]) == (None, None, False)
    assert card["communication"].startswith(
        "This work ended before it finished. Its routine's deadline passed."
    )
    assert "It got nothing done before then." in card["communication"]
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    assert rpc.call("routine.list")["routines"][0]["automation"]["state"] == "expired"
    assert rpc.call("execution.attention", {"task_id": task_id, "action": "dismiss"})["accepted"]


def test_a_check_ending_its_own_goal_cancels_its_derived_checks(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    creates(
        fake_openai,
        follow_up(
            clock,
            prompt="Remind me about invoice 123\nFinished when: The invoice is paid",
            schedule="0 9 * * *",
            at=None,
        ),
    )
    fake_openai.reply("Check saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Resolve invoice 123 and arrange relevant follow-ups until it is paid.")
    parent = rpc.call("routine.list")["routines"][0]
    make_open_item_check(parent["id"])
    creates(fake_openai, follow_up(clock, goal="invoice:123:followup"))
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "delete", "id": parent["id"]}))
    fake_openai.reply("Verified receipt: invoice 123 has been paid.")
    task_id = rpc.call("routine.run", {"routine_id": parent["id"]})["task_id"]
    assert settled(rpc, task_id)["status"] == "completed"
    *_, made, deleted = results(fake_openai, "UpdateRoutine")
    assert "error" not in made and deleted["routine"]["state"] == "deleted"
    [derived] = rpc.call("routine.list")["routines"]
    assert derived["automation"]["state"] == "stopped"


def test_purchase_research_retains_evidence_but_fetches_fresh_prices_for_its_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
    fake_tavily: FakeTavily,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.integrations.tavily import Found

    monkeypatch.setenv("TAVILY_API_KEY", KEY)
    fake_tavily.found(
        "laptop model A delivered Europe",
        Found(
            "Seller A",
            "https://seller.example/laptop-a",
            "100 EUR plus 5 shipping, 30-day returns",
        ),
    )
    fake_openai.reply(ToolCall("WebSearch", {"query": "laptop model A delivered Europe"}))
    creates(
        fake_openai,
        follow_up(
            clock,
            goal="laptop:model-a",
            name="Laptop research",
            prompt="Compare current delivered prices, shipping, returns and seller trust "
            "for laptop model A in Europe; include purchase links",
        ),
    )
    fake_openai.reply("I saved tomorrow's comparison.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research laptop model A in Europe and check prices again tomorrow.")
    routine = rpc.call("routine.list")["routines"][0]
    assert "100 EUR" in routine["memory"]["previous_result"]
    assert rpc.call("execution.list")["cards"] == []
    fake_tavily.found(
        "laptop model A delivered Europe",
        Found(
            "Seller A",
            "https://seller.example/laptop-a",
            "90 EUR including shipping, 30-day returns",
        ),
    )
    fake_openai.reply(ToolCall("WebSearch", {"query": "laptop model A delivered Europe"}))
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": False}))
    fake_openai.reply(
        "Seller A: 90 EUR delivered, 30-day returns. Purchase: https://seller.example/laptop-a"
    )
    clock.now += timedelta(days=1)
    deadline = time.monotonic() + HANG_GUARD
    cards: list[Json] = []
    while time.monotonic() < deadline:
        cards = rpc.call("execution.list")["cards"]
        if cards:
            break
        time.sleep(0.01)
    assert "90 EUR delivered" in cards[0]["task"]["result"]
    assert len(fake_tavily.requests) == 2


def test_email_reading_routine_arranges_a_relevant_reminder_without_chat_acceptance(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    from tests.api.google_accounts import connect_google
    from tests.fakes.google_data import Mail

    connect_google(rpc, browser, fake_google, "maya@example.com")
    fake_google.mailbox("maya@example.com").add(
        Mail(
            "invoice-123",
            "Priya <priya@example.com>",
            "Invoice 123",
            text="Please check the invoice tomorrow, October 10, at 05:15 UTC.",
        )
    )
    parent = rpc.call(
        "routine.save",
        {
            "name": "Commitments",
            "instruction": "Read invoice commitments and arrange relevant "
            "reminders. Do not send email or pay invoices.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(parent["id"])
    fake_openai.reply(
        ToolCall(
            "ReadEmailThread",
            {
                "account": "maya@example.com",
                "thread_id": "invoice-123",
            },
        )
    )
    moment = (clock() + timedelta(days=1)).replace(hour=5, minute=15)
    creates(
        fake_openai,
        follow_up(clock, at=moment.replace(tzinfo=None).isoformat(timespec="minutes")),
    )
    fake_openai.reply("The reminder is saved for 05:15 UTC tomorrow.")
    assert (
        settled(rpc, rpc.call("routine.run", {"routine_id": parent["id"]})["task_id"])["status"]
        == "completed"
    )
    assert rpc.call("execution.list")["cards"] == []
    derived = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    assert derived["next_at"] == moment.timestamp()
    assert "05:15 UTC" in derived["memory"]["previous_result"]
    fake_openai.reply("Invoice 123 needs your attention now, as requested in Priya's email.")
    clock.now = moment
    deadline = time.monotonic() + HANG_GUARD
    cards: list[Json] = []
    while time.monotonic() < deadline:
        cards = rpc.call("execution.list")["cards"]
        if cards:
            break
        time.sleep(0.01)
    assert cards[0]["routine_id"] == derived["id"]
