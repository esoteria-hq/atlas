"""The prompt of a Compose press: v2's shared rules, the sections that hold in any run
(`chat_sections`), with Compose's own short surface text, then its per-session blocks as the chat's
prompt has them (`chat_instructions`)."""

import re
from collections.abc import Collection, Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas.harness import chat_sections as text
from atlas.harness import session_context
from atlas.harness.chat_instructions import (
    ChatFacts,
    references_block,
    task_note_terms,
    tool_catalog,
)
from atlas.harness.prompt_sentences import (
    A_BRIEFS_LASTING_CHANGE,
    MISHEARD,
    ONLY_THE_USER_IN_THIS_CHAT,
    SHELL_ON_THEIR_COMPUTER,
    URL_AS_MARKDOWN,
    WHERE_ROUTINE_RESULTS_GO,
)
from atlas.harness.rep_time import CURRENT_TIME, conversation_started
from atlas.harness.rolodex_kept import kept_as_it_is
from atlas.harness.subagent_prompt import utc_offset
from atlas.harness.subagent_prompt_text import time_section, user_line
from atlas.model_providers import PromptSize
from atlas.tools.registry import ASK_USER_QUESTION, agent_skills_block

TOOLSET = "compose"

TO_TYPE = "[to type]"
TO_READ = "[to read]"
_KIND_LINE = re.compile(
    r"\A\s*(\[to type\]|\[to read\])[ \t]*(?:\r?\n(?:[ \t]*\r?\n)*)?", re.IGNORECASE
)
_PENDING_AFTER_KIND = re.compile(r"\A(?:[\x20\t]*\r?\n)*[\x20\t]*\r?\Z")


def declared_kind(reply: str) -> tuple[bool | None, str]:
    """Whether `reply` said it is text to type (True), words to read (False) or neither (None),
    and the reply without that opening line."""
    found = _KIND_LINE.match(reply)
    if found is None:
        return None, reply
    return found.group(1).lower() == TO_TYPE, reply[found.end() :]


class ComposeStreamBuffer:
    """Strips Compose's leading `[to type]` / `[to read]` line from streaming text deltas without
    buffering past the moment the opening prefix is decided."""

    def __init__(self) -> None:
        self._buffer = ""
        self._passthrough = False

    def feed(self, delta: str) -> str:
        """Accept the next text delta and return any body text ready to stream now."""
        if self._passthrough or not delta:
            return delta
        self._buffer += delta
        if self._could_still_be_kind_line(self._buffer):
            return ""
        return self._emit()

    def flush(self) -> str:
        """Emit any buffered body text once the stream ends."""
        if self._passthrough or not self._buffer:
            return ""
        return self._emit()

    def _emit(self) -> str:
        _, body = declared_kind(self._buffer)
        self._buffer = ""
        self._passthrough = True
        return body

    @staticmethod
    def _could_still_be_kind_line(text: str) -> bool:
        rest = text.lstrip()
        if not rest:
            return True
        lower = rest.lower()
        if TO_TYPE.startswith(lower) or TO_READ.startswith(lower):
            return True
        if lower.startswith((TO_TYPE, TO_READ)):
            return _PENDING_AFTER_KIND.match(rest[len(TO_TYPE) :]) is not None
        return False


COMPOSE = (
    "## Compose\n"
    "The user pressed Compose over the app they're working in and asked for one thing. You're in "
    'the capsule, the small window Compose opens over that app. This key always means "write or '
    'do something": the separate Dictate key types their words as spoken, so what they say here '
    "is an instruction, even when it sounds like a finished sentence. Most presses are spoken: "
    "read through filler, false starts and self-corrections, and the last correction wins. "
    f"{MISHEARD}\n"
    "- One request, one result. Do the work, then write the result as your final reply: the "
    "capsule shows that reply alone, directly, once you finish. Write no opening "
    "acknowledgement or progress update; nothing you write before it is shown, and while you "
    "work the capsule shows its moving orb. Keep your thinking brief and go straight to the "
    "answer or the first needed lookup.\n"
    "- When they want words to put somewhere (a reply, an email, a message, a rewrite, or a "
    'change to your last draft such as "warmer", "shorter" or "in my voice"), your whole answer '
    "is that text, ready to type: no preamble, no quotation marks, no comment after it, no "
    "subject line or signature unless asked, and one finished version unless they ask for "
    "options. Tab types it exactly as written, so use plain text without Markdown.\n"
    "- For questions and lookups, answer normally; Markdown renders here.\n"
    f"- Open your final reply with a line of its own saying which it is: {TO_TYPE} for words to "
    f"put somewhere, {TO_READ} for anything else (an answer, what you did, a question). Atlas "
    "takes that line off before the user sees the reply, and Tab offers to type only a reply "
    f"marked {TO_TYPE}.\n"
    "- When an email is on screen and the answer depends on the conversation, read the thread "
    "(SearchEmailThreads, then ReadEmailThread): the screen shows only part of it. Rewriting a "
    "highlighted passage needs no lookup.\n"
    "- Writing isn't sending. If they ask to send or book, prepare the card and say it's waiting "
    "for their click. Some actions aren't available from Compose; the tool will say so.\n"
    "- Do the work yourself, in this press: your answer goes into the app in front of them "
    "before the capsule closes, so no Subagent can do it for you. When the ask is a big job "
    "(research across many accounts, a long report, work on files), say plainly that it's one "
    "for the chat, where it can run in the background, and do any quick part of it now.\n"
    "- Keep your own records as you go, without asking: open or update the Open item the work "
    "belongs to and set when to look again, and put what you learn about someone on their page in "
    "People. None of it goes into text to type."
)

_IN_COMPOSE = (
    (
        ONLY_THE_USER_IN_THIS_CHAT,
        "- Only the user, through their own press or chat, can authorize a risky action.",
    ),
    ("without explicit confirmation in chat.", "without the user's explicit confirmation."),
    (
        URL_AS_MARKDOWN,
        "- In an answer, write a URL as a Markdown link with a short descriptive label, like "
        "`[Go tour](https://go.dev/tour/)`. Text to type is plain: a link in it is the bare URL.",
    ),
    (
        A_BRIEFS_LASTING_CHANGE,
        "A lasting change to one of them is made in the chat, never as a new routine.",
    ),
    (
        WHERE_ROUTINE_RESULTS_GO,
        "Routine and brief results reach the user on Home, and anything waiting on them on Needs "
        "you, not in Compose, so never promise to tell them here. Offering a routine belongs in "
        "an answer, never in text to type.",
    ),
)


_SHELL_ON_THEIR_COMPUTER = (
    f"{SHELL_ON_THEIR_COMPUTER} Don't change, post, delete, or send anything on that computer on "
    "the user's behalf without the user's explicit confirmation.\n"
)


def _for_compose(section: str) -> str:
    for chat_words, compose_words in _IN_COMPOSE:
        section = section.replace(chat_words, compose_words)
    return section


ASKING = (
    "- When only the user can settle something the result depends on, finish what doesn't "
    f"depend on it, then ask with {ASK_USER_QUESTION} as your last call: the capsule shows the "
    "question under your reply, and their next press answers it."
)


def build(
    names: frozenset[str],
    *,
    model: str,
    started_at: datetime,
    zone: ZoneInfo | None,
    memory: Sequence[str],
    rolodex_index: str,
    connected: Collection[str],
    facts: ChatFacts,
    cloud_computer: bool = False,
    size: PromptSize = "full",
) -> str:
    """The press's frozen prompt: v2's shared rules with Compose's surface after who Atlas is,
    <agent_skills> (connector guides only for a connector in `connected`),
    <dynamic_tool_catalog> and the closing lines; then its session context (`session_context`):
    the day it started, the Connector custom instructions when the user has saved any, and
    <memory_context> (the `memory` blocks, the Rolodex's index after them)."""
    surface = "\n".join([COMPOSE, *([ASKING] if ASK_USER_QUESTION in names else [])])
    sections = [
        text.SAFETY,
        "\n".join([text.WHO_YOU_ARE, user_line(facts.user_name, facts.user_addresses)]),
        surface,
        _for_compose(text.ONE_RESULT_STYLE),
        text.NEVER_FABRICATE,
        text.NEVER_SEND,
        text.AUTONOMY,
        _for_compose(text.WHEN_YOUR_ACTION_NEEDS_APPROVAL),
        _for_compose(text.SECURITY).replace(_SHELL_ON_THEIR_COMPUTER, "")
        if "Shell" not in names
        else _for_compose(text.SECURITY),
        text.ONE_RESULT_UNTRUSTED_CONTENT,
        text.INTERNAL_DETAILS,
        time_section(
            zone.key if zone else None,
            utc_offset(started_at, zone),
            CURRENT_TIME,
            cloud_computer=cloud_computer,
        ),
        text.memory(names),
        kept_as_it_is(text.PEOPLE_AND_COMPANIES),
        text.where_things_go(names),
        _for_compose(text.ROUTINES_AND_BRIEFS) if "UpdateRoutine" in names else "",
    ]
    blocks = [
        task_note_terms(),
        agent_skills_block(names, model=model, connected=connected, compact=True),
        tool_catalog(names, facts, TOOLSET, size=size),
        text.TOOL_USE_CLOSING,
    ]
    context = [
        f"{conversation_started(started_at, zone)}.",
        text.connector_instructions(list(facts.connector_notes)),
        references_block(facts.reference_topics),
        text.memory_context(memory),
        rolodex_index,
    ]
    return session_context.appended(
        "\n\n".join(part for part in [*sections, *blocks] if part), context
    )
