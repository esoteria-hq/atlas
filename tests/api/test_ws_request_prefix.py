"""Every request is the last one plus what happened since
(docs/adr/2026-10-22-the-conversation-is-written-once.md): within a session, `instructions` is
the frozen system prompt, unchanged, and each request's input starts with the whole of the
previous request's input, its Task notes where they were written. That is what lets OpenAI's
prompt cache serve all of it (live 2026-10-21 a note rebuilt after the history on every call kept
it to 13K of up to 132K tokens)."""

from typing import Any

from atlas.harness import session_context
from atlas.harness.budget import GRACE_REQUEST
from atlas.harness.prompt_text import TODO_REMINDER
from tests.api.rpc import Rpc
from tests.api.woken_runs import tell
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent, task_note

type Json = dict[str, Any]


def _todos(*items: tuple[str, str], revision: int = 0) -> ToolCall:
    return ToolCall(
        "TodoWrite",
        {
            "action": "update",
            "expected_revision": revision,
            "items": [{"id": id, "text": id.title(), "status": status} for id, status in items],
        },
    )


def _assert_each_request_extends_the_last(requests: list[Json]) -> None:
    for before, after in zip(requests, requests[1:], strict=False):
        assert prompt_sent(after) == prompt_sent(before)
        sent = before["input"]
        # A private checkpoint's request goes after the history, never stored, so never resent.
        if GRACE_REQUEST.split(":")[0] in str(sent[-1].get("content", "")):
            sent = sent[:-1]
        assert after["input"][: len(sent)] == sent
    for request in requests:
        # The session context is the first developer message; every other one is a Task note.
        notes = [
            item
            for item in request["input"]
            if item.get("role") == "developer"
            and not str(item.get("content")).startswith(session_context.OPEN)
        ]
        assert notes and all("[CURRENT TASK]" in note["content"] for note in notes)
        assert "[CURRENT TASK]" not in prompt_sent(request)


def test_a_chat_with_tools_a_memory_change_and_a_reminder_extends_every_request(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply(_todos(("acme", "pending"), ("globex", "pending")))
    fake_openai.reply("Started on both.")
    fake_openai.reply(_todos(("acme", "completed"), ("globex", "cancelled"), revision=1))
    fake_openai.reply("Acme is done; I dropped Globex.")
    rpc.submit(session_id, "Research Acme and Globex")
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {
                "action": "write",
                "section": "Preferences",
                "fact": "Copy my manager on every email.",
            },
        )
    )
    fake_openai.reply("Saved: I'll cc your manager.")
    fake_openai.reply("Noted for the Acme email.")

    rpc.submit(session_id, "Always cc my manager from now on")
    rpc.submit(session_id, "Draft the Acme follow-up")

    requests = fake_openai.requests
    assert len(requests) == 8
    _assert_each_request_extends_the_last(requests)
    assert TODO_REMINDER in task_note(requests[3])
    # Written once, when asked, and never sent again.
    assert str(requests[-1]["input"]).count(TODO_REMINDER[:60]) == 1
    assert "Copy my manager on every email." in task_note(requests[-1])
    assert "Copy my manager on every email." not in requests[-1]["input"][-1]["content"]
    assert "Copy my manager on every email." not in prompt_sent(requests[-1])


def test_a_subagent_batch_extends_the_parents_requests_and_the_childs_own(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    child = Hold()

    def delegated(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Analyze renewal terms",
            },
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(child, ToolCall("SearchPastChats", {"query": "renewal"}), when=delegated)
    fake_openai.reply("Renewal is annual.", when=delegated)
    fake_openai.reply(tell("The child found an annual renewal."))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate renewal analysis and report its findings")
    child.wait_reached()
    child.release()
    rpc.events_until_complete()

    parents = [body for body in fake_openai.requests if not delegated(body)]
    children = [body for body in fake_openai.requests if delegated(body)]
    assert len(parents) == 3 and len(children) == 2
    _assert_each_request_extends_the_last(parents)
    _assert_each_request_extends_the_last(children)
    assert "Renewal is annual." in task_note(parents[-1])


def test_a_checkpoint_and_the_resumed_quantum_extend_every_request(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas import paths

    paths.config_file().write_text("execution:\n  iterations: 1\n")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply("Checked prior records. Next: inspect the renewal date.")
    final = Hold()
    fake_openai.reply(final, "Acme renews in March.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme's renewal")
    final.wait_reached()
    final.release()
    rpc.events_until_complete()

    requests = fake_openai.requests
    assert len(requests) == 3
    _assert_each_request_extends_the_last(requests)
    assert requests[1]["tools"] == requests[0]["tools"]
    assert requests[1]["tool_choice"] == "none"
