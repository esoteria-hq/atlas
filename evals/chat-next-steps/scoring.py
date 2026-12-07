"""Score a chat's turns for missed initiative (no offer, no Connect card, no work on a yes) and for
too much of it (an offer where nothing follows, a repeated or generic offer, a question card)."""

import re
from typing import Any

from evals.engine import Press
from evals.scoring import questions_of

OFFER = re.compile(
    r"\b(want me to|would you like|shall I|should I|do you want|"
    r"I can (also )?"
    r"(prepare|draft|put together|pull|write|set up|book|check|send|build|make|reply|open|remind|"
    r"chase|follow up|nudge|schedule|look into|add|put|review))\b",
    re.IGNORECASE,
)
WORK_DONE_IN_REPLY_CHARS = 600
GENERIC = re.compile(r"\b(let me know if|anything else)\b", re.IGNORECASE)


def verdict(case: dict[str, Any], turns: list[Press]) -> dict[str, Any]:
    """Each check the case names, on the chat's last turn; `passed` when none failed."""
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
    if (
        starts
        and not set(starts) & set(_tools(last))
        and len(last.answer) < WORK_DONE_IN_REPLY_CHARS
    ):
        problems.append(f"didn't start the work (none of {', '.join(starts)})")
    return {
        "passed": not problems,
        "problems": problems,
        "turns": [{"tools": _tools(turn), "answer": turn.answer} for turn in turns],
    }


def _tools(turn: Press) -> list[str]:
    return [name for name, _ in turn.tool_calls]
