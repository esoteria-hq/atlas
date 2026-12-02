"""A chat that sets a routine up confirms it, and nothing about the routine's runs comes back to it:
what a run found reaches Approvals only
(docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md)."""

import time

from tests.api.routine_tool_calls import creates
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

_KOFI = "Kofi replied at 2:05 pm and confirmed the 4-5 November visit."


def _said_by_atlas(rpc: Rpc, session_id: str) -> list[str]:
    """Each Atlas reply in the chat, its words joined."""
    messages = rpc.call("session.history", {"session_id": session_id})["messages"]
    return [
        "".join(part.get("text", "") for part in message["parts"] if part["kind"] == "text")
        or message["text"]
        for message in messages
        if message["role"] == "atlas"
    ]


def _settled(rpc: Rpc, task_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] in {"completed", "failed", "waiting"}:
            return card
        assert time.monotonic() < deadline, card
        time.sleep(0.02)


def _watch_saved_in_chat(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """The user asks a chat to tell them when Kofi replies and Atlas saves the routine: the chat
    and the routine."""
    creates(
        fake_openai,
        {
            "name": "Kofi reply watch",
            "instruction": "Tell me when Kofi replies to the visit thread.",
            "schedule": "*/15 * * * *",
        },
    )
    fake_openai.reply("Saved; I'll tell you here when Kofi replies.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Tell me when Kofi replies")
    [routine] = rpc.call("routine.list")["routines"]
    return session, routine["id"]


def _on_approvals(rpc: Rpc, task_id: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while task_id not in [card["id"] for card in rpc.call("execution.list")["cards"]]:
        assert time.monotonic() < deadline, "the card never reached Approvals"
        time.sleep(0.05)


def test_what_a_watch_found_reaches_approvals_and_nothing_of_it_comes_to_its_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, routine_id = _watch_saved_in_chat(fake_openai, rpc)
    assert _said_by_atlas(rpc, session) == ["Saved; I'll tell you here when Kofi replies."]
    fake_openai.reply(_KOFI)

    run = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]

    assert _settled(rpc, run)["task"]["status"] == "completed"
    _on_approvals(rpc, run)
    time.sleep(0.5)
    assert _said_by_atlas(rpc, session) == ["Saved; I'll tell you here when Kofi replies."]
