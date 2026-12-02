"""The questions Atlas asks the user, as their task steps keep them: in a chat a SendToUser widget,
one question with 1 to 6 options (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md);
elsewhere (Compose, a wake-up's or Open item check's card) an AskUserQuestion of 1 to 3 questions;
and a step stored under the old `ask_user`, which reads as the latter. One reader for every shape,
so the card, the answer and the notes read a question the same way, preserving each widget
option's description and style."""

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from atlas.tool_names import old_names

SEND_TO_USER = "SendToUser"
ASK_USER_QUESTION = "AskUserQuestion"
WIDGET = "widget"

# How a question is answered: one of its options, the user's own words, or a file they attach.
type AnswerKind = Literal["choice", "text", "file"]
ANSWER_KINDS: tuple[AnswerKind, ...] = ("choice", "text", "file")
type OptionStyle = Literal["default", "primary", "danger"]
OPTION_STYLES: tuple[OptionStyle, ...] = ("default", "primary", "danger")

MOST_QUESTIONS = 3
FEWEST_OPTIONS, MOST_OPTIONS = 2, 4
# Grok Bot's widget: one question with 1 to 6 options.
FEWEST_WIDGET_OPTIONS, MOST_WIDGET_OPTIONS = 1, 6

# A stored task step that asked the user a question, for a `WHERE` on `task_steps`.
_ASKED_BY = ", ".join(f"'{name}'" for name in (ASK_USER_QUESTION, *old_names(SEND_TO_USER)))
ASKED = (
    f"(name IN ({_ASKED_BY}) OR (name='{SEND_TO_USER}' AND CASE WHEN json_valid(arguments) "
    f"THEN json_extract(arguments,'$.type') END = '{WIDGET}'))"
)


@dataclass(frozen=True)
class OptionDetails:
    description: str | None = None
    style: OptionStyle = "default"


@dataclass(frozen=True)
class Question:
    """One question as the user sees it: its options' labels, and for each the words a pick
    answers with (`values`, the labels unless the widget gave its own)."""

    question: str
    options: list[str]
    answer_kind: AnswerKind = "text"
    multi_select: bool = False
    danger: str | None = None
    values: list[str] = field(default_factory=list[str])
    help_text: str | None = None
    allow_custom: bool = True
    dismiss_on_move_on: bool = False
    option_details: dict[str, OptionDetails] = field(default_factory=dict[str, OptionDetails])
    presentation: Literal["question", "widget"] = "question"

    def answered(self, text: str) -> str:
        """The user's answer as the model reads it: each picked label (one a line when several
        apply) as its option's value; words of their own as they wrote them."""
        by_label = dict(zip(self.options, self.values or self.options, strict=True))
        lines = text.splitlines() or [text]
        if all(line.strip() in by_label for line in lines):
            return "\n".join(by_label[line.strip()] for line in lines)
        return text


def questions_asked(arguments: dict[str, Any]) -> list[Question] | None:
    """The questions a question step asks, or None when they are out of shape: a SendToUser
    widget's one question, else an AskUserQuestion's 1 to 3, each a non-empty question with 2 to
    4 non-empty options for a choice, or none for a text or file answer (a question that names no
    answer kind is a choice with options, text without)."""
    if arguments.get("type") == WIDGET:
        widget = read_widget(arguments.get("widget"))
        return [widget] if isinstance(widget, Question) else None
    raw = arguments.get("questions")
    if not isinstance(raw, list) or not 1 <= len(cast(list[object], raw)) <= MOST_QUESTIONS:
        return None
    questions = [_question(item) for item in cast(list[object], raw)]
    return None if any(each is None for each in questions) else cast(list[Question], questions)


def read_widget(value: object) -> Question | str:
    """A SendToUser widget as its question, or why it is none, in words for the model."""
    shape = (
        "widget is one question: {prompt, options: 1 to 6 of {label, value?, style?}, "
        "multiSelect?, allowCustom?, dismissOnMoveOn?}."
    )
    if not isinstance(value, dict):
        return shape
    widget = cast(dict[str, Any], value)
    prompt, options = widget.get("prompt"), widget.get("options")
    if not isinstance(prompt, str) or not prompt.strip() or not isinstance(options, list):
        return shape
    listed = cast(list[object], options)
    if not FEWEST_WIDGET_OPTIONS <= len(listed) <= MOST_WIDGET_OPTIONS:
        return "A widget has 1 to 6 options; to ask for the user's own words, send a text question."
    labels: list[str] = []
    values: list[str] = []
    danger = None
    details: dict[str, OptionDetails] = {}
    for item in listed:
        option = cast(dict[str, Any], item) if isinstance(item, dict) else {}
        label, given, style = option.get("label"), option.get("value"), option.get("style")
        if not isinstance(label, str) or not label.strip() or label.strip() in labels:
            return "Each option needs its own label, a short line the user taps."
        if style not in (None, *OPTION_STYLES):
            return "An option's style is default, primary or danger."
        description = option.get("description")
        details[label.strip()] = OptionDetails(
            description.strip() if isinstance(description, str) and description.strip() else None,
            style or "default",
        )
        labels.append(label.strip())
        values.append(given.strip() if isinstance(given, str) and given.strip() else label.strip())
        if style == "danger" and danger is None:
            danger = label.strip()
    help_text = widget.get("helpText")
    return Question(
        prompt.strip(),
        labels,
        "choice",
        widget.get("multiSelect") is True,
        danger,
        values,
        help_text.strip() if isinstance(help_text, str) and help_text.strip() else None,
        widget.get("allowCustom") is True,
        widget.get("dismissOnMoveOn") is True,
        details,
        "widget",
    )


def _question(item: object) -> Question | None:
    if not isinstance(item, dict):
        return None
    fields = cast(dict[str, Any], item)
    question, options = fields.get("question"), fields.get("options", [])
    if not isinstance(question, str) or not question.strip() or not isinstance(options, list):
        return None
    texts = [str(option).strip() for option in cast(list[object], options)]
    if texts and (not FEWEST_OPTIONS <= len(texts) <= MOST_OPTIONS or not all(texts)):
        return None
    kind = fields.get("answer_kind", "choice" if texts else "text")
    if kind not in ANSWER_KINDS or (kind == "choice") != bool(texts):
        return None
    many, danger = fields.get("multi_select", False), fields.get("danger")
    if not isinstance(many, bool) or (danger is not None and danger not in texts):
        return None
    return Question(question.strip(), texts, kind, many, cast(str | None, danger), texts)


def newest(database: sqlite3.Connection, task_id: str) -> tuple[str, dict[str, Any]] | None:
    """The question the task still waits on: its newest question step, its call id and its
    arguments, while no model call of the task came after it. The answer is the user's next
    message, so a later call (one that read the answer, or a Connect card it led to) means the
    question was answered."""
    row = database.execute(
        f"SELECT call_id,arguments FROM task_steps WHERE task_id=? AND {ASKED} "
        "AND status='completed' ORDER BY rowid DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    if row is None or _called_since(database, task_id, str(row[0])):
        return None
    try:
        arguments = json.loads(row[1])
    except ValueError:
        arguments = {}
    return str(row[0]), cast(dict[str, Any], arguments) if isinstance(arguments, dict) else {}


def _called_since(database: sqlite3.Connection, task_id: str, call_id: str) -> bool:
    """Whether a model call of the task made calls after the result of `call_id` was kept."""
    return (
        database.execute(
            "SELECT 1 FROM messages WHERE task_id=? AND role='assistant' "
            "AND tool_calls IS NOT NULL AND id > (SELECT MAX(id) FROM messages "
            "WHERE task_id=? AND role='tool' AND tool_call_id=?) LIMIT 1",
            (task_id, task_id, call_id),
        ).fetchone()
        is not None
    )
