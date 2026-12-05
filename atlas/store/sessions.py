"""Sessions and messages: their history, tool calls and results included, read back for the model
and for the rep; compression's rewrite of the history. A session's frozen prompt and pinned
tools are `frozen_prompts`'."""

import json
import sqlite3
import time
from collections.abc import Callable, Iterable, Sequence
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal, cast

from atlas import config
from atlas.credential_values import redact_json, redact_values
from atlas.pictures import Picture
from atlas.source_refs import SourceRef, read_sources, sources_json
from atlas.store import frozen_prompts, saved_results, trace_outbox, traces
from atlas.store.chat_lifecycles import WORK_AREAS
from atlas.store.db import transaction
from atlas.store.display_metadata import DisplayMetadata as DisplayMetadata
from atlas.store.display_metadata import Rating as Rating
from atlas.store.display_metadata import chat_display_json, display_json, display_of
from atlas.store.forgetting import Sessions
from atlas.store.lifecycles import TASKS
from atlas.work_areas import WorkArea

type Source = Literal["chat", "compose", "job", "event", "round"]
type Role = Literal["user", "assistant", "tool"]
# Who named a session, lowest rank first: a placeholder Atlas wrote itself (a chat Atlas started;
# once a chat's first line, before chats waited for the model's name), the model, or the rep.
type TitleSource = Literal["derived", "llm", "rep"]
type JsonObject = dict[str, Any]

# How much of a session's first message its list entry previews (Hermes shows 60 characters).
PREVIEW_CHARS = 60
# How many words a search snippet shows around the matches.
SNIPPET_TOKENS = 12
# The messages the rep sees: active ones, and those compression summarized (still shown), but
# never compression's summary itself.
SHOWN = "((active = 1 OR compacted = 1) AND summary = 0)"
# Not Atlas's words for the model alone (a hidden wake), which the user never sees.
NOT_HIDDEN = "coalesce(json_extract(display_metadata, '$.hidden'), 0) = 0"
# A page's ask-box conversation (a meeting's, a person's, a document's) is that page's, never
# an ordinary chat.
_NOT_A_PAGE_ASK = (
    "NOT EXISTS (SELECT 1 FROM meetings WHERE chat_session_id=sessions.id)"
    " AND NOT EXISTS (SELECT 1 FROM page_asks WHERE session_id=sessions.id)"
)
# A brief the rep asked for runs in a chat session of its own: Atlas's work, never one of the
# rep's chats (the export and Forget everything leave it, and the brief, alone).
_NOT_A_BRIEF = (
    "NOT EXISTS (SELECT 1 FROM briefs JOIN tasks ON tasks.id = briefs.task_id"
    " WHERE tasks.session_id = sessions.id)"
)
# Whether a session (`sessions`) is one of the rep's chats, as their chat list shows them.
REPS_CHAT = f"sessions.source = 'chat' AND {_NOT_A_PAGE_ASK} AND {_NOT_A_BRIEF}"
_TITLE_RANK: dict[TitleSource, int] = {"derived": 1, "llm": 2, "rep": 3}


@dataclass(frozen=True)
class Session:
    id: str
    source: Source
    model: str
    started_at: float
    last_activity_at: float
    message_count: int
    # None until the session has a title.
    title: str | None = None
    title_source: TitleSource | None = None
    # The trigger's own instructions, in the context tier of every build of its prompt.
    instructions: str | None = None
    # The version of the main instructions its frozen prompt was built from; None before one.
    prompt_version: str | None = None
    # The surface section its prompt is built with when not its trigger's own (a card's
    # discussion, a job, reads Chat's); None for the trigger's.
    surface: str | None = None


@dataclass(frozen=True)
class ToolCall:
    """A function call the model made: `arguments` is the JSON text it sent, kept verbatim."""

    call_id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class StoredNote:
    """What Atlas wrote into the conversation after a message, sent after it as written on every
    later call (docs/adr/2026-10-22-the-conversation-is-written-once.md): a Task note (labelled
    `evidence` on the user channel, then the `trusted` developer part), or `news` the newest
    tool result carries, engine-owned, for what happened while the run worked."""

    evidence: str = ""
    trusted: str = ""
    news: str = ""

    def text(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def read(cls, text: str) -> "StoredNote":
        return cls(**json.loads(text))


@dataclass(frozen=True)
class Message:
    """One message in a session's history, in the one format the harness stores and sends.

    A tool message is one call's result: `content` is the tool's output, `tool_call_id` the call
    it answers.
    """

    role: Role
    content: str
    # The exact text sent to the model in place of `content`, stored only when the two differ:
    # None (NULL) means the model is sent `content`, so rewriting `content` rewrites what it reads.
    api_content: str | None = None
    # Assistant: the model's reasoning items (encrypted, or Kimi's and DeepSeek's as text), resent
    # verbatim before its text.
    reasoning_items: Sequence[JsonObject] = ()
    # Assistant: the function calls it made, in order, after its text.
    tool_calls: Sequence[ToolCall] = ()
    # Tool: the call this result answers, and that call's tool.
    tool_call_id: str | None = None
    tool_name: str | None = None
    display_metadata: DisplayMetadata = DisplayMetadata()
    # Compression's summary of the messages before it: a `user` message sent ahead of every
    # other active one, its framed text in `api_content`; never shown to the rep.
    summary: bool = False
    # Assistant: the model that wrote `reasoning_items`, the only one they are sent back to.
    reasoning_model: str | None = None
    # User: images sent after its text on this run's calls only; never stored, so a later run
    # sends its words alone.
    pictures: Sequence[Picture] = ()
    # Engine-recorded evidence identity; provider content cannot supply these references.
    source_refs: tuple[SourceRef, ...] = ()
    # What Atlas wrote into the conversation after this message, oldest first (`add_note`): sent
    # with it on every later call, the same bytes each time.
    notes: Sequence[StoredNote] = ()


@dataclass(frozen=True)
class StoredMessage:
    """An active message and the id it is stored under."""

    id: int
    message: Message


@dataclass(frozen=True)
class DisplayMessage:
    """A stored message as the rep sees it: what they wrote, never the copy sent to the model.

    An assistant message lists the calls it made; a tool message names the call it answers.
    """

    id: int
    role: Role
    content: str
    created_at: float
    tool_calls: Sequence[ToolCall] = ()
    tool_call_id: str | None = None
    display_metadata: DisplayMetadata = DisplayMetadata()
    # Archived by compression; task-scoped coverage decides whether a resumed task still needs it.
    compacted: bool = False


def find_session(connection: sqlite3.Connection, session_id: str) -> Session | None:
    """The stored session, or None when no message has been sent to it yet."""
    row = connection.execute(
        "SELECT id, source, model, started_at, last_activity_at, message_count, title,"
        " title_source, instructions, prompt_version, surface FROM sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    return Session(*row) if row else None


# The sources of the user's own sessions, chats and Compose (a page ask or brief among them is
# still listed apart, `the_reps_sessions`).
LISTED_SOURCES = frozenset({"chat", "compose"})


def the_reps_sessions(connection: sqlite3.Connection) -> list[Session]:
    """Every session the rep had with Atlas, most recently active first: their chats (a meeting's
    page asks are the meeting's) and Compose. Jobs', events' and briefs' sessions are Atlas's own
    work."""
    rows = connection.execute(
        "SELECT id, source, model, started_at, last_activity_at, message_count, title,"
        " title_source, instructions, prompt_version FROM sessions"
        " WHERE source IN ('chat', 'compose')"
        f" AND {_NOT_A_PAGE_ASK} AND {_NOT_A_BRIEF}"
        " ORDER BY last_activity_at DESC, rowid DESC"
    ).fetchall()
    return [Session(*row) for row in rows]


def sources(connection: sqlite3.Connection, session_ids: Sequence[str]) -> dict[str, Source]:
    """What started each of `session_ids` that exists: a chat, Compose, a job, an event, a round."""
    if not session_ids:
        return {}
    marks = ",".join("?" * len(session_ids))
    rows = connection.execute(
        f"SELECT id, source FROM sessions WHERE id IN ({marks})", tuple(session_ids)
    )
    return {row[0]: row[1] for row in rows}


def in_chats(connection: sqlite3.Connection, session_ids: Sequence[str]) -> set[str]:
    """Which of `session_ids` are chats whose cards the chat shows: never a page's or a
    meeting's ask box, which has nowhere to show one."""
    if not session_ids:
        return set()
    marks = ",".join("?" * len(session_ids))
    rows = connection.execute(
        f"SELECT id FROM sessions WHERE id IN ({marks}) AND source = 'chat' AND {_NOT_A_PAGE_ASK}",
        tuple(session_ids),
    )
    return {row[0] for row in rows}


def started_from(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    area: WorkArea | None,
    starter: str | None,
) -> None:
    """The chat was started from `area`'s page, with `starter`: each is kept the first time it is
    given and never changed after."""
    with transaction(connection):
        if area is not None:
            WORK_AREAS.move(connection, session_id, area, sources=("unset",))
        if starter is not None:
            connection.execute(
                "UPDATE sessions SET starter = ? WHERE id = ? AND starter IS NULL",
                (starter, session_id),
            )


# Each session asked about, with the session of every task up its Subagents' chain: a Subagent's
# work has the area of the chat it works for.
_UP_TO_THE_CHAT = (
    "WITH RECURSIVE up(asked, task_id, parent_id, session_id) AS ("
    " SELECT t.session_id, t.id, t.parent_id, t.session_id FROM tasks t"
    " WHERE t.session_id IN ({marks})"
    " UNION SELECT up.asked, p.id, p.parent_id, p.session_id FROM up"
    " JOIN tasks p ON p.id = up.parent_id)"
    " SELECT up.asked, s.area FROM up JOIN sessions s ON s.id = up.session_id"
    " WHERE s.area IS NOT NULL"
    " UNION SELECT id, area FROM sessions WHERE id IN ({marks}) AND area IS NOT NULL"
)


def areas(connection: sqlite3.Connection, session_ids: Iterable[str]) -> dict[str, WorkArea]:
    """The work area of each of `session_ids` that has one: its own, or the chat's whose
    Subagent's it is."""
    asked = sorted(set(session_ids))
    if not asked:
        return {}
    marks = ",".join("?" * len(asked))
    rows = connection.execute(_UP_TO_THE_CHAT.format(marks=marks), (*asked, *asked))
    return {str(session_id): cast(WorkArea, area) for session_id, area in rows}


def area_of(connection: sqlite3.Connection, session_id: str | None) -> WorkArea | None:
    """`session_id`'s work area (`areas`), None for none."""
    return areas(connection, [session_id]).get(session_id) if session_id else None


def started_by_atlas(connection: sqlite3.Connection, message_id: int | None) -> bool:
    """Whether the message that started a turn is Atlas's own (a click waking it, a change it
    noticed), so nobody waits on that turn."""
    if message_id is None:
        return False
    row = connection.execute(
        "SELECT json_extract(display_metadata, '$.from_atlas') FROM messages WHERE id = ?",
        (message_id,),
    ).fetchone()
    return bool(row and row[0])


def latest_session(connection: sqlite3.Connection, *, source: Source, since: float) -> str | None:
    """The id of the most recently active stored session of `source` with activity at or after
    `since`, or None."""
    row = connection.execute(
        "SELECT id FROM sessions WHERE source = ? AND last_activity_at >= ?"
        " ORDER BY last_activity_at DESC, rowid DESC LIMIT 1",
        (source, since),
    ).fetchone()
    return row[0] if row else None


def create_session(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    source: Source,
    model: str,
    now: float,
    instructions: str | None = None,
    surface: str | None = None,
) -> None:
    with transaction(connection):
        connection.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at, instructions)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, source, model, now, now, instructions),
        )
        # Only a session read on another surface than its trigger's says which.
        if surface is not None:
            connection.execute(
                "UPDATE sessions SET surface = ? WHERE id = ?", (surface, session_id)
            )


model_task_context: ContextVar[str | None] = ContextVar("model_task", default=None)


def add_message(
    connection: sqlite3.Connection,
    session_id: str,
    message: Message,
    *,
    now: float,
    task_id: str | None = None,
) -> int:
    """Append a message to the session's history and count it (and its tool calls); returns the
    message's id. A model text equal to the content is stored as NULL."""
    task_id = task_id or model_task_context.get()
    content = redact_values(message.content)
    message = replace(
        message,
        content=content,
        api_content=_model_text(content, message.api_content),
        tool_calls=tuple(
            replace(call, arguments=redact_json(call.arguments)) for call in message.tool_calls
        ),
    )
    reasoning = json.dumps(list(message.reasoning_items)) if message.reasoning_items else None
    calls = (
        json.dumps([asdict(call) for call in message.tool_calls], ensure_ascii=False)
        if message.tool_calls
        else None
    )
    display = display_json(message.display_metadata)
    with transaction(connection):
        cursor = connection.execute(
            "INSERT INTO messages (session_id, role, content, api_content, reasoning_items,"
            " reasoning_model, tool_calls, tool_call_id, tool_name, display_metadata, summary,"
            " created_at, task_id, source_refs, chat_display_metadata) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                message.role,
                message.content,
                message.api_content,
                reasoning,
                message.reasoning_model if reasoning else None,
                calls,
                message.tool_call_id,
                message.tool_name,
                display,
                message.summary,
                now,
                task_id,
                sources_json(message.source_refs) if message.source_refs else None,
                chat_display_json(message.display_metadata),
            ),
        )
        connection.execute(
            "UPDATE sessions SET message_count = message_count + 1,"
            " tool_call_count = tool_call_count + ?, last_activity_at = ? WHERE id = ?",
            (len(message.tool_calls), now, session_id),
        )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


class NotARepMessage(LookupError):
    """The message named is not one of the rep's messages still in the session's conversation."""


class CompactedMessage(NotARepMessage):
    """The rep's message named was compacted: compression summarized it, so it can't be edited."""


def check_editable_message(
    connection: sqlite3.Connection, session_id: str, message_id: int
) -> None:
    """Validate an edit target without changing history or the work waiting on that history."""
    found = connection.execute(
        "SELECT active, compacted FROM messages"
        " WHERE id = ? AND session_id = ? AND role = 'user' AND summary = 0",
        (message_id, session_id),
    ).fetchone()
    if found == (0, 1):
        raise CompactedMessage(
            f"Message {message_id} was compacted: Atlas summarized it to keep this long"
            " session going, so it can no longer be edited."
        )
    if found is None or found[0] != 1:
        raise NotARepMessage(f"Message {message_id} is not one of the rep's in this session.")


def deactivate_from(connection: sqlite3.Connection, session_id: str, message_id: int) -> None:
    """Take one of the rep's messages, and every message after it, out of the conversation.

    Edit and regenerate do this before resubmitting. The messages stay stored but are never sent
    to the model or shown to the rep again. "After" is by id, whatever the role, so replies, tool
    calls and tool results all go; compression's summary, which stands for messages before
    them, stays. Raises NotARepMessage, changing nothing, when `message_id` isn't an active rep
    message of this session: CompactedMessage when compression summarized it.
    """
    with transaction(connection):
        check_editable_message(connection, session_id, message_id)
        connection.execute(
            "UPDATE messages SET active = 0"
            " WHERE session_id = ? AND id >= ? AND active = 1 AND summary = 0",
            (session_id, message_id),
        )


def _model_text(content: str, api_content: str | None) -> str | None:
    """`api_content` as stored: None when the model is sent the content itself."""
    if api_content is None:
        return None
    text = redact_values(api_content)
    return None if text == content else text


def set_model_text(connection: sqlite3.Connection, message_id: int, text: str) -> None:
    """Message `message_id`'s model text becomes `text`, stored as NULL when it equals the
    content, whether or not the message is still active."""
    with transaction(connection):
        connection.execute(
            "UPDATE messages SET api_content = NULLIF(?, content) WHERE id = ?", (text, message_id)
        )


def set_model_texts(
    connection: sqlite3.Connection, session_id: str, texts: Sequence[tuple[int, str]]
) -> None:
    """In one transaction, each active message named gets the text the model reads in place of
    its content (`api_content`), stored as NULL when it equals the content; what it shows and
    searches is kept. Compression's tidy pass and a routine run's start write it."""
    with transaction(connection):
        connection.executemany(
            "UPDATE messages SET api_content = NULLIF(?, content)"
            " WHERE id = ? AND session_id = ? AND active = 1",
            [(text, message_id, session_id) for message_id, text in texts],
        )


def compact(
    connection: sqlite3.Connection,
    session_id: str,
    message_ids: Sequence[int],
    summary: Message,
    *,
    now: float,
) -> int:
    """Compression's rewrite, in one transaction: the active messages `message_ids` become
    compacted (kept, searchable and shown). The new summary covers those originals for its task;
    older tasks can still read originals outside their own summary coverage. Returns its id."""
    marks = ", ".join("?" for _ in message_ids)
    with transaction(connection):
        connection.execute(
            "UPDATE messages SET active = 0, compacted = 1"
            f" WHERE session_id = ? AND active = 1 AND id IN ({marks})",
            (session_id, *message_ids),
        )
        summary_id = add_message(connection, session_id, replace(summary, summary=True), now=now)
        connection.executemany(
            "INSERT OR IGNORE INTO compaction_coverage (summary_id,message_id) VALUES (?,?)",
            [(summary_id, message_id) for message_id in message_ids],
        )
        connection.execute(
            "INSERT OR IGNORE INTO compaction_coverage (summary_id,message_id) "
            "SELECT ?,message_id FROM compaction_coverage WHERE summary_id IN (" + marks + ")",
            (summary_id, *message_ids),
        )
        return summary_id


def set_title(
    connection: sqlite3.Connection, session_id: str, title: str, *, source: TitleSource
) -> bool:
    """Name the session, unless its title outranks this one (derived < llm < rep).

    A `rep` title always lands; a `derived` or `llm` one only over no title or a lower kind, so
    no automatic title ever replaces a name the rep chose. The check and the write are one
    statement, so a rename racing an automatic title is never lost. Returns whether it landed;
    False too when the session isn't stored.
    """
    rank = " ".join(f"WHEN '{kind}' THEN {n}" for kind, n in _TITLE_RANK.items())
    with transaction(connection):
        cursor = connection.execute(
            "UPDATE sessions SET title = ?, title_source = ? WHERE id = ?"
            f" AND (? = 'rep' OR (CASE title_source {rank} ELSE 0 END) < ?)",
            (title, source, session_id, source, _TITLE_RANK[source]),
        )
    return cursor.rowcount > 0


def rate_reply(
    connection: sqlite3.Connection, session_id: str, message_id: int, rating: Rating | None
) -> bool:
    """Give the reply to the rep's message `message_id` the rep's rating, or take it off (None).

    The rating is kept with the reply's first assistant message: the first one shown after the
    rep's message, past any correction the rep sent while the run worked. Returns False, changing
    nothing, when `message_id` isn't a rep message the session shows or no reply follows it yet.
    """
    with transaction(connection):
        rows = connection.execute(
            "SELECT id, role, display_metadata FROM messages"
            f" WHERE session_id = ? AND id >= ? AND {SHOWN} ORDER BY id",
            (session_id, message_id),
        ).fetchall()
        if not rows or rows[0][0] != message_id or rows[0][1] != "user":
            return False
        if display_of(rows[0][2]).out_of_band:
            return False
        for row_id, role, display in rows[1:]:
            shown = display_of(display)
            if role == "user" and not shown.out_of_band:
                return False
            if role == "assistant":
                connection.execute(
                    "UPDATE messages SET display_metadata = ? WHERE id = ?",
                    (display_json(replace(shown, rating=rating)), row_id),
                )
                return True
    return False


def count_rep_messages(connection: sqlite3.Connection, session_id: str) -> int:
    """How many messages the rep has sent in the session, replaced ones included."""
    (count,) = connection.execute(
        "SELECT COUNT(*) FROM messages WHERE session_id = ? AND role = 'user' AND summary = 0",
        (session_id,),
    ).fetchone()
    return count


def user_message(
    connection: sqlite3.Connection, session_id: str, message_id: int
) -> Message | None:
    """The original press, even after compression, within its own session."""
    row = connection.execute(
        "SELECT content,api_content FROM messages WHERE id=? AND session_id=? AND role='user'",
        (message_id, session_id),
    ).fetchone()
    return Message("user", row[0], api_content=row[1]) if row else None


def active_messages(connection: sqlite3.Connection, session_id: str) -> list[Message]:
    """The current task's applicable summary, then visible originals not covered by it.

    Originals may already be archived by another task's compression.
    """
    return [stored.message for stored in active_history(connection, session_id)]


def active_history(connection: sqlite3.Connection, session_id: str) -> list[StoredMessage]:
    """`active_messages` with the id each is stored under."""
    task_id = model_task_context.get()
    filter_task = ""
    args: tuple[object, ...] = (session_id,)
    if task_id:
        filter_task = (
            " AND (task_id IS NULL OR task_id=? OR task_id IN (SELECT id FROM tasks "
            "WHERE message_id<(SELECT message_id FROM tasks WHERE id=?) "
            f"AND status IN {TASKS.sql('finished')}))"
        )
        args = (session_id, task_id, task_id)
    visible_summary = connection.execute(
        "SELECT id FROM messages WHERE session_id=? AND summary=1 "
        "AND (active=1 OR compacted=1)" + filter_task + " ORDER BY id DESC LIMIT 1",
        args,
    ).fetchone()
    summary_id = visible_summary[0] if visible_summary else -1
    rows = connection.execute(
        "SELECT id, role, content, api_content, reasoning_items, tool_calls, tool_call_id,"
        " tool_name, display_metadata, summary, reasoning_model, source_refs,"
        " chat_display_metadata FROM messages"
        " WHERE session_id=? AND (id=? OR (summary=0 AND (active=1 OR compacted=1) "
        "AND id NOT IN (SELECT message_id FROM compaction_coverage WHERE summary_id=?)))"
        + filter_task
        + " ORDER BY summary DESC, id",
        (session_id, summary_id, summary_id, *args[1:]),
    ).fetchall()
    notes = _notes(connection, [row[0] for row in rows])
    return [
        StoredMessage(row[0], replace(_message(*row[1:]), notes=notes.get(row[0], ())))
        for row in rows
    ]


def add_note(
    connection: sqlite3.Connection, message_id: int, note: StoredNote, *, now: float
) -> None:
    """Write `note` after the stored message `message_id`: from the next call on it is sent with
    that message, as written here, and goes with it (compacted, edited away)."""
    connection.execute(
        "INSERT INTO message_notes (message_id,note,created_at) VALUES (?,?,?)",
        (message_id, note.text(), now),
    )


def _notes(
    connection: sqlite3.Connection, message_ids: Sequence[int]
) -> dict[int, list[StoredNote]]:
    notes: dict[int, list[StoredNote]] = {}
    for start in range(0, len(message_ids), 500):
        chunk = message_ids[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for message_id, note in connection.execute(
            f"SELECT message_id,note FROM message_notes WHERE message_id IN ({marks}) ORDER BY id",
            chunk,
        ):
            notes.setdefault(message_id, []).append(StoredNote.read(note))
    return notes


def _message(
    role: Role,
    content: str,
    api_content: str | None,
    reasoning: str | None,
    calls: str | None,
    tool_call_id: str | None,
    tool_name: str | None,
    display: str | None,
    summary: int,
    reasoning_model: str | None,
    source_refs: str | None,
    chat_display: str | None,
) -> Message:
    return Message(
        role,
        content,
        api_content,
        json.loads(reasoning) if reasoning else (),
        _tool_calls(calls),
        tool_call_id,
        tool_name,
        display_of(display, chat_display),
        summary=bool(summary),
        reasoning_model=reasoning_model,
        source_refs=read_sources(source_refs) if role == "tool" or source_refs else (),
    )


def is_page_session(connection: sqlite3.Connection, session_id: str) -> bool:
    """A session belonging to a page's ask box, omitted from ordinary chat."""
    return (
        connection.execute(
            f"SELECT 1 FROM sessions WHERE id=? AND NOT ({_NOT_A_PAGE_ASK})", (session_id,)
        ).fetchone()
        is not None
    )


def drop_notes_holding(connection: sqlite3.Connection, words: str) -> None:
    """Delete every message note whose text holds `words`, in any session."""
    rewrite_notes_holding(connection, words, lambda _note: None)


def rewrite_notes_holding(
    connection: sqlite3.Connection, words: str, rewrite: Callable[[StoredNote], StoredNote | None]
) -> None:
    """Every message note whose text holds `words`, in any session, as `rewrite` gives it:
    deleted when it gives None, left alone when it gives the note back."""
    with transaction(connection):
        held = connection.execute(
            "SELECT id, note FROM message_notes WHERE instr(note, ?) > 0", (words,)
        ).fetchall()
        for note_id, text in held:
            note = StoredNote.read(text)
            rewritten = rewrite(note)
            if rewritten is None:
                connection.execute("DELETE FROM message_notes WHERE id = ?", (note_id,))
            elif rewritten != note:
                connection.execute(
                    "UPDATE message_notes SET note = ? WHERE id = ?", (rewritten.text(), note_id)
                )


def tool_result(connection: sqlite3.Connection, session_id: str, call_id: str) -> str | None:
    """What the session's active call `call_id` returned, as stored; None before it has."""
    row = connection.execute(
        "SELECT content FROM messages WHERE session_id=? AND role='tool' AND tool_call_id=?"
        " AND active=1 ORDER BY id DESC LIMIT 1",
        (session_id, call_id),
    ).fetchone()
    return str(row[0]) if row else None


def first_message(connection: sqlite3.Connection, session_id: str) -> str:
    """The session's first user message as the user sees it; "" before there is one."""
    row = connection.execute(
        f"SELECT content FROM messages WHERE session_id = ? AND role = 'user' AND {SHOWN}"
        f" AND {NOT_HIDDEN} ORDER BY id LIMIT 1",
        (session_id,),
    ).fetchone()
    return str(row[0]) if row else ""


def preview(text: str) -> str:
    """A message as a session's preview: on one line, cut at PREVIEW_CHARS."""
    line = " ".join(text.split())
    return line if len(line) <= PREVIEW_CHARS else line[:PREVIEW_CHARS].rstrip() + "…"


def display_history(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    from_id: int | None = None,
    before: int | None = None,
) -> list[DisplayMessage]:
    """The session's conversation as the rep sees it, in order: compacted messages included,
    messages an edit or regenerate deactivated and compression's summaries left out. Only the
    messages from `from_id` on and before `before`, when given."""
    rows = connection.execute(
        "SELECT id, role, content, created_at, tool_calls, tool_call_id, display_metadata,"
        f" compacted, chat_display_metadata FROM messages WHERE session_id = ? AND {SHOWN}"
        " AND id >= ? AND id < ? ORDER BY id",
        (session_id, from_id or 0, before if before is not None else _NO_END),
    ).fetchall()
    return [
        DisplayMessage(
            message_id,
            role,
            content,
            created_at,
            _tool_calls(calls),
            tool_call_id,
            display_of(display, chat_display),
            compacted=bool(compacted),
        )
        for (
            message_id,
            role,
            content,
            created_at,
            calls,
            tool_call_id,
            display,
            compacted,
            chat_display,
        ) in rows
    ]


# Past any message id: a page that runs to the newest message.
_NO_END = 2**63 - 1

# A turn starts at the user's message (a hidden wake's included), never at a correction shown
# inside a reply: where a page of the history starts and ends.
_TURN_START = (
    f"session_id = ? AND {SHOWN} AND role = 'user'"
    " AND coalesce(json_extract(display_metadata, '$.out_of_band'), 0) = 0"
)


def display_turn(
    connection: sqlite3.Connection, session_id: str, start: int
) -> list[DisplayMessage]:
    """The turn that starts at message `start` as a page of one turn holds it (`display_history`
    up to the next turn's start, `page_start`'s), so it groups into replies as the history does."""
    row = connection.execute(
        f"SELECT id FROM messages WHERE {_TURN_START} AND id > ? ORDER BY id LIMIT 1",
        (session_id, start),
    ).fetchone()
    return display_history(
        connection, session_id, from_id=start, before=row[0] if row is not None else None
    )


def page_start(
    connection: sqlite3.Connection, session_id: str, *, turns: int, before: int | None
) -> tuple[int, int | None]:
    """Where a page of the session's newest `turns` rep messages before `before` starts (a
    message id), and the `before` of the page ahead of it (None when it starts the session)."""
    end = before if before is not None else _NO_END
    row = connection.execute(
        f"SELECT id FROM messages WHERE {_TURN_START} AND id < ? ORDER BY id DESC LIMIT 1 OFFSET ?",
        (session_id, end, turns - 1),
    ).fetchone()
    if row is None:
        return 0, None
    earlier = connection.execute(
        f"SELECT 1 FROM messages WHERE session_id = ? AND {SHOWN} AND id < ? LIMIT 1",
        (session_id, row[0]),
    ).fetchone()
    return row[0], row[0] if earlier else None


def _tool_calls(stored: str | None) -> list[ToolCall]:
    return [ToolCall(**call) for call in json.loads(stored)] if stored else []


def delete_session(connection: sqlite3.Connection, session_id: str) -> bool:
    """Delete a stored session with all its messages and saved results, its runs' Traces (their
    copies in Langfuse queued for deletion), and its frozen prompt unless another session shares
    it (a Trace's text too). Its recorded usage stays: spend stays on the books. False when it
    isn't stored."""
    with transaction(connection):
        frozen = connection.execute(
            "SELECT system_prompt_hash, tools_hash, tool_catalog_hash FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if frozen is None:
            return False
        ran = [
            run_id
            for (run_id,) in connection.execute(
                "SELECT id FROM runs WHERE session_id = ?", (session_id,)
            )
        ]
        now = time.time()  # noqa: TID251 - written before the clock rule
        trace_outbox.queue_deletion(connection, ran, now=now)
        traces.forget_coding_jobs_of(connection, session_id, profile=config.profile_name(), now=now)
        named = traces.texts_of_runs(connection, ran)
        connection.execute("DELETE FROM desktop_beats WHERE session_id = ?", (session_id,))
        connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        frozen_prompts.drop_unused(connection, *frozen)
        traces.drop_unused_texts(connection, named)
    saved_results.forget(session_id)
    return True


FORGETTING = (
    Sessions(
        "the user's chats and Compose",
        lambda database: [session.id for session in the_reps_sessions(database)],
        the_users=True,
    ),
)
