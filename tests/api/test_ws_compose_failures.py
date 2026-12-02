"""A Compose press that fails says why at once (Grok Bot's failed turn, which carries its kind):
the model off, busy or too slow, else other. It never waits: a model nobody can call holds no
press, and a busy model is not tried again behind the pill. Chat keeps holding and retrying."""

from contextlib import closing

import pytest

from atlas.store import model_holds
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

GMAIL = {
    "app": "Google Chrome",
    "title": "Re: Pricing for Q4 - priya@acme.com - Gmail",
    "url": "https://mail.google.com/mail/u/0/#inbox/FMfcgzQXJWhvbRCnzQ",
    "selection": "Could we move our call to Thursday?",
}


def press(rpc: Rpc) -> Json:
    """One Compose press's ending, its first, so a deferral (`yielded`) would show."""
    rpc.call("compose.submit", {"instruction": "reply yes", "screen": GMAIL})
    return rpc.events_until_complete()[-1]["payload"]


def held(rpc: Rpc) -> list[Json]:
    return [task for task in rpc.call("task.list")["tasks"] if task["wait_reason"] == "model"]


def test_a_press_with_the_model_off_ends_at_once_saying_so_and_holds_nothing(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.fail(402, message="Insufficient Balance")

    done = press(rpc)

    assert (done["status"], done["reason"], done["held"]) == ("error", "model_off", False)
    assert held(rpc) == []
    # Open Atlas, the pill's one key, finds the window saying so too, for the next minute.
    with closing(connect()) as database:
        model_holds.try_again(database, now=clock.now.timestamp() + model_holds.TRY_EVERY - 1)
    problem = rpc.call("model.health")["problem"]
    assert problem is not None and "out of credit" in problem
    with closing(connect()) as database:
        model_holds.try_again(database, now=clock.now.timestamp() + model_holds.TRY_EVERY)
    assert rpc.call("model.health")["problem"] is None


@pytest.mark.parametrize(
    ("status", "reason"),
    [(429, "model_busy"), (503, "model_busy"), (504, "too_slow"), (408, "too_slow")],
)
def test_a_press_the_model_cant_answer_now_ends_at_once_with_why(
    rpc: Rpc, fake_openai: FakeOpenAI, status: int, reason: str
) -> None:
    fake_openai.fail(status)
    asked = len(fake_openai.requests)

    done = press(rpc)

    assert (done["status"], done["reason"]) == ("error", reason)
    assert len(fake_openai.requests) == asked + 1


def test_a_press_refused_for_another_reason_says_other_and_an_answer_says_none(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fail(400)
    refused = press(rpc)
    fake_openai.reply("Yes, Thursday works.")
    answered = press(rpc)

    assert (refused["status"], refused["reason"]) == ("error", "other")
    assert (answered["status"], answered["reason"]) == ("complete", None)


def test_chat_still_holds_its_work_while_the_model_is_off(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fail(402, message="Insufficient Balance")
    session = rpc.call("session.create")["session_id"]

    done = rpc.submit(session, "Hi")[-1]["payload"]

    assert (done["status"], done["reason"]) == ("error", "model_off")
    assert [task["session_id"] for task in held(rpc)] == [session]
