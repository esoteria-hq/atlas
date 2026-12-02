"""A chat's to-do list beside its question: a run that ends on the user's question gets no
reminder to settle its list, and the user's answer carries on the step that waited on it. A chat
asks with SendToUser's widget (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md)."""

from atlas.harness.prompt_text import TODO_REMINDER
from tests.api.rpc import Rpc
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, task_state


def _todos(*items: tuple[str, str], revision: int = 0) -> ToolCall:
    return ToolCall(
        "TodoWrite",
        {
            "action": "update",
            "expected_revision": revision,
            "items": [{"id": id, "text": id.title(), "status": status} for id, status in items],
        },
    )


def test_no_reminder_when_the_list_is_settled_or_the_run_asks_the_rep(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_todos(("acme", "completed"), ("globex", "blocked")))
    fake_openai.reply("Acme is done; Globex is blocked on access.")
    fake_openai.reply(_todos(("initech", "pending")))
    fake_openai.reply(ask("Which Initech office?", ["Austin", "Boston"]))

    rpc.submit(rpc.call("session.create")["session_id"], "Research Acme and Globex")
    rpc.submit(rpc.call("session.create")["session_id"], "Research Initech")

    assert len(fake_openai.requests) == 4
    assert all(TODO_REMINDER not in str(request["input"]) for request in fake_openai.requests)


def test_the_users_answer_carries_on_the_step_that_waited_on_it_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-10-21 a step read "blocked: Akash's choice is needed" for 25 minutes after he
    # answered, until the model got round to updating its own list.
    blocked = {
        "id": "target",
        "text": "Choose who to reach first",
        "status": "blocked",
        "note": "The user's choice is needed.",
    }
    draft = {"id": "draft", "text": "Draft the first email", "status": "pending"}
    fake_openai.reply(
        ToolCall(
            "TodoWrite", {"action": "update", "expected_revision": 0, "items": [blocked, draft]}
        )
    )
    fake_openai.reply(ask("Who should I reach first?", ["Founders", "Sales leads"]))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Do outreach for me")
    held = Hold()
    fake_openai.reply(held, "Founders it is.")

    rpc.call("prompt.submit", {"session_id": session, "text": "Founders"})
    held.wait_reached()

    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    page = rpc.call("task.todos", {"task_id": task["id"]})
    sent = task_state(fake_openai.requests[-1])["todos"]["items"]
    held.release()
    rpc.events_until_complete()
    assert [(item["id"], item["status"]) for item in page["items"]] == [
        ("target", "in_progress"),
        ("draft", "pending"),
    ]
    assert page["items"][0]["note"] == (
        "You answered; carrying on. It was held up on: Your choice is needed."
    )
    assert [(item["id"], item["status"]) for item in sent] == [
        ("target", "in_progress"),
        ("draft", "pending"),
    ]
