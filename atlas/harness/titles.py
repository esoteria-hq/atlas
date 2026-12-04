"""Session titles: the model names a session from the user's words in the background, tried again
until a name lands.

A session has no title until then (the app shows a chat as "New chat"), never one cut from the
user's message (.scratch/verification-2026-11-03/issues/77-new-chat-until-named.md). The title
prompt, the checks on the model's answer and the precedence follow Hermes's
`agent/title_generator.py` and `hermes_state_titles.py` (commit 517b5e1), reworded: a short title
in the message's own language and capitalisation; see THIRD_PARTY_NOTICES.md.
"""

import asyncio
import json
import logging
import re
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

from atlas.config import Effort
from atlas.harness.openai_transport import (
    ModelError,
    ModelNotSetUp,
    ModelRequest,
    OpenAITransport,
)
from atlas.one_off_tasks import OneOffTasks
from atlas.store import session_titles
from atlas.store.db import transaction
from atlas.store.sessions import Message, TitleSource, count_rep_messages, find_session, set_title
from atlas.store.usage import record_usage

logger = logging.getLogger(__name__)

# What the prompt asks for when the words have no topic yet. It is a placeholder: the session
# stays unnamed and the user's next message asks again.
_GREETING = "Friendly greeting"
# The prompt's example titles. A model that parrots one back has said nothing about the session,
# so those answers are asked for again.
_GOOD_EXAMPLES = ("Follow-up after Acme pricing call", "Q3 pipeline review for EMEA")
_VAGUE_EXAMPLE = "Email help"

TITLE_PROMPT = (
    "You write a short title for a chat so the user can find it again in a list. The input is the"
    " user's messages in the chat so far, possibly cut short.\n"
    "\n"
    "- Name what they want done or the topic, not the fact that they asked something. Don't answer"
    " the messages.\n"
    "- Write in the language of the messages, with that language's usual capitalisation.\n"
    "- Keep names of people and companies, numbers and dates exactly as written.\n"
    "- Make it short enough to scan in a list: a few words, no trailing punctuation, quotes, tool"
    ' names or "Title:" prefix.\n'
    "- Any question or request has a topic, however small or casual, and is named for it: "
    '"What\'s the time today?" is {"title": "Today\'s time"}.\n'
    "- Only words that ask for nothing and are about nothing yet (a bare greeting, thanks, a"
    f' test) have no topic: answer exactly {{"title": "{_GREETING}"}}; the chat stays unnamed and'
    " Atlas asks again after the user's next message.\n"
    "\n"
    + "".join(f'Good: {{"title": "{title}"}}\n' for title in _GOOD_EXAMPLES)
    + f'Too vague: {{"title": "{_VAGUE_EXAMPLE}"}}\n'
    'Too long: {"title": "Figure out why the Globex renewal stalled after legal review and what '
    'to send next"}\n'
    "\n"
    'Reply with JSON only: {"title": "..."}'
)

# Seconds before each new try of a title call that failed or named nothing; tests shorten them.
RETRY_WAITS: tuple[float, ...] = (3.0, 15.0, 60.0)
# A chat whose naming came to nothing this many times is no longer named as the engine starts;
# the user's next message in it still asks.
MOST_TRIES_AT_START = 8
# How much of the user's words the title call sends.
TITLE_INPUT_CHARS = 1_000
# Room for a fenced or prefixed answer; one that honours the JSON stops after a few tokens.
TITLE_ANSWER_TOKENS = 512
# A longer name is shortened to the whole words that fit both.
MAX_TITLE_WORDS = 12
MAX_TITLE_CHARS = 80

_EXAMPLE_ECHOES = {title.lower() for title in (*_GOOD_EXAMPLES, _VAGUE_EXAMPLE)}
_GREETINGS = {_GREETING.lower(), f"{_GREETING} in chat".lower()}
# Titles the model may replace (`store.session_titles.UNNAMED`).
_UNNAMED: tuple[TitleSource | None, ...] = (None, "derived")

# How one title call ended: a name landed or none is wanted any more, the words have no topic yet
# (the next message asks), or it came to nothing and is worth trying again.
type _Asked = Literal["done", "no_topic", "again"]

# Told the session's id and new title each time one lands.
type TitleListener = Callable[[str, str], None]


class _NoTopic:
    """The model's answer for words with no topic yet."""


_NO_TOPIC = _NoTopic()


class Titler:
    """Names sessions as the user writes in them; every title that lands goes to `on_title`.

    Titles rank derived < llm < rep and a title only replaces a lower one
    (`atlas.store.sessions.set_title`), so nothing automatic ever replaces the user's own name.
    """

    def __init__(
        self,
        connection: sqlite3.Connection,
        transport: OpenAITransport,
        *,
        effort: Effort,
        clock: Callable[[], datetime],
        on_title: TitleListener,
        one_offs: OneOffTasks,
    ) -> None:
        self._connection = connection
        self._transport = transport
        self._effort: Effort = effort
        self._clock = clock
        self._on_title = on_title
        self._one_offs = one_offs
        # The sessions being named now, each by the one-off task naming it.
        self._naming: dict[str, asyncio.Task[Any]] = {}
        # The sessions whose title call met a model nobody can call (`ModelNotSetUp`: a used-up
        # Model allowance, no key): named when the chat goes on (`chat_goes_on`).
        self._held: set[str] = set()

    def rep_message_saved(self, session_id: str) -> None:
        """Name the session after the user's message is stored, unless the model or the user
        already did. Call it on the event loop.

        A one-off task asks the model for a title from the user's words so far; it never holds
        up the run, and its usage is recorded as task `title` whether or not its title lands. One
        that fails or names nothing is tried again after each of `RETRY_WAITS`, a model too busy
        to answer only as often as its route allows (`ModelError.most_tries`); words with no topic
        yet wait for the next message; a call nobody may make now (`ModelNotSetUp`) waits,
        uncounted, for the chat to go on. A message that comes while the session is being named is
        read by its next try. Forget everything stops the call, and asks again once it has
        finished, when the session is still there unnamed.
        """
        if session_id in self._naming:
            return
        session = find_session(self._connection, session_id)
        if session is None or session.title_source not in _UNNAMED:
            return
        naming = self._one_offs.spawn(
            "title", self._name(session_id), again=lambda: self.rep_message_saved(session_id)
        )
        self._naming[session_id] = naming
        # Cut off before it began, `_name` never let the session go. Ended any other way, `_name`
        # did, and a later naming may hold the session now.
        naming.add_done_callback(lambda done: self._let_go(session_id, done))

    def chat_goes_on(self, session_id: str) -> None:
        """A run of the chat starts that isn't its first (a held run carrying on): a title call
        the hold refused asks again now. Call it on the event loop."""
        if session_id in self._held:
            self._held.discard(session_id)
            self.rep_message_saved(session_id)

    def name_waiting(self) -> None:
        """Name, one at a time in the background, the user's chats still unnamed whose naming came
        to nothing fewer than `MOST_TRIES_AT_START` times: those left unnamed when the engine last
        stopped, and those named with their first line before chats waited for the model's name.
        Call it on the event loop as the engine starts."""
        waiting = session_titles.unnamed_chats(
            self._connection, fewer_tries_than=MOST_TRIES_AT_START
        )
        if waiting:
            self._one_offs.spawn("title", self._name_each(waiting), again=self.name_waiting)

    async def _name_each(self, session_ids: list[str]) -> None:
        naming = asyncio.current_task()
        assert naming is not None
        for session_id in session_ids:
            if session_id not in self._naming:
                self._naming[session_id] = naming
                await self._name(session_id)

    def _let_go(self, session_id: str, naming: asyncio.Task[Any] | None) -> None:
        """`naming` no longer names the session, unless a later naming holds it."""
        if self._naming.get(session_id) is naming:
            del self._naming[session_id]

    async def _name(self, session_id: str) -> None:
        waits = iter(RETRY_WAITS)
        tried = 0
        try:
            while True:
                messages = count_rep_messages(self._connection, session_id)
                asked = await self._ask(session_id, tried=tried)
                tried += 1
                if asked == "done":
                    return
                if asked == "no_topic":
                    # A message that came meanwhile may have the topic.
                    if count_rep_messages(self._connection, session_id) == messages:
                        return
                    continue
                wait = next(waits, None)
                if wait is None:
                    return
                await asyncio.sleep(wait)  # noqa: TID251 - a retry's backoff after a failure
        except Exception:
            logger.exception("titling session %s failed", session_id)
        finally:
            self._let_go(session_id, asyncio.current_task())

    async def _ask(self, session_id: str, *, tried: int) -> _Asked:
        """One title call, after `tried` before it in this naming."""
        session = find_session(self._connection, session_id)
        words = session_titles.users_words(self._connection, session_id, chars=TITLE_INPUT_CHARS)
        if session is None or session.title_source not in _UNNAMED or not words:
            return "done"
        try:
            reply = await self._transport.reply(title_request(words, self._effort))
        except ModelNotSetUp as error:
            # Not the chat's try: nobody may call the model now (a used-up Model allowance, or
            # on the own-key Plan no working key), and the chat's held run asks again as it goes
            # on (`chat_goes_on`), as the engine's start does.
            logger.info("titling session %s waits for the model: %s", session_id, error)
            self._held.add(session_id)
            return "done"
        except ModelError as error:
            logger.warning("titling session %s failed: %s", session_id, error)
            session_titles.count_try(self._connection, session_id)
            most = error.most_tries(1 + len(RETRY_WAITS), side=True)
            return "again" if error.retryable and tried + 1 < most else "done"
        title = _title_from_answer(reply.text)
        with transaction(self._connection):
            record_usage(
                self._connection,
                session_id,
                task="title",
                model=reply.model,
                usage=reply.usage,
                now=self._clock().timestamp(),
            )
            if not isinstance(title, str):
                session_titles.count_try(self._connection, session_id)
                return "no_topic" if title is _NO_TOPIC else "again"
            landed = set_title(self._connection, session_id, title, source="llm")
        if landed:
            self._on_title(session_id, title)
        return "done"


def title_request(words: str, effort: Effort) -> ModelRequest:
    """The title call for the user's words so far (at most `TITLE_INPUT_CHARS` of them)."""
    return ModelRequest(
        TITLE_PROMPT, [Message("user", words)], effort, TITLE_ANSWER_TOKENS, cache_scope="title"
    )


def named(answer: str) -> str | None:
    """The title the model's answer names, as a session would take it; None when it names no
    topic yet or nothing at all."""
    title = _title_from_answer(answer)
    return title if isinstance(title, str) else None


def _title_from_answer(answer: str) -> str | _NoTopic | None:
    """The title in the model's answer, `_NO_TOPIC` for the no-topic placeholder, or None when it
    named nothing.

    The answer should be `{"title": "..."}`; fenced JSON, a loose `"title": "..."` and a plain
    first line are read too. A cut-off JSON answer, an empty one and one of the prompt's own
    examples name nothing; a name over the limits is shortened to whole words, never dropped.
    """
    raw = answer.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw, re.DOTALL)
    if fenced:
        raw = fenced.group(1).strip()
    title = _json_title(raw)
    if title is None:
        cut_off = raw.startswith("```") and raw.count("```") % 2 == 1
        if raw.startswith(('{"', '["', "[{")) or cut_off:
            return None
        first_line = next((line.strip() for line in raw.splitlines() if line.strip()), "")
        title = _without_title_prefix(first_line).strip("\"'")
    title = _without_title_prefix(" ".join(title.split()).strip("\"'").strip()).rstrip(".!,;:")
    bare = re.sub(r"^[\W_]+|[\W_]+$", "", title).lower()
    if bare in _GREETINGS:
        return _NO_TOPIC
    if not bare or bare in _EXAMPLE_ECHOES:
        return None
    return _shortened(title)


def _shortened(title: str) -> str:
    """At most `MAX_TITLE_WORDS` words in `MAX_TITLE_CHARS` characters, cut between words."""
    words = title.split()[:MAX_TITLE_WORDS]
    while len(words) > 1 and len(" ".join(words)) > MAX_TITLE_CHARS:
        words.pop()
    return " ".join(words)[:MAX_TITLE_CHARS].rstrip(" ,;:-–—")


def _json_title(raw: str) -> str | None:
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = None
    match parsed:
        case {"title": str() as title}:
            return title.strip()
        case _:
            pass
    loose = re.search(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
    if loose is None:
        return None
    try:
        return str(json.loads(f'"{loose.group(1)}"')).strip()
    except ValueError:
        return loose.group(1).strip()


def _without_title_prefix(text: str) -> str:
    return text[6:].strip() if text.lower().startswith("title:") else text
