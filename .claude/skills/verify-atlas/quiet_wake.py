"""A helper's report that brings nothing new, for `productivity-engine.py` (features/chat.md, A
woken run's private words): asked to have a helper check Initech's renewal, Atlas gives the job to
a Subagent and ends the turn on `A helper is on it.`; the Subagent holds its report at `HELD`
until the `release-quiet-helper` scenario (`SCENARIOS`), and the run its report wakes ends on
`STAYS_QUIET` as plain words, a note to itself, and again once told nobody saw them."""

import json
from typing import Any

import card_tour  # beside this file, on the path as the script's own folder

from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

ASKED = "Have a helper check whether Initech's renewal moved"
JOB = "Check whether Initech's renewal date moved"
REPORT = "Renewal unchanged: still 1 April."
STAYS_QUIET = "Nothing further to add, so I'll stay quiet."
HELD = Hold()


def _input(body: Json) -> str:
    return json.dumps(body.get("input"), ensure_ascii=False)


def _helper(body: Json) -> bool:
    return not is_side_call(body) and f"Your assignment: {JOB}" in json.dumps(
        body, ensure_ascii=False
    )


def _chat(body: Json) -> bool:
    return card_tour.holding(ASKED)(body) and not _helper(body)


def queue(model: FakeOpenAI) -> None:
    """Script the chat's turn, its Subagent and the run its report wakes."""
    model.reply(
        ToolCall("Task", {"subagent_type": "executor", "description": "Subagent", "prompt": JOB}),
        when=_chat,
    )
    model.reply(
        card_tour.say("A helper is on it.", end_turn=True),
        when=lambda body: _chat(body) and REPORT not in _input(body),
    )
    model.reply(HELD, REPORT, when=_helper)
    model.reply(STAYS_QUIET, when=_chat)
    model.reply(
        STAYS_QUIET, when=lambda body: _chat(body) and "Nobody saw that text" in _input(body)
    )


def _release(_fixture: object) -> dict[str, object]:
    reached = HELD.reached()
    HELD.release()
    return {"released": "the quiet helper's report", "it_had_reached_the_hold": reached}


SCENARIOS = {"release-quiet-helper": _release}
