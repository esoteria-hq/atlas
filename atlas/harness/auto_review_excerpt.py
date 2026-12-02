"""The chat excerpt Auto Review reads, chosen as Grok's `smart-mode-classifier-context.js` chooses
it (Cursor 3.23.23; THIRD_PARTY_NOTICES.md): the user's last 2 messages and last 2 answers to
Atlas's question cards as the only trusted instructions, Atlas's last 4 messages as untrusted
narration, each cut at 4,000 characters; and for work on the cloud computer, every earlier browser
or computer input and text output since the user's request, untrusted too (Grok: "for computer
work every earlier Computer input and text output since the user's request, screenshots left
out"). A tool result (an email, a web page, an app's event) and any message Atlas wrote in the
user's place is never the user's. The whole excerpt holds at most Grok's budget, cut as Grok's
`truncateSmartModeClassifierContext` cuts it (`within_budget`)."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal, cast

from atlas.store.question_steps import SEND_TO_USER, WIDGET
from atlas.store.sessions import Message
from atlas.tool_names import current_call
from atlas.tools.registry import ASK_USER_QUESTION, works_a_screen

USER_MESSAGES = 2
QUESTION_ANSWERS = 2
ATLAS_MESSAGES = 4
MESSAGE_CHARS = 4000
# The newest computer steps kept (inputs and outputs counted apart), so a long session's
# trajectory can't crowd the review out (Grok Bot's
# `SAND_AUTO_REVIEW_CLASSIFIER_MAX_COMPUTER_MESSAGES`).
COMPUTER_STEPS = 10
# The most characters the whole excerpt holds: Grok's sand budget,
# `SAND_AUTO_REVIEW_CLASSIFIER_MAX_STRUCTURAL_CONTEXT_CHARS`, (2 + 4 + 2) messages of 4,000.
EXCERPT_CHARS = (USER_MESSAGES + ATLAS_MESSAGES + QUESTION_ANSWERS) * MESSAGE_CHARS


@dataclass(frozen=True)
class ComputerStep:
    """One earlier step of work on the cloud computer: a call Atlas made (its tool and arguments)
    or the text it got back. Never a picture: none is stored in the conversation."""

    kind: Literal["input", "output"]
    content: str


@dataclass(frozen=True)
class Excerpt:
    """What Auto Review reads of the conversation, oldest first: the user's own words and their
    answers to question cards (trusted), and Atlas's own messages (untrusted narration)."""

    user_messages: tuple[str, ...]
    question_answers: tuple[str, ...]
    atlas_messages: tuple[str, ...]
    # Untrusted too; only for a call that works the cloud computer (`computer_steps`).
    computer_steps: tuple[ComputerStep, ...] = ()


def excerpt_of(messages: Sequence[Message]) -> Excerpt:
    """The excerpt of a session's messages, oldest first. A user message that answers Atlas's
    question card is that card's answer ("Q: … / A: …"), not one of the user's messages; one
    Atlas wrote (`from_atlas`, compression's summary) is neither. What the user's message stores
    is read, never the framing sent to the model in its place (Compose's screen text)."""
    users: list[str] = []
    answers: list[str] = []
    atlas: list[str] = []
    asked: list[str] | None = None
    for message in messages:
        if message.role == "assistant":
            if message.content.strip():
                atlas.append(message.content.strip())
            questions = _questions(message)
            if questions is not None:
                asked = questions
        elif message.role == "user":
            if message.summary or message.display_metadata.from_atlas:
                continue
            words = message.content.strip()
            if not words:
                continue
            if asked is not None:
                answers.append("\n".join([*(f"Q: {q}" for q in asked), f"A: {words}"]))
                asked = None
            else:
                users.append(words)
    return Excerpt(
        user_messages=_last(users, USER_MESSAGES),
        question_answers=_last(answers, QUESTION_ANSWERS),
        atlas_messages=_last(atlas, ATLAS_MESSAGES),
    )


def computer_steps(messages: Sequence[Message], *, leaving_out: str) -> tuple[ComputerStep, ...]:
    """The browser and computer calls of the session's messages since the user's latest request,
    each followed by what it gave back, oldest first; the newest `COMPUTER_STEPS`, each cut at
    4,000 characters. The call under review (`leaving_out`, its call id) is not one of them. An
    answer to a question card is no new request; words Atlas started a run with are, and in a
    Subagent's session so is its assignment."""
    steps: list[ComputerStep] = []
    computer_calls: set[str] = set()
    asked = False
    for message in messages:
        if message.role == "assistant":
            asked = asked or _questions(message) is not None
            for call in message.tool_calls:
                if works_a_screen(call.name) and call.call_id != leaving_out:
                    computer_calls.add(call.call_id)
                    steps.append(ComputerStep("input", f"{call.name} {call.arguments}"))
        elif message.role == "tool":
            if message.tool_call_id in computer_calls:
                steps.append(ComputerStep("output", message.content))
        elif message.role == "user" and not message.summary:
            if not asked:
                steps.clear()
            asked = False
    return tuple(
        ComputerStep(step.kind, step.content[:MESSAGE_CHARS]) for step in steps[-COMPUTER_STEPS:]
    )


def _questions(message: Message) -> list[str] | None:
    """The questions a message's question step asked, None when it made no such step: an
    AskUserQuestion, a chat's SendToUser widget, or a call stored under the old `ask_user`
    (`atlas.tool_names`), which reads as a widget."""
    asked: list[str] | None = None
    for call in message.tool_calls:
        name, written = current_call(call.name, call.arguments)
        try:
            arguments: object = json.loads(written)
        except ValueError:
            arguments = None
        given = cast(dict[str, object], arguments) if isinstance(arguments, dict) else {}
        if name != ASK_USER_QUESTION and not (name == SEND_TO_USER and given.get("type") == WIDGET):
            continue
        widget = given.get("widget")
        listed = [cast(object, widget)] if isinstance(widget, dict) else given.get("questions")
        items = cast(list[object], listed) if isinstance(listed, list) else []
        asked = []
        for item in items:
            match item:
                case {"question": str() as words} | {"prompt": str() as words}:
                    asked.append(words.strip())
                case _:
                    pass
    return asked


def _last(texts: list[str], count: int) -> tuple[str, ...]:
    return tuple(text[:MESSAGE_CHARS] for text in texts[-count:])


def within_budget(excerpt: Excerpt, most: int = EXCERPT_CHARS) -> Excerpt:
    """`excerpt` cut to `most` characters in all, as Grok cuts it: while over, Atlas's oldest
    message goes (one always kept), then the oldest computer step, then the oldest question
    answer, then the user's oldest message; still over, each part is cut short in turn, the
    user's words first, so the newest and the user's own stay longest."""
    parts = {
        "atlas": list(excerpt.atlas_messages),
        "computer": [step.content for step in excerpt.computer_steps],
        "answers": list(excerpt.question_answers),
        "users": list(excerpt.user_messages),
    }

    def total() -> int:
        return sum(len(text) for texts in parts.values() for text in texts)

    for name in parts:
        while total() > most and len(parts[name]) > 1:
            parts[name].pop(0)
    if total() > most:
        left = most
        for name in ("users", "answers", "computer", "atlas"):
            cut: list[str] = []
            for text in parts[name]:
                cut.append(text[: max(left, 0)])
                left -= len(cut[-1])
            parts[name] = cut
    kept_steps = excerpt.computer_steps[len(excerpt.computer_steps) - len(parts["computer"]) :]
    return replace(
        excerpt,
        user_messages=tuple(text for text in parts["users"] if text),
        question_answers=tuple(text for text in parts["answers"] if text),
        atlas_messages=tuple(text for text in parts["atlas"] if text),
        computer_steps=tuple(
            ComputerStep(step.kind, text)
            for step, text in zip(kept_steps, parts["computer"], strict=True)
            if text
        ),
    )
