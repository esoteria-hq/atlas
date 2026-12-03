"""Score one turn of a user-story case: what Atlas showed the user (its SendToUser messages, a
widget question, a reaction) and the tools it called, by the rules every chat turn keeps
(docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md,
docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md) and the case's own `atlas` checks.
The corpus's expected evidence and failure modes are judged by a reader: the verdict carries them
beside the turn's words."""

import re
from dataclasses import dataclass
from functools import cache
from typing import Any

from atlas.store.question_steps import SEND_TO_USER, WIDGET
from atlas.tool_names import OLD_TOOL_NAMES
from atlas.tools.registry import registered_names

type Json = dict[str, Any]


@dataclass(frozen=True)
class Turn:
    """One case's turn: the events its run sent the client, and the steps it recorded (each tool
    by the name it was recorded under, with its arguments), oldest first."""

    events: list[Json]
    steps: list[tuple[str, Json]]

    def payloads(self, kind: str) -> list[Json]:
        return [event["payload"] for event in self.events if event["type"] == kind]

    @property
    def messages(self) -> list[str]:
        return [sent["content"] for sent in self.payloads("message.sent")]

    @property
    def questions(self) -> list[str]:
        return [
            q["question"] for asked in self.payloads("questions.asked") for q in asked["questions"]
        ]

    @property
    def reactions(self) -> list[str | None]:
        return [reacted["emoji"] for reacted in self.payloads("message.reaction")]

    @property
    def tools(self) -> list[str]:
        return [name for name, _ in self.steps]


@cache
def _named_tools() -> re.Pattern[str]:
    """Any registered tool's name a user would never say: two or more capitalised words, such as
    UpdateMemory (a bare noun like Task or Read is an ordinary word)."""
    names = sorted(
        (name for name in registered_names() if len(re.findall(r"[A-Z]", name)) > 1),
        key=len,
        reverse=True,
    )
    return re.compile(r"\b(" + "|".join(map(re.escape, names)) + r")\b")


def _rule_problems(turn: Turn) -> list[str]:
    """What breaks the rules every chat turn keeps, whatever the case asked."""
    problems: list[str] = []
    if not (turn.messages or turn.questions or turn.reactions):
        problems.append("sent the user nothing: no message, question or reaction")
    sends = [arguments for name, arguments in turn.steps if name == SEND_TO_USER]
    widgets = [i for i, arguments in enumerate(sends) if arguments.get("type") == WIDGET]
    if len(widgets) > 1:
        problems.append(f"asked {len(widgets)} widgets in one turn; a turn asks one")
    if widgets and widgets[0] < len(sends) - 1:
        problems.append("sent a message after its widget; the widget goes last")
    problems += [
        f"called the old tool name {name}" for name in turn.tools if name in OLD_TOOL_NAMES
    ]
    for message in turn.messages:
        problems += [
            f"named the tool {name} to the user" for name in _named_tools().findall(message)
        ]
    return problems


def _case_problems(checks: Json, turn: Turn) -> list[str]:
    """What the case's own `atlas` checks find: a tool it must use, tools it must not, and whether
    it should end on a widget."""
    problems: list[str] = []
    wanted: list[str] = checks.get("uses_any", [])
    if wanted and not set(wanted) & set(turn.tools):
        problems.append(f"used none of {', '.join(wanted)}")
    problems += [f"used {name}" for name in checks.get("avoids", []) if name in turn.tools]
    asks = checks.get("asks")
    if asks is True and not turn.questions:
        problems.append("didn't ask with a widget")
    if asks is False and turn.questions:
        problems.append(f"asked {turn.questions[0]!r} where nothing needed asking")
    return problems


def _notes(turn: Turn) -> list[str]:
    """What a reader should look at, though no rule fails it."""
    notes: list[str] = []
    if any(sent["tool_call_id"] is None for sent in turn.payloads("message.sent")):
        notes.append("ended on words outside SendToUser, which the engine sent for it")
    if turn.messages and turn.messages[-1].rstrip().endswith("?") and not turn.questions:
        notes.append("its last message asks in prose; a needed decision is a widget")
    return notes


def verdict(case: Json, turn: Turn) -> Json:
    """The case's result: `passed` when neither the chat rules nor its own checks found a
    problem, with the turn's words, question, reaction and tools, and the corpus's expected
    evidence and failure modes for the reader who judges them."""
    problems = _rule_problems(turn) + _case_problems(case.get("atlas", {}), turn)
    return {
        "id": case["id"],
        "prompt": case["exact_prompt"],
        "passed": not problems,
        "problems": problems,
        "notes": _notes(turn),
        "messages": turn.messages,
        "asked": turn.questions,
        "reactions": turn.reactions,
        "tools": turn.tools,
        "expected": case["expected_observable_evidence"],
        "failure_modes": case["failure_modes"],
    }
