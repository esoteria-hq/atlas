"""Auto Review judges an action of a Comeback as work nobody asked for, the strict way: the turn is
Atlas's own, and neither its hidden wake nor its Task note is taken as the user's words; the
user's own turn in the same chat is reviewed as theirs, as before
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md,
docs/adr/2026-11-01-atlas-own-actions-go-through-auto-review.md)."""

import json

import pytest

from atlas import config
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    ended,
    is_comeback,
    says,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import allowed, review, reviewed

ROUTINE = {
    "action": "create",
    "name": "Harbour rate watch",
    "prompt": "Check the Harbour hotel's rate each morning",
    "schedule": "0 9 * * *",
}
STARTED_BY_ATLAS = "who_started_this_work"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def test_a_comebacks_action_is_reviewed_as_work_nobody_asked_for(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    _, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    typed = len(reviewed(fake_openai))
    review(fake_openai, allowed())
    fake_openai.reply(ToolCall("UpdateRoutine", ROUTINE), when=is_comeback)
    fake_openai.reply(says("I'll watch the Harbour's rate each morning."), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    [asked] = reviewed(fake_openai)[typed:]
    sent = json.dumps(asked)
    assert STARTED_BY_ATLAS in sent
    assert "Nobody wrote" not in sent
    assert "has come due" not in sent


def test_the_users_own_turn_in_that_chat_is_reviewed_as_theirs(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = rpc.call("session.create")["session_id"]
    review(fake_openai, allowed())
    fake_openai.reply(ToolCall("UpdateRoutine", ROUTINE))
    fake_openai.reply(says("I'll watch the Harbour's rate each morning."))

    rpc.submit(session, "Watch the Harbour hotel's rate each morning.")

    [asked] = reviewed(fake_openai)
    sent = json.dumps(asked)
    assert STARTED_BY_ATLAS not in sent
    assert "Watch the Harbour hotel's rate each morning." in sent
