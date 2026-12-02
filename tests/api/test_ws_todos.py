"""Task-local checklists through the real engine socket and model tool dispatch."""

from pathlib import Path

import pytest

from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent, task_note, task_state

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_a_task_saves_and_exposes_its_checklist_without_changing_completion(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    {
                        "id": "read",
                        "text": "Read accounts",
                        "status": "completed",
                        "note": "Read the input.",
                    },
                    {"id": "report", "text": "Write reports", "status": "pending"},
                ],
            },
        )
    )
    fake_openai.reply("Progress retained.")
    fake_openai.reply("Reports are still to write; the list keeps them pending.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research accounts and write reports")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    page = rpc.call("task.todos", {"task_id": task["id"]})
    assert page["revision"] == 1, task
    assert [(item["id"], item["status"]) for item in page["items"]] == [
        ("read", "completed"),
        ("report", "pending"),
    ]
    assert task["todos"]["total"] == 2
    assert task["status"] == "completed"


def test_updates_preserve_other_items_and_noops_preserve_revision(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    original = {"id": "read", "text": "Read accounts", "status": "completed", "note": "Read input"}
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    original,
                    {"id": "write", "text": "Write report", "status": "pending"},
                ],
            },
        )
    )
    changed = {"id": "write", "text": "Write report", "status": "blocked", "note": "Missing file"}
    fake_openai.reply(
        ToolCall("TodoWrite", {"action": "update", "expected_revision": 1, "items": [changed]})
    )
    fake_openai.reply(
        ToolCall("TodoWrite", {"action": "update", "expected_revision": 2, "items": [changed]})
    )
    fake_openai.reply("Waiting for the file.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read the accounts and write a report")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    page = rpc.call("task.todos", {"task_id": task["id"]})
    assert page["revision"] == 2
    assert page["items"] == [original, changed]


def test_bad_batches_never_erase_progress(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    kept = {"id": "read", "text": "Read accounts", "status": "completed", "note": "Read input"}
    done = {"id": "read", "content": "Read accounts", "status": "completed", "note": "Read input"}
    fake_openai.reply(ToolCall("TodoWrite", {"merge": True, "todos": [done]}))
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "merge": True,
                "todos": [
                    {"id": "write", "content": "Write report", "status": "pending"},
                    {"id": "bad", "content": "Invalid status", "status": "verified"},
                ],
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "merge": True,
                "todos": [{"id": "read", "content": "Read accounts", "status": "pending"}],
            },
        )
    )
    fake_openai.reply(ToolCall("TodoWrite", {"todos": [done]}))
    fake_openai.reply("The retained progress is unchanged.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Read accounts then make a report")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    page = rpc.call("task.todos", {"task_id": task["id"]})
    assert page["revision"] == 1
    assert page["items"] == [kept]
    errors = [
        e["payload"]["summary"]
        for e in events
        if e["type"] == "tool.complete" and not e["payload"]["ok"]
    ]
    assert len(errors) == 3
    # "Choose pending, in_progress, …" names a field's values, words for the model: not shown.
    assert errors[0] == ""
    assert "Explain why" in errors[1]
    assert "merge" in errors[2]


def test_merge_false_replaces_the_list_and_an_old_shaped_call_still_merges(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    first = {"id": "read", "content": "Read accounts", "status": "in_progress"}
    second = {"id": "write", "content": "Write report", "status": "pending"}
    fake_openai.reply(ToolCall("TodoWrite", {"merge": True, "todos": [first, second]}))
    fake_openai.reply(ToolCall("TodoWrite", {"merge": False, "todos": [second]}))
    old = {"id": "send", "text": "Send it", "status": "pending"}
    fake_openai.reply(
        ToolCall("todo_list", {"action": "update", "expected_revision": 2, "items": [old]})
    )
    fake_openai.reply("Planned.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read accounts then make a report")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    page = rpc.call("task.todos", {"task_id": task["id"]})

    assert [item["id"] for item in page["items"]] == ["write", "send"]
    assert page["revision"] == 3


def test_current_checklist_is_fresh_context_independent_of_old_tool_output(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    {"id": "read", "text": "Read accounts", "status": "pending"},
                ],
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 1,
                "items": [
                    {
                        "id": "read",
                        "text": "Read accounts",
                        "status": "completed",
                        "note": "Read input",
                    },
                    {"id": "write", "text": "Write report", "status": "in_progress"},
                ],
            },
        )
    )
    fake_openai.reply("Working on the report.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read accounts and make a report")
    context = task_note(fake_openai.requests[-1])
    assert '"todos":' in context
    assert '"revision": 2' in context
    active = context.split('"todos":', 1)[1]
    assert '"text": "Write report"' in active
    assert '"text": "Read accounts"' not in active


def test_checklists_are_bounded_paged_and_credentials_are_redacted(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:

    records = [
        {"id": str(i), "text": f"Account {i}", "status": "pending", "note": ""} for i in range(200)
    ]
    records[0]["note"] = 'password="hunter2" Bearer private-token'
    for revision in range(4):
        fake_openai.reply(
            ToolCall(
                "TodoWrite",
                {
                    "action": "update",
                    "expected_revision": revision,
                    "items": records[revision * 50 : (revision + 1) * 50],
                },
            )
        )
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 4,
                "items": [{"id": "overflow", "text": "Too many", "status": "pending"}],
            },
        )
    )
    fake_openai.reply("Checklist retained.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Track account research in batches")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    page = rpc.call("task.todos", {"task_id": task["id"], "offset": 150})
    assert page["offset"] == 150
    assert page["revision"] == 4
    assert page["total"] == 200
    assert len(page["items"]) == 50 and page["next_offset"] is None
    first = rpc.call("task.todos", {"task_id": task["id"]})
    assert first["next_offset"] == 50
    assert "hunter2" not in str(first) and "private-token" not in str(first)
    assert "[REDACTED]" in first["items"][0]["note"]
    history = rpc.call("session.history", {"session_id": session})
    for output in (events, history, fake_openai.requests[-1]):
        assert "hunter2" not in str(output) and "private-token" not in str(output)
    snapshot = task_state(fake_openai.requests[-1])["todos"]
    assert len(snapshot["items"]) == 8
    assert snapshot["counts"]["pending"] == 200


def test_simple_requests_skip_checklists_and_new_tasks_continue_the_newest(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    {"id": "research", "text": "Research accounts", "status": "completed"},
                ],
            },
        )
    )
    fake_openai.reply("Research finished.")
    fake_openai.reply("Hello.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research the accounts")
    rpc.submit(session, "Hello")
    tasks = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (
        next(t for t in tasks if t["instruction"] == "Research the accounts")["todos"]["total"] == 1
    )
    assert next(t for t in tasks if t["instruction"] == "Hello")["todos"]["total"] == 1
    assert len(fake_openai.requests) == 3
    assert '"todos": {"revision": 1, "total": 1' in task_note(fake_openai.requests[-1])


def test_duplicate_ids_and_missing_reopening_reasons_reject_the_entire_batch(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    done = {"id": "read", "text": "Read accounts", "status": "completed", "note": "Read input"}
    fake_openai.reply(
        ToolCall("TodoWrite", {"action": "update", "expected_revision": 0, "items": [done]})
    )
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 1,
                "items": [
                    {"id": "other", "text": "A", "status": "pending"},
                    {"id": "other", "text": "B", "status": "pending"},
                ],
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 1,
                "items": [
                    {
                        "id": "read",
                        "text": "Read revised accounts",
                        "status": "pending",
                        "note": "Rep changed inputs",
                    },
                ],
            },
        )
    )
    fake_openai.reply("Reading the revised input.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read the accounts")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    page = rpc.call("task.todos", {"task_id": task["id"]})
    assert page["revision"] == 2 and page["total"] == 1
    assert page["items"][0]["note"] == "Rep changed inputs"


def test_stop_during_an_update_candidate_preserves_the_previous_list(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:

    done = {"id": "read", "text": "Read accounts", "status": "completed", "note": "Read input"}
    fake_openai.reply(
        ToolCall("TodoWrite", {"action": "update", "expected_revision": 0, "items": [done]})
    )
    closing = Hold()
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 1,
                "items": [
                    {"id": "write", "text": "Write report", "status": "in_progress"},
                ],
            },
        ),
        closing=closing,
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call(
        "prompt.submit", {"session_id": session, "text": "Research accounts then make reports"}
    )
    closing.wait_reached()
    rpc.call("session.interrupt", {"session_id": session})
    closing.release()
    rpc.events_until_complete()
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    page = rpc.call("task.todos", {"task_id": task["id"]})
    assert task["status"] == "stopped"
    assert page["revision"] == 1 and page["items"] == [done]


def test_checklist_is_restored_after_engine_restart_without_another_rep_request(
    fake_openai: FakeOpenAI,
) -> None:
    from atlas.api.app import create_app
    from tests.api.rep_client import rep_client

    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    {"id": "write", "text": "Write report", "status": "in_progress"},
                ],
            },
        )
    )
    held = Hold()
    fake_openai.reply(held, "Unfinished reply")
    with (
        rep_client(
            create_app(openai=fake_openai.client(), learn_your_voice=False, restart_within=0)
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "Write the account report"})
        held.wait_reached()
        task_id = rpc.call("task.list", {"session_id": session})["tasks"][0]["id"]
    resumed = Hold()
    fake_openai.reply(resumed, "Report work restored.")
    with (
        rep_client(
            create_app(openai=fake_openai.client(), learn_your_voice=False, restart_within=0)
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("session.resume", {"session_id": session})
        resumed.wait_reached()
        resumed.release()
        rpc.events_until_complete()
        page = rpc.call("task.todos", {"task_id": task_id})
        assert page["revision"] == 1
        assert page["items"][0]["status"] == "in_progress"
        assert '"text": "Write report"' in task_note(fake_openai.requests[-1])


def test_quantum_yield_and_compaction_restore_the_same_checklist(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD
    from tests.fakes.side_calls import is_compression_call

    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 1\n")
    fake_openai.reply(
        LONG_BRIEF,
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    {"id": "read", "text": "Read accounts", "status": "completed"},
                    {"id": "write", "text": "Write report", "status": "in_progress"},
                ],
            },
        ),
        usage=PAST_THE_THRESHOLD,
    )
    fake_openai.reply("Historical research.", when=is_compression_call)
    fake_openai.reply("Continue report writing.")
    fake_openai.reply("Report ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read accounts and write the report")
    rpc.events_until_complete()
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["checkpoint_generation"] == 1
    assert task["todos"]["revision"] == 1
    assert '"text": "Write report"' in task_note(fake_openai.requests[-1])
    assert task["status"] == "completed"


def test_corrections_keep_saved_completed_progress_and_reconcile_remaining_items(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:

    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    {"id": "read", "text": "Read input", "status": "completed"},
                    {"id": "send", "text": "Send report", "status": "pending"},
                ],
            },
        )
    )
    hold = Hold()
    fake_openai.reply(hold, "Old direction")
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 1,
                "items": [
                    {
                        "id": "send",
                        "text": "Send report",
                        "status": "cancelled",
                        "note": "Rep wants a draft",
                    }
                ],
            },
        )
    )
    fake_openai.reply("Draft only.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Read input and send report"})
    hold.wait_reached()
    answer = correct_while_held(rpc, session, "Actually, draft only; do not send", hold, handed)
    rpc.events_until_complete()
    assert answer["status"] == "steered"
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert [(item["id"], item["status"]) for item in task["todos"]["items"]] == [
        ("read", "completed"),
        ("send", "cancelled"),
    ]
    assert "Actually, draft only; do not send" in task_note(fake_openai.requests[-1])


def test_routine_checklists_are_per_occurrence_and_do_not_change_quiet_memory(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.api.test_routine_memory import completed, saved

    routine = saved(rpc)
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [{"id": "review", "text": "Review funding", "status": "completed"}],
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateRoutineProgress",
            {
                "action": "update",
                "quiet": True,
                "processed_items": ["news-1"],
            },
        )
    )
    fake_openai.reply("Nothing relevant changed.")
    first_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert completed(rpc, first_id)["todos"]["total"] == 1
    assert (
        rpc.call("execution.get", {"task_id": first_id})["card"]["task"]["todos"]["revision"] == 1
    )
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    fake_openai.reply("Still nothing changed.")
    second_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert completed(rpc, second_id)["todos"] is None
    assert rpc.call("routine.list")["routines"][0]["memory"]["progress"]["processed_items"] == [
        "news-1"
    ]


def test_meeting_tasks_can_save_the_same_shared_checklist(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.api.meeting_questions import ask_about_meeting
    from tests.api.test_meeting_recordings import register

    _, meeting = register(rpc)
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [{"id": "review", "text": "Review call evidence", "status": "completed"}],
            },
        )
    )
    fake_openai.reply("Call reviewed.")
    ask_about_meeting(rpc, {"meeting_id": meeting, "text": "Review the call evidence"})
    task = rpc.call("task.list")["tasks"][0]
    assert task["todos"]["items"][0]["text"] == "Review call evidence"


def test_a_subagent_keeps_no_checklist_so_it_cannot_overwrite_the_parents(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.api.test_routine_memory import completed

    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [{"id": "parent", "text": "Prepare report", "status": "in_progress"}],
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Read annual renewal terms",
            },
        )
    )
    fake_openai.reply("Handed off.")

    def child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [{"id": "child", "text": "Read terms", "status": "completed"}],
            },
        ),
        when=child,
    )
    fake_openai.reply("Annual renewal.", when=child)
    fake_openai.reply("Report ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate renewal reading and prepare report")
    listed = rpc.call("task.list")["tasks"]
    parent = next(task for task in listed if task["session_id"] == session)
    child_id = next(t["id"] for t in listed if t["parent_id"] == parent["id"])
    completed(rpc, child_id)
    listed = rpc.call("task.list")["tasks"]
    parent = next(task for task in listed if task["session_id"] == session)
    child_task = next(task for task in listed if task["parent_id"] == parent["id"])
    # The to-do list is the main agent's, as Grok Bot's helpers lack TodoWrite: the Subagent's
    # call is refused and the parent's list stays as it was.
    assert [item["id"] for item in parent["todos"]["items"]] == ["parent"]
    assert not child_task.get("todos") or not child_task["todos"]["items"]


def test_stopped_checklist_calls_are_redacted_before_retaining_or_emitting_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:

    hold = Hold()
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [{"id": "read", "text": 'Read password="hunter2"', "status": "pending"}],
            },
        ),
        hold,
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Research the account"})
    hold.wait_reached()
    rpc.call("session.interrupt", {"session_id": session})
    events = rpc.events_until_complete()
    history = rpc.call("session.history", {"session_id": session})
    assert any(event["type"] == "tool.start" for event in events)
    for output in (events, history):
        assert "hunter2" not in str(output)
        assert "[REDACTED]" in str(output)
    fake_openai.reply("Ready.")
    rpc.submit(session, "Continue")
    assert "hunter2" not in str(fake_openai.requests[-1])
