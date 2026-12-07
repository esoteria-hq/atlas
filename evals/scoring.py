"""How the Compose evals score a press: did it read the thread on screen (compose-finds-thread),
did it read the connected app on screen through its connection (compose-reads-connection), and is
its answer only the text Tab would type (draft-quality)."""

import re
from dataclasses import dataclass
from decimal import Decimal

from atlas.sales_apps import every_app
from atlas.store.question_steps import ASK_USER_QUESTION, SEND_TO_USER, WIDGET, questions_asked
from atlas.tool_names import current_tool_call
from atlas.tools.app_rules import how_it_runs
from evals.engine import Json, Press


@dataclass(frozen=True)
class Verdict:
    passed: bool
    threads_read: list[str]
    asked: bool
    answer: str


def questions_of(name: str, arguments: Json) -> list[str] | None:
    """The questions a tool step asked the user, None when it asked none."""
    name, arguments = current_tool_call(name, arguments)
    if name != ASK_USER_QUESTION and not (name == SEND_TO_USER and arguments.get("type") == WIDGET):
        return None
    return [each.question for each in questions_asked(arguments) or []]


def thread_verdict(expect: str, press: Press) -> Verdict:
    """`expect` is the thread the press must end up reading without asking, or "ask" when nothing
    on screen tells the threads apart."""
    read = press.threads_read
    asked = any(questions_of(name, arguments) is not None for name, arguments in press.tool_calls)
    passed = asked if expect == "ask" else bool(read) and read[-1] == expect and not asked
    return Verdict(passed, read, asked, press.answer)


CONNECTION_READS = ("RunAppAction", "RunFinanceRead")
_NO_DIGITS_BEFORE = r"(?<![\d.,])"
_GROUPED_IN_THREES = r"\d{1,3}(?:,\d{3})+"
_UNGROUPED = r"\d+"
_DECIMALS = r"(?:\.\d+)?"
_NO_DIGITS_AFTER = r"(?!\d|,\d)"
_NUMBER = re.compile(
    rf"""
    {_NO_DIGITS_BEFORE}
    (?: {_GROUPED_IN_THREES} | {_UNGROUPED} )
    {_DECIMALS}
    {_NO_DIGITS_AFTER}
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class ConnectionVerdict:
    passed: bool
    reads: list[str]
    exact: bool
    answer: str


def connection_verdict(app: str, figure: str, press: Press) -> ConnectionVerdict:
    """Passes when the press read `app`'s connection without an error and its answer carries the
    exact figure, however it is written."""
    reads = [
        f"{name} {arguments.get('action', '')}".strip()
        for name, arguments in press.answered_calls
        if name in CONNECTION_READS and _reads(app, name, arguments)
    ]
    exact = Decimal(figure) in numbers_in(press.answer)
    return ConnectionVerdict(bool(reads) and exact, reads, exact, press.answer)


def numbers_in(text: str) -> set[Decimal]:
    """Every number `text` writes, by value: "$4,213.5" and "4213.50" are both 4213.5."""
    return {Decimal(found.replace(",", "")) for found in _NUMBER.findall(text)}


def _reads(app: str, name: str, arguments: Json) -> bool:
    if str(arguments.get("app", "")).strip().lower() != app:
        return False
    if name != "RunAppAction":
        return True
    found = next((each for each in every_app() if each.id == app), None)
    return found is not None and how_it_runs(found, str(arguments.get("action", ""))) == "reads"


_PREAMBLE = re.compile(
    r"^(here('s| is| are)|sure|certainly|of course|absolutely|okay|ok[,.!]|draft:|subject:|"
    r"i('ve| have) (written|drafted|rewritten))",
    re.IGNORECASE,
)
_CLOSING_REMARK = re.compile(
    r"(let me know|feel free|hope this helps|want me to|i('ve| have) (made|kept|shortened))",
    re.IGNORECASE,
)
_MARKDOWN = re.compile(r"(\*\*|__|```|^#{1,6} )", re.MULTILINE)


def draft_problems(answer: str, mentions: list[str]) -> list[str]:
    """What is wrong with an answer as text to type in; empty when nothing is."""
    text = answer.strip()
    lines = [line for line in text.splitlines() if line.strip()]
    found: list[str] = []
    if not text:
        found.append("empty")
    if lines and _PREAMBLE.match(lines[0]):
        found.append(f"preamble: {lines[0]!r}")
    if lines and _CLOSING_REMARK.search(lines[-1]):
        found.append(f"closing remark: {lines[-1]!r}")
    if _MARKDOWN.search(text):
        found.append("markdown")
    if len(text) > 1 and text[0] in '"“' and text[-1] in '"”':
        found.append("wrapped in quotes")
    found += [f"doesn't say {word!r}" for word in mentions if word.lower() not in text.lower()]
    return found
