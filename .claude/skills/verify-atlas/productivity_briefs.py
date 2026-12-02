"""The morning brief's scenarios of `productivity-engine.py` (features/routines.md, Brief run):
a brief held before its words, asked for again while it is written, one that stalls before
them, one first headed by a time of day that passes, and one that ends on what it couldn't
check. `SCENARIOS` joins the engine fixture's scenarios by name; each takes its `Fixture`."""

import json
from typing import Any, Protocol

import card_tour  # beside this file, on the path as the script's own folder

from atlas.api.brief_execution import MORNING_HEADLINE
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.side_calls import is_side_call

# A brief that ends on what it couldn't check (`couldnt-check`).
COULDNT_CHECK_BRIEF = (
    "# First move\n\nRenew Acme and Globex today.\n\n"
    "**Couldn't check:** Slack: its connection was lost."
)
# The headline a brief first gives, refused, and the one it then gives (`stale-headline`).
STALE_HEADLINE = "Two renewals need you before noon"
CLOCK_HEADLINE = "Two renewals need you by 12:00"
# What the user says in a chat to ask for a fresh morning brief (`hold-brief`).
FRESH_BRIEF = "Give me a fresh morning brief"


class Briefs(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    brief_hold: Hold | None


def _hold_brief(fixture: Briefs) -> dict[str, object]:
    """The next morning brief Atlas writes holds before its words until `release-brief`, so it
    can be asked for again while it is written; the one after it is written at once. A chat
    told `FRESH_BRIEF` asks for a fresh morning brief, then says where it is."""
    fixture.brief_hold = Hold()
    fixture.model.reply(fixture.brief_hold, "Today: call Acme first.", when=_morning_brief_run)
    fixture.model.reply("Today: Globex moved up.", when=_morning_brief_run)
    chat = card_tour.holding(FRESH_BRIEF)
    fixture.model.reply(ToolCall("GenerateBrief", {"kind": "morning", "refresh": True}), when=chat)
    fixture.model.reply(
        card_tour.say("Your morning brief is in Documents.", end_turn=True), when=chat
    )
    return {"holding": "the next morning brief"}


def _release_brief(fixture: Briefs) -> dict[str, object]:
    if fixture.brief_hold is None:
        raise ValueError("No morning brief is held.")
    reached = fixture.brief_hold.reached()
    fixture.brief_hold.release()
    fixture.brief_hold = None
    return {"released": "the morning brief", "it_had_reached_the_hold": reached}


def _stall_brief(fixture: Briefs) -> dict[str, object]:
    """The next morning brief's run repeats one search until Atlas pauses it as stalled (seven
    unchanged results; `loop_guards`), a brief stuck before its words."""
    for _ in range(7):
        fixture.model.reply(
            ToolCall("SearchPastChats", {"query": "verification-nothing"}),
            when=_morning_brief_run,
        )
    return {"queued": "a morning brief that stalls"}


def _couldnt_check(fixture: Briefs) -> dict[str, object]:
    """The next morning brief's run ends on what it couldn't check (V41), as the instruction every
    brief is given asks."""
    fixture.model.reply(
        ToolCall(
            "SetBriefCategory",
            {
                "category": "answer",
                "reason": "Two renewals are due today.",
                "headline": "Two renewals need you today",
            },
        ),
        when=_morning_brief_run,
    )
    fixture.model.reply(COULDNT_CHECK_BRIEF, when=_morning_brief_run)
    return {"queued": "a morning brief that ends on what it couldn't check"}


def _stale_headline(fixture: Briefs) -> dict[str, object]:
    """The next morning brief's run heads it "before noon", is refused (a time of day that passes
    while the brief is on Home, V64), and heads it by the clock instead."""
    reason = "Two renewals are due today."
    for headline in (STALE_HEADLINE, CLOCK_HEADLINE):
        fixture.model.reply(
            ToolCall(
                "SetBriefCategory",
                {"category": "answer", "reason": reason, "headline": headline},
            ),
            when=_morning_brief_run,
        )
    fixture.model.reply("Renew Acme and Globex by 12:00.", when=_morning_brief_run)
    return {"queued": "a morning brief headed before noon, then by the clock"}


def _morning_brief_run(body: dict[str, Any]) -> bool:
    """A morning brief's run, by the line only its assignment carries (`MORNING_HEADLINE`)."""
    return not is_side_call(body) and MORNING_HEADLINE in json.dumps(body.get("input"))


# The morning brief held before its words, to ask for it again while it is written, and one that
# stalls before them.
SCENARIOS = {
    "hold-brief": _hold_brief,
    "release-brief": _release_brief,
    "stall-brief": _stall_brief,
    "couldnt-check": _couldnt_check,
    "stale-headline": _stale_headline,
}
