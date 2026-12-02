"""A Comeback reads LESSONS.md and the bar the user set, as every run of work Atlas started itself
does, but its item is the user's request, so it isn't Atlas's own work and no card tool it is
offered takes `quiet`. What it is told about bringing a card quietly follows what it is offered:
the lessons, what they may do for it (skip a marginal card) and Quiet's bar, with no word of
setting quiet (.scratch/proactivity-lessons/spec.md, How Atlas reads the lessons)."""

import json
from datetime import timedelta
from typing import Any

import pytest

from atlas import bringing, config
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from tests.api.comeback_chats import at, chat_with_item, ended, is_comeback, says, wait_until
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, task_note

LESSON = "The user leaves CI failure mail from GitHub alone."
QUIET_BAR = (
    "a buyer or a deal, money, an Open item with a deadline, something they asked Atlas to watch"
)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def offers_quiet(body: dict[str, Any]) -> bool:
    return '"quiet"' in json.dumps(body.get("tools") or [])


def test_a_comeback_hears_the_lessons_and_the_quiet_bar_with_no_word_of_setting_quiet(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    today = at(8).date()
    lessons.edit(
        [
            Add(
                "bring_less",
                LESSON,
                Evidence(today - timedelta(days=5), today, 5, 0, 0, ()),
                "five seen",
            )
        ],
        by="review",
        now=at(8),
        forgotten=lambda _: False,
    )
    bringing.save_level("quiet")
    _, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says("Still deciding on the hotel?"), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    comeback = next(body for body in fake_openai.requests if is_comeback(body))
    note = task_note(comeback)
    assert not offers_quiet(comeback), "a Comeback is not Atlas's own work"
    assert LESSON in note, "a Comeback still reads the lessons"
    assert "skip a marginal card" in note, "and what a lesson may do for it"
    assert QUIET_BAR in note, "and the bar the user set"
    for told in ("set quiet", "quiet, with the reason", "quietly (quiet", "bring it quietly"):
        assert told not in note, f"told {told!r}, which its tools don't offer"
