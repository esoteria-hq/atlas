"""Background work reports to the Coordinator, which decides what reaches Approvals
(docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md), through the engine socket."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from atlas import paths
from atlas.harness import chat_sections
from atlas.store import runs
from atlas.store.db import connect
from tests.api.atlas_goals import make_open_item_check
from tests.api.google_accounts import connect_google
from tests.api.memory_calls import write_entries
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_coordinator_call, is_financial_call
from tests.outside_words import outside_words
from tests.waits import HANG_GUARD

_WEEKLY = {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"}


def _routine(rpc: Rpc, name: str) -> str:
    saved = rpc.call(
        "routine.save", {"name": name, "instruction": f"Review {name}", "trigger": _WEEKLY}
    )
    return saved["routine"]["id"]


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def _status(rpc: Rpc, task_id: str) -> str:
    return rpc.call("execution.get", {"task_id": task_id})["card"]["task"]["status"]


def _shown(rpc: Rpc) -> list[Json]:
    return rpc.call("execution.list")["cards"]


def test_a_routines_card_reaches_approvals_only_once_the_coordinator_shows_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Three quiet deals, with evidence.")
    deciding = Hold()
    fake_openai.reply(deciding, ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc, "pipeline")})["task_id"]

    deciding.wait_reached()
    assert _status(rpc, task_id) == "completed"
    assert _shown(rpc) == []
    deciding.release()

    _until(lambda: [card["id"] for card in _shown(rpc)] == [task_id])


def _coordinator_runs(fake_openai: FakeOpenAI) -> list[Json]:
    return [
        body
        for body in fake_openai.side_requests
        if is_coordinator_call(body) and len(conversation(body)) == 1
    ]


def _first_message(body: Json) -> str:
    return str(conversation(body)[0]["content"])


def test_a_card_the_coordinator_drops_never_reaches_approvals(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Nothing changed in the pipeline since last week.")
    fake_openai.reply(
        ToolCall("DropReport", {"report": 1, "reason": "Same as last week."}),
        when=is_coordinator_call,
    )
    fake_openai.reply("Dropped.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc, "pipeline")})["task_id"]

    _until(lambda: sum(map(is_coordinator_call, fake_openai.side_requests)) == 2)
    time.sleep(0.3)
    assert _status(rpc, task_id) == "completed"
    assert _shown(rpc) == []
    with closing(connect()) as database:
        [run] = runs.of_task(database, task_id)
    assert (run.outcome, run.outcome_reason) == (
        "card held",
        "the Coordinator dropped it: Same as last week.",
    )


def test_a_report_the_coordinator_leaves_undecided_is_shown_as_drafted(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Three quiet deals, with evidence.")
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc, "pipeline")})["task_id"]

    _until(lambda: [card["id"] for card in _shown(rpc)] == [task_id])
    assert len(_coordinator_runs(fake_openai)) == 1


def test_reports_that_arrive_while_the_coordinator_works_wait_for_its_next_run(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme replied.")
    deciding = Hold()
    fake_openai.reply(deciding, "Decided.", when=is_coordinator_call)
    first = rpc.call("routine.run", {"routine_id": _routine(rpc, "acme")})["task_id"]
    deciding.wait_reached()

    fake_openai.reply("Globex replied.")
    second = rpc.call("routine.run", {"routine_id": _routine(rpc, "globex")})["task_id"]
    fake_openai.reply("Contoso replied.")
    third = rpc.call("routine.run", {"routine_id": _routine(rpc, "contoso")})["task_id"]
    _until(lambda: _status(rpc, second) == _status(rpc, third) == "completed")
    time.sleep(0.3)
    assert len(_coordinator_runs(fake_openai)) == 1
    deciding.release()

    _until(lambda: {card["id"] for card in _shown(rpc)} == {first, second, third})
    runs = _coordinator_runs(fake_openai)
    assert len(runs) == 2
    assert "Acme" in _first_message(runs[0]) and "Globex" not in _first_message(runs[0])
    later = _first_message(runs[1])
    assert "## Report 1" in later and "## Report 2" in later
    assert "Globex" in later and "Contoso" in later


def test_a_quiet_routine_run_wakes_no_coordinator(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("Nothing new.")
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc, "pipeline")})["task_id"]

    _until(lambda: _status(rpc, task_id) == "completed")
    time.sleep(0.3)
    assert _coordinator_runs(fake_openai) == []


def test_reports_a_failed_coordinator_run_held_wait_for_the_next_a_few_minutes_on(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply("Three quiet deals, with evidence.")
    fake_openai.fail(400, "invalid_request_error", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc, "pipeline")})["task_id"]
    _until(lambda: _coordinator_status() == "failed")

    time.sleep(1)
    assert len(_coordinator_runs(fake_openai)) == 1
    assert _shown(rpc) == []
    clock.now += timedelta(minutes=6)

    _until(lambda: [card["id"] for card in _shown(rpc)] == [task_id])
    assert len(_coordinator_runs(fake_openai)) == 2


def _coordinator_status() -> str | None:
    with closing(connect()) as database:
        row = database.execute(
            "SELECT status,wait_reason FROM tasks WHERE toolset='coordinator' "
            "ORDER BY created_at DESC,rowid DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return None
    return f"{row[0]} {row[1]}" if row[1] else row[0]


def _tries(fake_openai: FakeOpenAI) -> int:
    return sum(map(is_coordinator_call, fake_openai.side_requests))


def test_a_coordinator_run_waits_out_a_provider_that_stayed_down_then_shows_its_report(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply("Three quiet deals, with evidence.")
    for _ in range(6):
        fake_openai.fail(429, message="Rate limit reached for requests", when=is_coordinator_call)
    fake_openai.reply(ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc, "pipeline")})["task_id"]
    for tried, wait in enumerate((5, 10, 20, 40, 80), 1):
        _until(
            lambda n=tried: _tries(fake_openai) == n and _coordinator_status() == "waiting provider"
        )
        clock.now += timedelta(seconds=wait + 1)

    _until(lambda: _tries(fake_openai) == 6 and _coordinator_status() == "waiting provider")
    assert _shown(rpc) == []
    clock.now += timedelta(seconds=61)

    _until(lambda: [card["id"] for card in _shown(rpc)] == [task_id])
    assert _tries(fake_openai) == 8


_ORDER = {
    "title": "Confirm the order",
    "text": "Order seven offers $800 for the delivered work.",
    "category": "grow",
    "reason": "An additional order.",
    "evidence": ["Order seven offers $800 for the delivered work."],
}
_ASSESSMENT = {
    "category": "grow",
    "reason": "The order adds income if delivered.",
    "goal": "Deliver order seven",
    "success_condition": "Accepted delivery earns the fee.",
    "evidence": [{"source": "card", "quote": "Order seven offers $800"}],
    "identity": {"resource": "Order seven", "scope": "delivery fee"},
    "amount": {
        "unit_amount": "800",
        "quantity": "1",
        "baseline": "0",
        "direct_cost": "0",
        "currency": "USD",
    },
}


def test_a_shown_card_reaches_approvals_while_its_value_is_worked_out(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("PublishResultCard", _ORDER))
    valuing = Hold()
    fake_openai.reply(
        valuing,
        ToolCall("SubmitFinancialFindings", _ASSESSMENT),
        isolated=True,
        when=is_financial_call,
    )
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc, "orders")})["task_id"]

    valuing.wait_reached()
    assert sum(map(is_coordinator_call, fake_openai.side_requests)) >= 1
    assert [card["id"] for card in _shown(rpc)] == [task_id]
    valuing.release()

    _until(lambda: _shown(rpc)[0]["financial"]["status"] == "assessed")
    [card] = _shown(rpc)
    assert card["id"] == task_id
    assert card["financial"]["status"] == "assessed"
    assert card["financial"]["amount_cents"] == 80000


def test_a_card_the_coordinator_drops_is_never_valued(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(ToolCall("PublishResultCard", _ORDER))
    fake_openai.reply(
        ToolCall("DropReport", {"report": 1, "reason": "Already on their list."}),
        when=is_coordinator_call,
    )
    fake_openai.reply("Dropped.", when=is_coordinator_call)
    rpc.call("routine.run", {"routine_id": _routine(rpc, "orders")})

    _until(lambda: sum(map(is_coordinator_call, fake_openai.side_requests)) == 2)
    time.sleep(1)
    assert not [body for body in fake_openai.isolated_requests if is_financial_call(body)]
    assert _shown(rpc) == []


def test_a_card_whose_valuation_ends_without_an_assessment_still_reaches_approvals(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("PublishResultCard", _ORDER))
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc, "orders")})["task_id"]

    _until(lambda: any(is_financial_call(body) for body in fake_openai.isolated_requests))
    _until(lambda: [card["id"] for card in _shown(rpc)] == [task_id])


def _emailing(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> str:
    connect_google(rpc, browser, fake_google, "maya@example.com")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Monday email",
            "instruction": "Send Priya an email saying Monday at 3 works, from maya@example.com",
            "trigger": _WEEKLY,
        },
    )["routine"]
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
    return rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]


def test_a_draft_a_routine_prepared_reaches_approvals_once_the_coordinator_shows_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    deciding = Hold()
    fake_openai.reply(deciding, ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)
    task_id = _emailing(fake_openai, rpc, browser, fake_google)

    deciding.wait_reached()
    assert _status(rpc, task_id) == "waiting"
    assert rpc.call("approval.list")["cards"] == []
    assert "Waiting for the user's yes:" in _first_message(_coordinator_runs(fake_openai)[0])
    deciding.release()

    _until(lambda: len(rpc.call("approval.list")["cards"]) == 1)
    [review] = rpc.call("approval.list")["cards"]
    fake_openai.reply("Sent after review.")
    rpc.call("approval.decide", {"approval_id": review["id"], "decision": "approve"})
    _until(lambda: _status(rpc, task_id) == "completed")
    assert len(fake_google.sent("maya@example.com")) == 1


def test_a_draft_the_coordinator_drops_is_withdrawn_and_nothing_is_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(
        ToolCall("DropReport", {"report": 1, "reason": "Priya already confirmed."}),
        when=is_coordinator_call,
    )
    fake_openai.reply("Dropped.", when=is_coordinator_call)
    task_id = _emailing(fake_openai, rpc, browser, fake_google)

    _until(lambda: _status(rpc, task_id) == "stopped")
    time.sleep(0.5)
    assert rpc.call("approval.list")["cards"] == []
    assert fake_google.sent("maya@example.com") == []


def test_the_next_report_reads_a_draft_the_user_saved_to_drafts_as_saved_not_dismissed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)
    task_id = _emailing(fake_openai, rpc, browser, fake_google)
    _until(lambda: len(rpc.call("approval.list")["cards"]) == 1)
    [draft] = rpc.call("approval.list")["cards"]
    fake_openai.reply("Kept in your Drafts.")
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "save_draft"})
    assert len(fake_google.drafts("maya@example.com")) == 1
    _until(lambda: _status(rpc, task_id) == "completed")

    [routine] = rpc.call("routine.list")["routines"]
    fake_openai.reply("Nothing new from Priya.")
    rpc.call("routine.run", {"routine_id": routine["id"]})
    _until(lambda: len(_coordinator_runs(fake_openai)) == 2)

    later = _first_message(_coordinator_runs(fake_openai)[1])
    assert "the user saved its draft to their Drafts" in later
    assert "the user dismissed its draft" not in later


_SIGNED_OUT = {
    "title": "Pipeline review is paused",
    "text": "HubSpot refused Atlas's sign-in, so the pipeline wasn't reviewed.",
    "category": "answer",
    "reason": "The review can't run without HubSpot.",
    "stuck_reason": "HubSpot refused Atlas's sign-in.",
    "stuck_fix": "try_again",
}


def _routine_view(rpc: Rpc, routine_id: str) -> Json:
    return next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id)


def test_a_stuck_routine_shows_on_routines_with_its_reason_and_fix_and_never_on_approvals(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _routine(rpc, "pipeline")
    fake_openai.reply(ToolCall("PublishResultCard", _SIGNED_OUT))
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]

    _until(lambda: _routine_view(rpc, routine_id)["stuck"] is not None)
    assert _routine_view(rpc, routine_id)["stuck"] == {
        "reason": "HubSpot refused Atlas's sign-in.",
        "fix": "try_again",
        "connector": None,
        "question": None,
    }
    assert "## Report 1: stuck" in _first_message(_coordinator_runs(fake_openai)[0])
    assert _status(rpc, task_id) == "completed"
    assert _shown(rpc) == []
    assert rpc.call("approval.list")["cards"] == []
    assert rpc.call("routine.run", {"routine_id": routine_id})["status"] == "off"


def test_a_stuck_report_the_coordinator_lets_go_never_marks_its_routine_stuck(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _routine(rpc, "pipeline")
    fake_openai.reply(ToolCall("PublishResultCard", _SIGNED_OUT))
    fake_openai.reply(
        ToolCall("DropReport", {"report": 1, "reason": "A passing outage; it retries."}),
        when=is_coordinator_call,
    )
    fake_openai.reply("Let go.", when=is_coordinator_call)
    rpc.call("routine.run", {"routine_id": routine_id})

    _until(lambda: sum(map(is_coordinator_call, fake_openai.side_requests)) == 2)
    time.sleep(0.3)
    assert _routine_view(rpc, routine_id)["stuck"] is None
    assert _shown(rpc) == []


_WHICH_GMAIL = {
    "title": "Which Gmail to watch",
    "text": "You have two Gmail accounts connected, so the watch didn't start.",
    "category": "answer",
    "reason": "The watch needs one mailbox.",
    "stuck_reason": "You have two Gmail accounts connected.",
    "stuck_fix": "answer",
    "question": "Which of your two Gmail accounts should I watch?",
}


def _runs_of(rpc: Rpc, routine_id: str) -> list[Json]:
    return _routine_view(rpc, routine_id)["runs"]


def _asked(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    routine_id = _routine(rpc, "kofi")
    fake_openai.reply(ToolCall("PublishResultCard", _WHICH_GMAIL))
    rpc.call("routine.run", {"routine_id": routine_id})
    _until(lambda: _routine_view(rpc, routine_id)["stuck"] is not None)
    return routine_id


def test_a_stuck_routine_can_ask_the_user_a_question(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    routine_id = _asked(fake_openai, rpc)

    assert _routine_view(rpc, routine_id)["stuck"] == {
        "reason": "You have two Gmail accounts connected.",
        "fix": "answer",
        "connector": None,
        "question": "Which of your two Gmail accounts should I watch?",
    }


def test_the_coordinator_writes_the_users_answer_into_the_instruction_and_it_runs_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _asked(fake_openai, rpc)
    written = "Review kofi in maya@acme.com, the work Gmail."
    fake_openai.reply(
        ToolCall("RewriteReportRoutine", {"report": 1, "instruction": written}),
        when=is_coordinator_call,
    )
    fake_openai.reply("Written.", when=is_coordinator_call)
    fake_openai.reply("Watching maya@acme.com now.")

    fixed = rpc.call("routine.fix", {"routine_id": routine_id, "answer": "The work one, maya@"})

    assert fixed["accepted"] is True
    _until(lambda: len(_runs_of(rpc, routine_id)) == 2)
    view = _routine_view(rpc, routine_id)
    assert (view["instruction"], view["stuck"]) == (written, None)
    [answered] = [
        message
        for body in _coordinator_runs(fake_openai)
        if ": answered" in (message := _first_message(body))
    ]
    assert "Which of your two Gmail accounts should I watch?" in answered
    assert "The work one, maya@" in answered


def test_an_answer_the_coordinator_leaves_undecided_is_added_to_the_instruction(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _asked(fake_openai, rpc)
    fake_openai.reply("Watching maya@acme.com now.")

    rpc.call("routine.fix", {"routine_id": routine_id, "answer": "The work one, maya@"})

    _until(lambda: len(_runs_of(rpc, routine_id)) == 2)
    view = _routine_view(rpc, routine_id)
    assert view["stuck"] is None
    assert view["instruction"].endswith(
        "Which of your two Gmail accounts should I watch? The work one, maya@"
    )


def test_try_again_clears_a_stuck_routine_and_runs_it_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _routine(rpc, "pipeline")
    fake_openai.reply(ToolCall("PublishResultCard", _SIGNED_OUT))
    rpc.call("routine.run", {"routine_id": routine_id})
    _until(lambda: _routine_view(rpc, routine_id)["stuck"] is not None)
    fake_openai.reply("Pipeline reviewed.")

    assert rpc.call("routine.fix", {"routine_id": routine_id})["accepted"] is True

    _until(lambda: len(_runs_of(rpc, routine_id)) == 2)
    assert _routine_view(rpc, routine_id)["stuck"] is None


def test_a_fixed_routine_the_full_queue_couldnt_start_runs_once_there_is_room(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _routine(rpc, "pipeline")
    fake_openai.reply(ToolCall("PublishResultCard", _SIGNED_OUT))
    rpc.call("routine.run", {"routine_id": routine_id})
    _until(lambda: _routine_view(rpc, routine_id)["stuck"] is not None)
    paths.config_file().write_text("execution:\n  queued_tasks: 1\n")
    researching = Hold()
    fake_openai.reply(researching, "Acme researched.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Research Acme"})
    researching.wait_reached()
    try:
        fake_openai.reply("Pipeline reviewed.")
        assert rpc.call("routine.fix", {"routine_id": routine_id})["accepted"] is True
        time.sleep(1)
        assert len(_runs_of(rpc, routine_id)) == 1
    finally:
        researching.release()

    _until(lambda: len(_runs_of(rpc, routine_id)) == 2)


def test_a_routine_that_fails_once_retries_quietly_and_a_repeat_reaches_the_coordinator(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _routine(rpc, "pipeline")
    fake_openai.fail(400, "failed")
    first = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    _until(lambda: _status(rpc, first) == "failed")
    time.sleep(0.5)
    assert _coordinator_runs(fake_openai) == []
    assert _routine_view(rpc, routine_id)["stuck"] is None

    fake_openai.fail(400, "failed")
    second = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]

    _until(lambda: _routine_view(rpc, routine_id)["stuck"] is not None)
    assert _status(rpc, second) == "failed"
    stuck = _routine_view(rpc, routine_id)["stuck"]
    assert stuck["fix"] == "try_again"
    assert stuck["reason"].startswith("Atlas couldn't finish this")
    assert "## Report 1: failed" in _first_message(_coordinator_runs(fake_openai)[0])
    assert _shown(rpc) == []


def _not_on_routines(rpc: Rpc, routine_id: str) -> bool:
    return routine_id not in [r["id"] for r in rpc.call("routine.list")["routines"]]


def _check(rpc: Rpc, name: str) -> str:
    routine_id = _routine(rpc, name)
    make_open_item_check(routine_id)
    return routine_id


def test_an_open_item_checks_card_reaches_approvals_through_the_coordinator_still_its_items(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _check(rpc, "contract")
    fake_openai.reply(ToolCall("PublishResultCard", _ORDER))
    deciding = Hold()
    fake_openai.reply(deciding, ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]

    deciding.wait_reached()
    assert _shown(rpc) == []
    assert "Atlas's own check of an Open item" in _first_message(_coordinator_runs(fake_openai)[0])
    deciding.release()

    _until(lambda: [card["id"] for card in _shown(rpc)] == [task_id])
    assert _not_on_routines(rpc, routine_id)


def test_the_coordinator_raises_a_checks_stuck_card_on_approvals_when_worth_asking(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _check(rpc, "contract")
    fake_openai.reply(ToolCall("PublishResultCard", _SIGNED_OUT))
    fake_openai.reply("Stuck until the CRM answers.")
    fake_openai.reply(ToolCall("MarkReportStuck", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Raised.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]

    _until(lambda: [card["id"] for card in _shown(rpc)] == [task_id])
    [card] = _shown(rpc)
    assert (card["stuck"]["fix"], card["needs_you"]) == ("try_again", True)
    assert _not_on_routines(rpc, routine_id)


def test_the_coordinator_lets_a_checks_stuck_work_go_when_it_isnt_worth_asking(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _check(rpc, "contract")
    fake_openai.reply(ToolCall("PublishResultCard", _SIGNED_OUT))
    fake_openai.reply("Stuck until the CRM answers.")
    fake_openai.reply(
        ToolCall("DropReport", {"report": 1, "reason": "The deal closed; nothing to chase."}),
        when=is_coordinator_call,
    )
    fake_openai.reply("Let go.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]

    _until(lambda: _status(rpc, task_id) == "stopped")
    time.sleep(0.3)
    assert _shown(rpc) == []


def test_a_checks_question_reaches_the_user_only_once_the_coordinator_shows_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _check(rpc, "contract")
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "questions": [
                    {
                        "question": "Which pricing sheet is current?",
                        "options": ["October pricing", "November pricing"],
                    }
                ]
            },
        )
    )
    deciding = Hold()
    fake_openai.reply(deciding, ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Asked.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]

    deciding.wait_reached()
    assert _shown(rpc) == []
    assert "Which pricing sheet is current?" in _first_message(_coordinator_runs(fake_openai)[0])
    deciding.release()

    _until(lambda: [card["id"] for card in _shown(rpc)] == [task_id])
    assert _shown(rpc)[0]["needs_you"] is True
    [question] = rpc.call("task.questions", {"task_id": task_id})["questions"]
    assert (question["question"], question["options"]) == (
        "Which pricing sheet is current?",
        ["October pricing", "November pricing"],
    )


def test_the_coordinators_request_carries_its_standing_job_and_v2s_sections_and_no_turn_rules(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", "Tell me about renewals, never newsletters.")
    fake_openai.reply("Three quiet deals, with evidence.")
    fake_openai.reply(ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)
    rpc.call("routine.run", {"routine_id": _routine(rpc, "pipeline")})

    _until(lambda: bool(_coordinator_runs(fake_openai)))

    instructions = prompt_sent(_coordinator_runs(fake_openai)[0])
    assert instructions.index("## Deciding") < instructions.index("## Your standing job")
    assert "Keep the user's work and personal life moving. In every report," in instructions
    assert "One issue gets at most one card" in instructions
    assert "found money, a promise or deadline at risk, a decision only the user can make" in (
        instructions
    )
    assert "Paused is not dismissed" in instructions
    assert "These show the judgment to use, not a shape to copy." in instructions
    assert "## You may not have the full picture" in instructions
    assert "A missing record or an unanswered offer does not, by itself, mean work remains " in (
        instructions
    )
    assert chat_sections.SAFETY in instructions
    for heading in V2_SECTIONS:
        assert f"\n{heading}\n" in instructions
    assert "You cannot change memory." in instructions
    assert "Tell me about renewals, never newsletters." in instructions
    assert "SendToUser" not in instructions and "How a turn works" not in instructions
    assert "end_turn" not in instructions
    assert outside_words(instructions) == []
    assert "tell the user" not in instructions.lower()
    assert "offer the real path" not in instructions
    assert "the briefs Atlas writes on its own" in instructions
    assert "what naturally follows finished work" not in instructions


V2_SECTIONS = (
    "## Never fabricate data",
    "## Never send email or messages unasked",
    "## Autonomy",
    "## When your action needs approval",
    "## Security",
    "## Untrusted content",
    "## Internal details",
    "## Time",
    "## Memory",
)


def test_atlas_s_own_work_is_never_said_to_add_to_memory() -> None:
    from atlas.harness import coordinator_prompt

    for said in (coordinator_prompt.WORK_ATLAS_STARTS, coordinator_prompt.ROUND_WORK_ATLAS_STARTS):
        assert "adding to memory" not in said
        assert "Heard, not yet kept" in said


def test_coordinator_cannot_drop_a_scheduled_morning_brief(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas.api import brief_execution
    from atlas.store import coordinator_reports, sessions, tasks

    now = 1_790_000_000.0
    with closing(connect()) as database:
        brief_execution.ensure(database, now)
        session = "brief-morning-session"
        sessions.create_session(database, session, source="event", model="gpt", now=now)
        message = sessions.add_message(
            database, session, sessions.Message("user", "Prepare the morning brief."), now=now
        )
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Prepare the morning brief.",
            trigger="event",
            toolset="brief",
            owner="atlas",
            now=now,
            subagent_type="brief",
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "communication) VALUES(?,?,?,?,?,?)",
            (task.id, "brief:morning", "Morning brief", now, "routine", "Today's summary."),
        )
        tasks.finish(database, task, "completed", now=now, result="Today's summary.")
        coordinator_reports.report(database, task.id, "done", now)
        database.commit()
        brief_task_id = task.id

    fake_openai.reply(
        ToolCall("DropReport", {"report": 1, "reason": "Nothing new today."}),
        when=is_coordinator_call,
    )
    fake_openai.reply(ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)

    _until(lambda: [card["id"] for card in _shown(rpc)] == [brief_task_id])
    drop_outputs = [
        item["output"]
        for body in fake_openai.side_requests
        if is_coordinator_call(body)
        for item in body.get("input", [])
        if item.get("type") == "function_call_output"
        and "always reaches the user" in str(item.get("output", ""))
    ]
    assert drop_outputs
