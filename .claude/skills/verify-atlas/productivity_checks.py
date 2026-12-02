"""The Open item checks' scenarios of `productivity-engine.py` (features/proactivity.md, Overdue
checks spread out, A due Next check starts a Wake-up, A check outlives a stall): every check held
at its model call while the user asks in a chat, every check held and then looking once, or every
check asking the user about its item.
`SCENARIOS` joins the engine fixture's scenarios by name; each takes its `Fixture`."""

import re
from typing import Any, Protocol

import card_tour  # beside this file, on the path as the script's own folder

from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

# The words that open an Open item check's run (`next_checks.context`).
CHECK = "This run follows up Open item"
# What the user asks in a chat while the checks are held, and Atlas's answer.
ASKED = "Where is the Acme deal?"
ANSWER = "Acme signed the pilot on Tuesday."


def _a_check(body: dict[str, Any]) -> bool:
    """An Open item check's Wake-up; never a Comeback, whose note reads the same line."""
    return CHECK in str(body) and "Nobody wrote. Open item" not in str(body)


class Checks(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    check_hold: Hold | None


def _hold_checks(fixture: Checks) -> dict[str, object]:
    """Each Open item check's run (up to 30) waits on its model call until `release-checks`, so
    the checks at work stay at work; a chat asking `ASKED` is answered at once."""
    fixture.check_hold = Hold()
    for _ in range(30):
        fixture.model.reply(
            fixture.check_hold,
            "Nothing has changed; stay quiet.",
            when=_a_check,
        )
    fixture.model.reply(card_tour.say(ANSWER, end_turn=True), when=card_tour.holding(ASKED))
    return {"holding": "Open item checks", "ask": ASKED}


def _stall_checks(fixture: Checks) -> dict[str, object]:
    """Each Open item check (up to 30) waits on its model call until `release-checks`, then
    looks in past chats and ends quietly on its next call: a run held there while the engine is
    paused past its 60-second lease meets the lost lease at that next call."""
    fixture.check_hold = Hold()
    for _ in range(30):
        fixture.model.reply(
            fixture.check_hold,
            ToolCall("SearchPastChats", {"query": "the item's PO"}),
            when=_a_check,
        )
        fixture.model.reply("Nothing has changed; stay quiet.", when=_a_check)
    return {"holding": "Open item checks, each looking once after release"}


def _release_checks(fixture: Checks) -> dict[str, object]:
    if fixture.check_hold is None:
        raise ValueError("hold-checks first.")
    fixture.check_hold.release()
    return {"released": "Open item checks"}


def _ask_checks(fixture: Checks) -> dict[str, object]:
    """Each Open item check (up to 30) asks the user one question about its item, so its card
    waits on Needs you."""
    for _ in range(30):
        fixture.model.reply(ToolCall("AskUserQuestion", _question), when=_a_check)
    return {"asking": "Open item checks"}


def _question(body: dict[str, Any]) -> dict[str, object]:
    found = re.search(CHECK + r" (\w+)\.", str(body))
    return {
        "open_item": found.group(1) if found else "",
        "questions": [
            {"question": "Should Atlas chase the signed PO now?", "options": ["Yes", "Not yet"]}
        ],
    }


SCENARIOS = {
    "hold-checks": _hold_checks,
    "stall-checks": _stall_checks,
    "release-checks": _release_checks,
    "ask-checks": _ask_checks,
}
