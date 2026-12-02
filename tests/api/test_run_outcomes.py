"""Every proactive run ends with a Run outcome an Admin reads: a card shown, a card held (and which
hold), a card refused (the last refusal), a quiet finish (with its last private reply), failed or
stuck. The card tool tells the model when its card was held. Chat runs carry none."""

import asyncio
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import runs, traces
from atlas.store.db import connect
from tests.api.model_calls import deciding
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_routine_cards import wait_for_card
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.trace_command_cases import atlas
from tests.waits import HANG_GUARD


@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    return clock


def _woken(
    rpc: Rpc, browser: TestClient, clock: MovableClock, delivery: str, *, later: float = 0
) -> runs.Run:
    """A Linear change, `later` seconds on, wakes Atlas; returns the Wake-up's run once its work
    has settled."""
    before = {run.id for run in _event_runs()}
    sent = body(when=clock.now.timestamp() + later)
    assert post(browser, sent, delivery=delivery).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while True:
        settled = not any(
            task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
        )
        ran = [run for run in _event_runs() if run.id not in before and run.ending]
        if settled and ran:
            return ran[0]
        assert time.monotonic() < deadline, (rpc.call("task.list")["tasks"], _event_runs())
        time.sleep(0.02)


def _event_runs() -> list[runs.Run]:
    with closing(connect()) as database:
        return runs.recent(database, trigger="event", limit=20)


CARD = {
    "title": "Pilot renewal is due",
    "text": "The pilot renews on Friday; a renewal note is ready to send.",
    "category": "grow",
    "reason": "A renewal the customer asked about.",
}


def test_an_admin_sees_the_outcome_in_the_listing_and_in_langfuse(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ambient(rpc, browser)
    fake_openai.reply("Only the issue's label changed; nothing for the user.")
    run = _woken(rpc, browser, clock, "one")

    listed = atlas(isolated_home, "trace", "list", "--toolset", "wake_up")
    assert run.id in listed and "→ quiet: Only the issue's label changed" in listed
    assert atlas(isolated_home, "trace", "list", "--toolset", "proactive") == "No runs yet.\n"

    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake_langfuse = FakeLangfuse()
    with closing(connect()) as database:
        copy = trace_copy.copier(http=fake_langfuse.client)
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())
    root = fake_langfuse.traces()[run.id][0]
    said = {each["key"]: next(iter(each["value"].values())) for each in root["attributes"]}
    tags = [value["stringValue"] for value in said["langfuse.trace.tags"]["values"]]
    assert tags == ["event", "answered", "quiet"]
    assert said["langfuse.trace.metadata.outcome"] == "quiet"


def test_a_wake_up_that_brings_a_card_ends_with_the_card_shown(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("PublishResultCard", {**CARD, "open_item": an_open_item()}))

    run = _woken(rpc, browser, clock, "one")

    assert (run.outcome, run.outcome_reason) == ("card shown", "")


def test_a_wake_up_that_finds_nothing_ends_quiet_with_its_reason(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.reply("Only the issue's label changed; nothing for the user.")

    run = _woken(rpc, browser, clock, "one")

    assert run.outcome == "quiet"
    assert run.outcome_reason == "Only the issue's label changed; nothing for the user."


def test_a_card_its_checks_refused_and_never_sent_again_ends_refused_with_the_refusal(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("PublishResultCard", {**CARD, "title": "Atlas: " + "x" * 200}))
    fake_openai.reply("I'll leave it.")

    run = _woken(rpc, browser, clock, "one")

    assert run.outcome == "card refused"
    assert "title" in (run.outcome_reason or "")


def test_a_card_the_user_already_dismissed_on_the_same_evidence_is_held_and_the_model_told(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    opportunity = {
        **CARD,
        "optional_opportunity": True,
        "opportunity_key": account + ":pilot",
        "evidence": ["Customer requested a pilot discussion."],
        "open_item": an_open_item(),
    }
    fake_openai.reply(ToolCall("PublishResultCard", opportunity))
    first = _woken(rpc, browser, clock, "one")
    rpc.call("execution.attention", {"task_id": first.task_id, "action": "dismiss"})
    fake_openai.reply(ToolCall("PublishResultCard", opportunity))

    second = _woken(rpc, browser, clock, "two", later=1)

    assert second.outcome == "card held"
    assert "dismissed" in (second.outcome_reason or "")
    with closing(connect()) as database:
        [told] = [tool.output for tool in traces.tool_calls(database, second.id)]
    assert "held" in told and "dismissed" in told


def test_a_wake_up_the_model_failed_ends_failed(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.fail(400, "invalid_request_error", "The request was malformed.")

    run = _woken(rpc, browser, clock, "one")

    # The user's plain words; the model's own ("malformed") stay in the call's Trace.
    assert run.outcome == "failed"
    assert run.outcome_reason == (
        "Atlas's model couldn't take this request. That's on our side, not something you did."
    )


def test_a_routine_run_that_got_stuck_ends_stuck_with_why(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review the pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    stuck = {
        "title": "The pipeline review is stuck",
        "text": "Atlas couldn't finish the review.",
        "category": "answer",
        "reason": "Keeps the weekly review going.",
        "stuck_reason": "The CRM didn't answer; trying again would finish it.",
        "stuck_fix": "try_again",
    }
    fake_openai.reply(ToolCall("PublishResultCard", stuck))
    fake_openai.reply("Stuck until you help.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    # Its run ends, and the Coordinator confirms the routine stuck (shown on Routines).
    wait_for_card(rpc, task_id, "completed")
    deadline = time.monotonic() + HANG_GUARD
    while deciding():
        assert time.monotonic() < deadline
        time.sleep(0.05)

    with closing(connect()) as database:
        [run] = [run for run in runs.recent(database, trigger="job") if run.task_id == task_id]
    assert (run.outcome, run.outcome_reason) == (
        "stuck",
        "The CRM didn't answer; trying again would finish it.",
    )


def test_a_chat_run_has_no_outcome(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "When does Acme renew?")

    with closing(connect()) as database:
        [run] = runs.recent(database)
    assert run.outcome is None


def test_the_timeline_shows_a_proactive_card_beside_approvals(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("PublishResultCard", {**CARD, "open_item": an_open_item()}))
    _woken(rpc, browser, clock, "one")

    timeline = atlas(isolated_home, "trace", "timeline", "--since", clock.since())

    assert "card shown Pilot renewal is due" in timeline
