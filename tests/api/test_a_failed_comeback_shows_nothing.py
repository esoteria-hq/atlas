"""A Comeback that failed, or was let go, before it showed the user anything leaves its chat as it
was: no reply and no "Didn't finish" job, since nobody asked for that turn and its retry or the
item's stuck card carries the failure; a click's wake that failed still shows
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from datetime import datetime
from typing import Any

import pytest

from atlas import config
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    ended,
    is_comeback,
    turn_of,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _chat(rpc: Rpc, session: str) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """The chat as the desktop reads it: its history, and its job (each task's id and status)."""
    shown = rpc.call("session.history", {"session_id": session})["messages"]
    job = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
    return shown, [(task["id"], task["status"]) for task in job]


def test_a_comeback_that_failed_leaves_its_chat_as_it_was(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    before = _chat(rpc, session)

    def fails(now: datetime, comebacks: int) -> None:
        fake_openai.fail(400, "invalid_request_error", when=is_comeback)
        clock.now = now
        wait_until(lambda: len(check_rows(item)) == comebacks and ended(item))
        turn = turn_of(item)
        assert turn is not None and turn.status == "failed"

    fails(at(9, 5), 1)
    assert _chat(rpc, session) == before
    fails(at(9, 21), 2)
    assert _chat(rpc, session) == before
    assert [c for c in rpc.call("execution.list")["cards"] if c["open_item_id"] == item]
