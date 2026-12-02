"""A Check-in (Hermes's iteration budget wrap-up, `agent/context_compressor.py`
`MAX_ITERATIONS_SUMMARY_REQUEST`, commit 517b5e1): after the execution quantum that passes
`check_in_calls` main model calls since the rep last spoke or pressed Continue, the quantum's
closing call asks Atlas to tell the rep what it has done and what is left, and the Task waits on
the rep (docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md). Hermes's
`tests/agent/test_iteration_budget_warning.py` wrap-up case, as socket scenarios."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas.harness.budget import CHECK_IN_REQUEST, GRACE_REQUEST
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, task_note
from tests.waits import HANG_GUARD

CHECK_IN = (
    "So far I've searched Acme four times and found nothing new. Left: Globex. "
    "Next I'd try their press page. Shall I keep going?"
)


@pytest.fixture(autouse=True)
def short(isolated_home: Path) -> None:
    """Quanta of two calls, and a Check-in once three calls have passed."""
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 2\n  check_in_calls: 3\n")


def _searches(fake_openai: FakeOpenAI, *queries: str) -> None:
    for query in queries:
        fake_openai.reply(ToolCall("SearchPastChats", {"query": query}))


def _last_said(request: dict[str, Any]) -> str:
    """What the call was last asked: its Task note's closing words, else its last message."""
    note = task_note(request)
    if note:
        return note.rsplit("\n\n", 1)[-1]
    last = conversation(request)[-1]
    return str(last.get("content", "")) if last.get("type") == "message" else ""


def _task(rpc: Rpc, session_id: str) -> Json:
    task: Json = rpc.call("task.list", {"session_id": session_id})["tasks"][0]
    return task


def _check_in(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, list[Json]]:
    """A Task that checks in at the end of its second quantum: four calls, past three."""
    _searches(fake_openai, "acme 1", "acme 2")
    fake_openai.reply("Checkpoint: two searches on Acme, nothing yet.")
    _searches(fake_openai, "acme 3", "acme 4")
    fake_openai.reply(CHECK_IN)
    session_id = rpc.call("session.create")["session_id"]
    first = rpc.submit(session_id, "Research Acme and Globex")
    assert first[-1]["payload"]["status"] == "yielded"
    events = rpc.events_until_complete(session_id=session_id)
    assert _task(rpc, session_id)["wait_reason"] == "check-in"
    return session_id, events


def test_a_check_in_repeating_a_message_sent_before_the_checkpoint_is_not_sent_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": CHECK_IN}))
    _searches(fake_openai, "acme 1")
    fake_openai.reply("Checkpoint: one search on Acme, nothing yet.")
    _searches(fake_openai, "acme 2", "acme 3")
    fake_openai.reply(CHECK_IN)
    session_id = rpc.call("session.create")["session_id"]
    first = rpc.submit(session_id, "Research Acme and Globex")
    assert first[-1]["payload"]["status"] == "yielded"

    events = rpc.events_until_complete(session_id=session_id)

    said = [e["payload"]["content"] for e in first + events if e["type"] == "message.sent"]
    assert said == [CHECK_IN]
    assert _task(rpc, session_id)["wait_reason"] == "check-in"
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    shown = [part["content"] for m in history for part in m["parts"] if part["kind"] == "message"]
    assert shown == [CHECK_IN]


def test_a_check_in_repeating_a_message_sent_before_atlas_lost_its_place_is_not_sent_again(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # The first Check-in came back empty, so Atlas lost its place and picks the work up itself
    # (`resumes`), asking for the Check-in again.
    fake_openai.reply(ToolCall("SendToUser", {"content": CHECK_IN}))
    _searches(fake_openai, "acme 1")
    fake_openai.reply("Checkpoint: one search on Acme, nothing yet.")
    _searches(fake_openai, "acme 2", "acme 3")
    fake_openai.reply("")
    fake_openai.reply(CHECK_IN)
    session_id = rpc.call("session.create")["session_id"]
    first = rpc.submit(session_id, "Research Acme and Globex")
    lost = rpc.events_until_complete(session_id=session_id)
    task = _task(rpc, session_id)
    assert task["wait_reason"] == "checkpoint"
    deadline = time.monotonic() + HANG_GUARD
    while not _resume_planned(task["id"]):
        assert time.monotonic() < deadline, "Atlas never planned to pick the work up again"
        time.sleep(0.02)

    clock.now += timedelta(seconds=61)
    events = rpc.events_until_complete(session_id=session_id)

    said = [e["payload"]["content"] for e in first + lost + events if e["type"] == "message.sent"]
    assert said == [CHECK_IN]
    assert _task(rpc, session_id)["wait_reason"] == "check-in"


def _resume_planned(task_id: str) -> bool:
    with closing(connect()) as database:
        planned = database.execute("SELECT 1 FROM task_resumes WHERE task_id=?", (task_id,))
        return planned.fetchone() is not None


def test_a_check_in_after_a_message_atlas_sent_still_reaches_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _searches(fake_openai, "acme 1", "acme 2")
    fake_openai.reply("Checkpoint: two searches on Acme, nothing yet.")
    _searches(fake_openai, "acme 3")
    fake_openai.reply(ToolCall("SendToUser", {"content": "Found 3 so far."}))
    fake_openai.reply(CHECK_IN)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Research Acme and Globex")

    events = rpc.events_until_complete(session_id=session_id)

    said = [e["payload"]["content"] for e in events if e["type"] == "message.sent"]
    assert said == ["Found 3 so far.", CHECK_IN]
    assert events[-1]["payload"]["text"] == CHECK_IN
    shown = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert [part["content"] for part in shown[-1]["parts"]] == said


def test_a_long_task_checks_in_with_what_it_did_and_what_is_left(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, events = _check_in(fake_openai, rpc)

    checkpoint, closing = fake_openai.requests[2], fake_openai.requests[5]
    assert _last_said(checkpoint) == GRACE_REQUEST
    assert _last_said(closing) == CHECK_IN_REQUEST
    assert closing["tools"] == fake_openai.requests[4]["tools"]
    assert closing["tool_choice"] == "none"
    said = "".join(e["payload"]["content"] for e in events if e["type"] == "message.sent")
    assert said == CHECK_IN
    assert events[-1]["payload"]["status"] == "complete"
    assert events[-1]["payload"]["text"] == CHECK_IN
    assert events[-1]["payload"]["checked_in"] is True
    task = _task(rpc, session_id)
    assert (task["status"], task["wait_reason"]) == ("waiting", "check-in")
    assert task["checkpoint"] == CHECK_IN
    shown = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert CHECK_IN in str(shown[-1]) and CHECK_IN_REQUEST not in str(shown)
    assert rpc.call("session.marks")["marks"][session_id] == "needs_you"
    notices = rpc.call("notification.claim", {"device_id": "check-in"})["notifications"]
    assert [(notice["kind"], notice["heading"]) for notice in notices] == [
        ("stuck", task["instruction"])
    ]


def test_continue_carries_on_from_the_check_in_and_starts_the_count_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, _ = _check_in(fake_openai, rpc)
    _searches(fake_openai, "globex 1", "globex 2")
    fake_openai.reply("Checkpoint: two searches on Globex.")
    fake_openai.reply("Globex's head of sales is Dana.")

    accepted = rpc.call("task.continue", {"task_id": _task(rpc, session_id)["id"]})
    rpc.events_until_complete(session_id=session_id)
    events = rpc.events_until_complete(session_id=session_id)

    assert accepted["accepted"]
    # Continue answers the Check-in's question, as Hermes's rep sends "continue".
    resumed = conversation(fake_openai.requests[6])
    assert resumed[-1] == {"type": "message", "role": "user", "content": "Keep going."}
    assert resumed[-2]["role"] == "assistant" and CHECK_IN in str(resumed[-2])
    shown = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert [m["role"] for m in shown][-3:] == ["atlas", "rep", "atlas"]
    assert "Keep going." in str(shown[-2])
    assert _last_said(fake_openai.requests[8]) == GRACE_REQUEST
    assert events[-1]["payload"]["text"] == "Globex's head of sales is Dana."
    task = _task(rpc, session_id)
    assert task["status"] == "completed"
    assert len(rpc.call("task.list", {"session_id": session_id})["tasks"]) == 1


def test_a_reply_in_the_chat_continues_the_checked_in_task_with_its_direction(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, _ = _check_in(fake_openai, rpc)
    checked_in = _task(rpc, session_id)
    fake_openai.reply("Understood: Series B only, so Globex is out. Done.")

    events = rpc.submit(session_id, "Keep going, but only Series B companies")

    assert events[-1]["payload"]["text"] == "Understood: Series B only, so Globex is out. Done."
    tasks = rpc.call("task.list", {"session_id": session_id})["tasks"]
    assert [task["id"] for task in tasks] == [checked_in["id"]]
    assert tasks[0]["status"] == "completed"
    assert "Keep going, but only Series B companies" in task_note(fake_openai.requests[-1])


def test_a_task_below_its_check_in_count_keeps_checkpointing_quietly(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 2\n  check_in_calls: 5\n")
    _searches(fake_openai, "acme 1", "acme 2")
    fake_openai.reply("Checkpoint: two searches on Acme.")
    _searches(fake_openai, "acme 3", "acme 4")
    fake_openai.reply("Checkpoint: four searches on Acme.")
    fake_openai.reply("Acme has no record here.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Research Acme")
    rpc.events_until_complete(session_id=session_id)
    events = rpc.events_until_complete(session_id=session_id)

    assert _last_said(fake_openai.requests[5]) == GRACE_REQUEST
    assert events[-1]["payload"]["text"] == "Acme has no record here."
    assert _task(rpc, session_id)["status"] == "completed"


def _poll(rpc: Rpc, done: Callable[[Json], bool]) -> Json:
    """The routine's execution card once `done` holds of it, within `HANG_GUARD`."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and done(cards[0]):
            card: Json = cards[0]
            return card
        assert time.monotonic() < deadline, cards
        time.sleep(0.02)


def test_a_routine_that_checks_in_shows_on_approvals_and_continue_resumes_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _searches(fake_openai, "pipeline 1", "pipeline 2")
    fake_openai.reply("Checkpoint: two pipeline searches.")
    _searches(fake_openai, "pipeline 3", "pipeline 4")
    fake_openai.reply(CHECK_IN)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Monday pipeline",
            "instruction": "Review my pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    started = rpc.call("routine.run", {"routine_id": routine["id"]})

    card = _poll(rpc, lambda card: card["task"]["wait_reason"] == "check-in")

    assert card["id"] == started["task_id"]
    assert card["task"]["result"] == CHECK_IN
    listed = rpc.call("task.list", {"task_id": card["id"]})["tasks"]
    assert listed[0]["checkpoint"] == CHECK_IN
    notices = rpc.call("notification.claim", {"device_id": "routine-check-in"})["notifications"]
    assert [(notice["kind"], notice["heading"]) for notice in notices] == [("stuck", card["title"])]
    fake_openai.reply("Pipeline reviewed: three quiet deals.")
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"]
    done = _poll(rpc, lambda card: card["task"]["status"] == "completed")
    assert done["task"]["result"] == "Pipeline reviewed: three quiet deals."


def test_a_compose_task_checks_in_and_the_next_press_carries_on(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _searches(fake_openai, "acme 1", "acme 2")
    fake_openai.reply("Checkpoint: two searches on Acme.")
    _searches(fake_openai, "acme 3", "acme 4")
    fake_openai.reply(CHECK_IN)
    fake_openai.reply("Done: Acme's head of sales is Dana.")
    screen = {"app": "Google Chrome", "title": "Inbox (2) - Gmail"}

    rpc.call("compose.submit", {"instruction": "Research Acme", "screen": screen})
    assert rpc.events_until_complete()[-1]["payload"]["status"] == "yielded"
    checked_in = rpc.events_until_complete()
    rpc.call("compose.submit", {"instruction": "Yes, keep going", "screen": screen})
    finished = rpc.events_until_complete()

    said = checked_in[-1]["payload"]
    assert (said["status"], said["text"], said["error"]) == ("complete", CHECK_IN, None)
    assert said["checked_in"] is True
    assert finished[-1]["payload"]["checked_in"] is False
    assert finished[-1]["payload"]["text"] == "Done: Acme's head of sales is Dana."
    tasks = rpc.call("task.list")["tasks"]
    assert len(tasks) == 1 and tasks[0]["status"] == "completed"


def test_a_second_check_in_after_continue_notifies_again(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id, _ = _check_in(fake_openai, rpc)
    rpc.call("notification.claim", {"device_id": "check-in"})
    _searches(fake_openai, "globex 1", "globex 2")
    fake_openai.reply("Checkpoint: two searches on Globex.")
    _searches(fake_openai, "globex 3", "globex 4")
    fake_openai.reply("Globex: four searches, nothing yet. Keep going?")

    rpc.call("task.continue", {"task_id": _task(rpc, session_id)["id"]})
    rpc.events_until_complete(session_id=session_id)
    rpc.events_until_complete(session_id=session_id)

    assert _task(rpc, session_id)["wait_reason"] == "check-in"
    notices = rpc.call("notification.claim", {"device_id": "check-in"})["notifications"]
    assert [notice["kind"] for notice in notices] == ["stuck"]
