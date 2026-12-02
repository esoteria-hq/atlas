"""Atlas asks an invited guest in a chat of its own on day 2 and day 6 of their free week, once
each, through a turn of its own there that speaks with SendToUser; the guest's first reply after
each ask is what the builder reads as their feedback
(docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md)."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas.proactive.guest_asks import ASKING
from atlas.store import guest_feedback
from atlas.store.db import connect
from atlas.store.guest_feedback import AskDay
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import quiet_for, until

STARTED = datetime(2026, 10, 9, 10, 0, tzinfo=UTC)
DAY_2_ASK = "How's your first day been? What did you try, and what was confusing?"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(STARTED)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False}


def _asks_for(day: AskDay) -> Any:
    def asking(body: dict[str, Any]) -> bool:
        return ASKING[day] in json.dumps(body)

    return asking


def _says(words: str) -> ToolCall:
    return ToolCall("SendToUser", {"content": words, "end_turn": True})


def _guest(started: datetime, paid_at: float | None = None) -> None:
    with closing(connect()) as database:
        guest_feedback.set_week(database, started_at=started.timestamp(), paid_at=paid_at)


def _free_week_chats(rpc: Rpc) -> list[dict[str, Any]]:
    return [s for s in rpc.call("session.list")["sessions"] if s.get("title") == "Your free week"]


def _shown(rpc: Rpc, session_id: str) -> list[tuple[str, str]]:
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    return [(m["role"], m["text"]) for m in history if m["text"]]


def test_a_guest_two_days_in_is_asked_once_and_their_reply_is_their_feedback(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply(_says(DAY_2_ASK), when=_asks_for(2))
    _guest(STARTED - timedelta(days=2))

    assert until(lambda: len(_free_week_chats(rpc)) == 1)
    [chat] = _free_week_chats(rpc)
    assert until(lambda: ("atlas", DAY_2_ASK) in _shown(rpc, chat["id"]))
    assert "Atlas note" not in chat["preview"]
    fake_openai.reply("Thanks, that helps. I've passed it on.")
    rpc.submit(chat["id"], "The morning brief. I didn't get what Rules are for.")

    with closing(connect()) as database:
        said = guest_feedback.said(database)
    assert [(each.kind, each.words) for each in said] == [
        ("day-2", "The morning brief. I didn't get what Rules are for.")
    ]
    assert quiet_for(1.0, lambda: len(_free_week_chats(rpc)) > 1)


def test_day_6_asks_in_the_same_chat(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply(_says(DAY_2_ASK), when=_asks_for(2))
    fake_openai.reply(_says("Would you pay to keep Atlas? If not, why not?"), when=_asks_for(6))
    _guest(STARTED - timedelta(days=1, minutes=5))
    assert until(lambda: len(_free_week_chats(rpc)) == 1)
    [chat] = _free_week_chats(rpc)
    assert until(lambda: ("atlas", DAY_2_ASK) in _shown(rpc, chat["id"]))

    clock.now += timedelta(days=4)

    assert until(lambda: 6 in _asked())
    assert until(
        lambda: (
            ("atlas", "Would you pay to keep Atlas? If not, why not?") in _shown(rpc, chat["id"])
        )
    )
    assert [c["id"] for c in _free_week_chats(rpc)] == [chat["id"]]


def test_a_guest_who_paid_or_a_user_who_isnt_a_guest_is_never_asked(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    assert quiet_for(1.0, lambda: bool(_free_week_chats(rpc)))
    _guest(STARTED - timedelta(days=2), paid_at=(STARTED - timedelta(days=1)).timestamp())

    assert quiet_for(1.0, lambda: bool(_free_week_chats(rpc)) or bool(_asked()))


def _asked() -> set[int]:
    with closing(connect()) as database:
        return set(guest_feedback.asks(database))
