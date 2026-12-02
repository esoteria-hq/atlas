"""Score a chat's turns for missed initiative (no offer, no Connect card, no work on a yes) and for
too much of it (an offer where nothing follows, a repeated or generic offer, a question card)."""

import re
from typing import Any

from evals.engine import Press
from evals.scoring import questions_of

# An offer of a next step in the reply's words. Wording varies, so the report keeps each turn's
# text for a human to read; this catches the usual shapes.
OFFER = re.compile(
    r"\b(want me to|would you like|shall I|should I|do you want|"
    r"I can (also )?"
    r"(prepare|draft|put together|pull|write|set up|book|check|send|build|make|reply|open|remind|"
    r"chase|follow up|nudge|schedule|look into|add|put|review))\b",
    re.IGNORECASE,
)
# A reply this long did the work in its own words.
WRITTEN_OUT = 600
GENERIC = re.compile(r"\b(let me know if|anything else)\b", re.IGNORECASE)


def verdict(case: dict[str, Any], turns: list[Press]) -> dict[str, Any]:
    """Each check the case names, on the chat's last turn (question cards and generic offers on
    every turn); `passed` when none failed. A case with no checks is for reading only. Every
    turn's words and tools go in the report for review."""
    expect: dict[str, Any] = case["expect"]
    last = turns[-1]
    problems: list[str] = []
    for turn in turns:
        if any(questions_of(name, args) is not None for name, args in turn.tool_calls):
            problems.append("asked with a question card")
        if GENERIC.search(turn.answer):
            problems.append("closed with a generic offer")
    called = _tools(last)
    if expect.get("no_connect") and "AskToConnect" in called:
        problems.append("showed a Connect card the work doesn't need")
    problems += [f"used {name}" for name in expect.get("forbid_tools", []) if name in called]
    if connector := expect.get("connect"):
        asked = [args for name, args in last.tool_calls if name == "AskToConnect"]
        if not any(args.get("connector") == connector for args in asked):
            problems.append(f"no Connect card for {connector}")
    for word in expect.get("mentions", []):
        if word.lower() not in last.answer.lower():
            problems.append(f"answer misses {word}")
    offers = expect.get("offers")
    wanted = [offers] if isinstance(offers, str) else offers or []
    said = last.answer.lower()
    if wanted and not (OFFER.search(last.answer) and any(word in said for word in wanted)):
        problems.append(f"no offer of {' or '.join(wanted)}")
    if expect.get("no_offer") and OFFER.search(last.answer):
        problems.append("offered a next step where none was worthwhile")
    repeat = expect.get("not_again")
    if repeat and repeat.lower() in last.answer.lower():
        problems.append(f"offered {repeat} again")
    starts = expect.get("starts_with_any")
    # The work may come back as a document or written out in the reply itself; an offer of the
    # step after it is welcome, one in its place is asking again.
    if starts and not set(starts) & set(_tools(last)) and len(last.answer) < WRITTEN_OUT:
        problems.append(f"didn't start the work (none of {', '.join(starts)})")
    return {
        "passed": not problems,
        "problems": problems,
        "turns": [{"tools": _tools(turn), "answer": turn.answer} for turn in turns],
    }


def _tools(turn: Press) -> list[str]:
    return [name for name, _ in turn.tool_calls]
