"""One reminder before the final answer (Hermes's stop gate, deepagents' plan hygiene): a reply that
would end a run while its task's to-do list still has pending or in-progress items is kept as
written, and one more call asks Atlas to settle every item; the answer after that ends the run
(docs/adr/2026-10-14-to-do-lists-continue-across-a-session.md)."""

from pathlib import Path

import pytest

from atlas.harness.prompt_text import TODO_REMINDER
from tests.api.cloud_computers import name_cloud_computer
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, task_note

# Files named on MEDIA lines, as a chat without SendToUser names them; a chat that talks
# through SendToUser attaches them instead
# (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def _todos(*items: tuple[str, str], revision: int = 0) -> ToolCall:
    return ToolCall(
        "TodoWrite",
        {
            "action": "update",
            "expected_revision": revision,
            "items": [{"id": id, "text": id.title(), "status": status} for id, status in items],
        },
    )


def _history(rpc: Rpc, session_id: str) -> list[Json]:
    messages: list[Json] = rpc.call("session.history", {"session_id": session_id})["messages"]
    return messages


def test_open_items_get_one_reminder_and_the_answer_before_it_stays(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_todos(("acme", "pending"), ("globex", "pending")))
    fake_openai.reply("All done.")
    fake_openai.reply(_todos(("acme", "completed"), ("globex", "cancelled"), revision=1))
    fake_openai.reply("Acme is done; I dropped Globex.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Research Acme and Globex")

    reminded, after = fake_openai.requests[2], fake_openai.requests[3]
    assert task_note(reminded).endswith(TODO_REMINDER)
    # The reminder is written once, with the call it asks, and never sent again.
    assert str(after["input"]).count(TODO_REMINDER[:60]) == 1
    assert events[-1]["payload"]["text"] == "Acme is done; I dropped Globex."
    shown = _history(rpc, session_id)
    assert [message["role"] for message in shown] == ["rep", "atlas"]
    assert [part["text"] for part in shown[1]["parts"] if part["kind"] == "text"] == [
        "All done.",
        "Acme is done; I dropped Globex.",
    ]
    assert TODO_REMINDER not in str(shown)


def test_the_answer_after_the_reminder_ends_the_run_whatever_the_list_says(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_todos(("acme", "in_progress")))
    fake_openai.reply("Done.")
    fake_openai.reply("Acme is still going; I'll finish it next time.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Research Acme")

    assert len(fake_openai.requests) == 3
    assert events[-1]["payload"]["status"] == "complete"
    assert events[-1]["payload"]["text"] == "Acme is still going; I'll finish it next time."


def test_no_reminder_on_a_quantums_last_call_which_would_only_yield_it(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 2\n")
    fake_openai.reply(_todos(("acme", "pending")))
    fake_openai.reply("Acme is next.")

    events = rpc.submit(rpc.call("session.create")["session_id"], "Research Acme")

    assert len(fake_openai.requests) == 2
    assert events[-1]["payload"]["status"] == "complete"


def test_a_stop_just_after_the_answer_keeps_it_and_sends_no_reminder(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    closing = Hold()
    fake_openai.reply(_todos(("acme", "pending")))
    fake_openai.reply("All done.", closing=closing)
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Research Acme"})

    closing.wait_reached()
    rpc.call("session.interrupt", {"session_id": session_id})
    closing.release()
    events = rpc.events_until_complete()

    assert len(fake_openai.requests) == 2
    assert events[-1]["payload"]["text"] == "All done."


def test_a_correction_during_the_reminder_takes_its_place(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply(_todos(("acme", "pending")))
    fake_openai.reply("All done.")
    fake_openai.reply(hold, "Acme is still to do.")
    fake_openai.reply("Globex it is.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Research Acme"})

    hold.wait_reached()
    answer = correct_while_held(rpc, session_id, "Actually, Globex", hold, handed)
    events = rpc.events_until_complete()

    # The reminded call finished first; the next call reads the correction, not the reminder.
    assert answer["status"] == "steered"

    assert task_note(fake_openai.requests[2]).endswith(TODO_REMINDER)
    assert TODO_REMINDER not in task_note(fake_openai.requests[3])
    assert events[-1]["payload"]["text"] == "Globex it is."


def test_the_answer_before_the_reminder_keeps_its_files_and_stands_when_nothing_follows(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/acme.pdf", b"%PDF acme")
    held = "The Acme brief is ready.\n\nMEDIA:work/acme.pdf"
    fake_openai.reply(_todos(("acme", "pending")))
    fake_openai.reply(held)
    fake_openai.reply("")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Write the Acme brief")

    assert events[-1]["payload"]["text"] == held
    files = rpc.call("artifact.list")["files"]
    assert [(f["name"], f["source_path"]) for f in files] == [("acme.pdf", "work/acme.pdf")]
