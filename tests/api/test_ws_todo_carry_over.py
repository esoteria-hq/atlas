"""The To-do list continues across a session (Hermes's `_hydrate_todo_store`, commit 517b5e1): a new
Task in a session starts from the session's newest list, done items included, with a revision of
its own (docs/adr/2026-10-14-to-do-lists-continue-across-a-session.md). Hermes's restore cases
(`tests/agent/test_run_agent.py`: no list in history, the newest list wins) as socket scenarios."""

from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note


def _todos(revision: int, *items: tuple[str, str, str]) -> ToolCall:
    return ToolCall(
        "TodoWrite",
        {
            "action": "update",
            "expected_revision": revision,
            "items": [
                {"id": id, "text": id.title(), "status": status, "note": note}
                for id, status, note in items
            ],
        },
    )


def _items(rpc: Rpc, task: Json) -> list[tuple[str, str]]:
    page = rpc.call("task.todos", {"task_id": task["id"]})
    return [(item["id"], item["status"]) for item in page["items"]]


def _tasks(rpc: Rpc, session_id: str, *asked: str) -> list[Json]:
    """The session's Tasks, one for each message the rep `asked`, in that order."""
    tasks: list[Json] = rpc.call("task.list", {"session_id": session_id})["tasks"]
    return [next(task for task in tasks if task["instruction"] == text) for text in asked]


def test_now_do_the_other_one_continues_the_same_list_with_its_done_items(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        _todos(0, ("acme", "completed", ""), ("globex", "blocked", "Waiting for the rep."))
    )
    fake_openai.reply("Acme is done; Globex waits for you.")
    fake_openai.reply(_todos(1, ("globex", "completed", "Researched after the rep's go-ahead.")))
    fake_openai.reply("Globex is done too.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Research Acme and Globex")
    rpc.submit(session_id, "Now do Globex")

    first, second = _tasks(rpc, session_id, "Research Acme and Globex", "Now do Globex")
    continued = task_note(fake_openai.requests[2])
    assert '"todos": {"revision": 1, "total": 2' in continued
    assert '"id": "globex", "text": "Globex", "status": "blocked"' in continued
    assert second["todos"]["counts"]["completed"] == 2
    assert _items(rpc, second) == [("acme", "completed"), ("globex", "completed")]
    assert _items(rpc, first) == [("acme", "completed"), ("globex", "blocked")]


def test_a_session_without_a_list_starts_the_next_task_without_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello.")
    fake_openai.reply("Hi again.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hello")
    rpc.submit(session_id, "Hello again")

    assert [task["todos"] for task in _tasks(rpc, session_id, "Hello", "Hello again")] == [
        None,
        None,
    ]
    assert '"todos": null' in task_note(fake_openai.requests[-1])


def test_the_newest_list_continues_and_each_list_keeps_its_own_history(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_todos(0, ("acme", "completed", "")))
    fake_openai.reply("Acme is done.")
    fake_openai.reply(_todos(1, ("globex", "completed", "")))
    fake_openai.reply("Globex is done.")
    fake_openai.reply("Both are done.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Research Acme")
    rpc.submit(session_id, "Now Globex")
    rpc.submit(session_id, "Anything left?")

    first, second, third = _tasks(rpc, session_id, "Research Acme", "Now Globex", "Anything left?")
    assert _items(rpc, first) == [("acme", "completed")]
    assert _items(rpc, second) == [("acme", "completed"), ("globex", "completed")]
    assert _items(rpc, third) == [("acme", "completed"), ("globex", "completed")]
    assert third["todos"]["revision"] == 1
