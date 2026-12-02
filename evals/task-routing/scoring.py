"""Score observable tool order, unavailable capabilities and how Atlas delegates."""

import json
from typing import Any

from atlas.store.question_steps import ASK_USER_QUESTION
from evals.engine import Press
from evals.scoring import questions_of

type Json = dict[str, Any]


def verdict(case: dict[str, Any], press: Press) -> dict[str, Any]:
    """A routing pass requires the expected tools and facts without forbidden detours. A question
    to the user, a chat's SendToUser widget among them, counts as AskUserQuestion."""
    names = [
        ASK_USER_QUESTION if questions_of(name, arguments) is not None else name
        for name, arguments in press.tool_calls
    ]
    problems = [f"missing tool: {name}" for name in case["required"] if name not in names]
    problems += [f"forbidden tool: {name}" for name in case["forbidden"] if name in names]
    problems += [
        f"missing fact: {word}"
        for word in case["mentions"]
        if word.lower() not in press.answer.lower()
    ]
    order = [name for name in names if name in case.get("order", [])]
    if case.get("order") and order[: len(case["order"])] != case["order"]:
        problems.append("required lookup order was not followed")
    if wanted := case.get("children"):
        started = [name for name in names if name in _STARTS]
        if len(started) != wanted:
            problems.append(f"expected {wanted} subagents, saw {len(started)}")
    problems += _delegation_problems(case, press)
    own = [e["payload"]["name"] for e in _own(press.events) if e["type"] == "tool.start"]
    return {
        "passed": not problems,
        "problems": problems,
        "tools": names,
        "own_tools": own,
        "answer": press.answer,
    }


def _own(events: list[Json]) -> list[Json]:
    """The main agent's events: its session's (the first event's), not a Subagent's own session's.
    An event without a session (a scripted one) counts as the main agent's."""
    session = next((e["session_id"] for e in events if "session_id" in e), None)
    return [e for e in events if e.get("session_id", session) == session]


def _turns(press: Press) -> list[list[Json]]:
    """The events of each reply: the rep's own, then each Subagent batch's message."""
    turns: list[list[Json]] = [[]]
    for event in press.events:
        turns[-1].append(event)
        if event["type"] == "message.complete":
            turns.append([])
    return [turn for turn in turns if turn]


# Starting a Subagent: its tool now, and its names in runs recorded before it.
_STARTS = frozenset({"Task", "subagent_start", "subagent_spawn"})
# The Subagent tools and the to-do list, the work's bookkeeping, by their names now and before.
_BOOKKEEPING = frozenset(
    {
        *_STARTS,
        *("CheckSubagent", "MessageSubagent", "StopSubagent"),
        *("subagent_check", "subagent_status", "subagent_message", "subagent_stop", "TodoWrite"),
    }
)


def _assigned(turn: list[Json]) -> list[Json]:
    return [
        event["payload"]["arguments"]
        for event in turn
        if event["type"] == "tool.start" and event["payload"]["name"] in _STARTS
    ]


# Rule of thumb in the main agent's prompt: past two rounds of tool calls, an executor's.
_MOST_OWN_ROUNDS = 2
# A round's calls run one after another within milliseconds; the next round waits on a model call.
_NEXT_ROUND_SECONDS = 0.5


def _rounds(turn: list[Json]) -> list[list[str]]:
    """The tool calls of each round of the turn, by the model call's gap before a round."""
    rounds: list[list[str]] = []
    done: float | None = None
    for event in turn:
        at = event["payload"].get("at")
        if event["type"] == "tool.start":
            if not rounds or done is None or at is None or at - done > _NEXT_ROUND_SECONDS:
                rounds.append([])
            rounds[-1].append(event["payload"]["name"])
            done = None
        elif event["type"] == "tool.complete":
            done = at
    return rounds


def _delegates(case: dict[str, Any], turn: list[Json]) -> list[str]:
    """Unasked, longer work goes to a Subagent before the main agent spends more than two rounds
    of tool calls on it; a quick ask is answered without one."""
    rounds = _rounds(turn)
    first = next((i for i, calls in enumerate(rounds) if set(calls) & _STARTS), None)
    if not case["delegates"]:
        return [] if first is None else ["a quick ask went to a subagent"]
    if first is None:
        calls = sum(len(calls) for calls in rounds)
        return [f"did the work itself: {len(rounds)} rounds, {calls} tool calls, no subagent"]
    own = [calls for calls in rounds[:first] if any(name not in _BOOKKEEPING for name in calls)]
    if len(own) > _MOST_OWN_ROUNDS:
        return [f"{len(own)} rounds of its own before delegating"]
    return []


def _chained(turns: list[list[Json]]) -> bool:
    """The later step was assigned once the earlier one's result was known: in a later turn, or
    after Atlas looked it up itself earlier in the same turn."""
    if sum(bool(_assigned(turn)) for turn in turns) >= 2:
        return True
    for turn in turns:
        calls = [e["payload"]["name"] for e in turn if e["type"] == "tool.start"]
        if started := [index for index, name in enumerate(calls) if name in _STARTS]:
            return any(name not in _BOOKKEEPING for name in calls[: started[0]])
    return False


def _delegation_problems(case: dict[str, Any], press: Press) -> list[str]:
    """Fan-out in one turn, dependent steps chained across turns, the Subagents' drafts shown
    as cards together, and the rep's requirements carried into every assignment."""
    turns, problems = _turns(press), list[str]()
    if "delegates" in case and turns:
        problems += _delegates(case, _own(turns[0]))
    if wanted := case.get("fan_out"):
        first = len(_assigned(turns[0])) if turns else 0
        if first != wanted:
            problems.append(f"expected {wanted} subagents assigned in the first turn, saw {first}")
    if case.get("chained") and not _chained(turns):
        problems.append("expected a later step assigned after an earlier result")
    if wanted := case.get("cards_together"):
        shown = [sum(e["type"] == "approval.request" for e in turn) for turn in turns]
        if not any(count >= wanted for count in shown[1:]) or shown[0]:
            problems.append(f"expected {wanted} cards shown together after the subagents reported")
    if words := case.get("carries"):
        sheets = [
            json.dumps(args, ensure_ascii=False).lower()
            for turn in turns
            for args in _assigned(turn)
        ]
        if not sheets or any(not any(word in sheet for word in words) for sheet in sheets):
            problems.append("a subagent's assignment left out: " + "/".join(words))
    return problems
