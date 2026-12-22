"""Sessions and messages: their history, tool calls and results included, read back for the model
and for the user; compression's rewrite of the history."""

import json
import sqlite3
from collections.abc import Callable, Sequence
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal

from atlas import config
from atlas.credential_values import redact_json, redact_values
from atlas.model_settings import Effort
from atlas.pictures import Picture
from atlas.source_refs import SourceRef, read_sources, sources_json
from atlas.store import frozen_prompts, saved_results, session_cache, trace_outbox, traces
from atlas.store.chat_options import UNSET as UNSET
from atlas.store.chat_options import ChatMode as ChatMode
from atlas.store.chat_options import ChatOptions as ChatOptions
from atlas.store.chat_options import option_columns
from atlas.store.chat_options import set_model_override as set_model_override
from atlas.store.db import change_stamp, transaction
from atlas.store.display_metadata import DisplayMetadata as DisplayMetadata
from atlas.store.display_metadata import Rating as Rating
from atlas.store.display_metadata import chat_display_json, display_json, display_of
from atlas.store.forgetting import Sessions
from atlas.store.lifecycles import TASKS

type Source = Literal["chat", "compose", "job", "event", "round"]
type Role = Literal["user", "assistant", "tool"]
type TitleSource = Literal["derived", "llm", "rep"]
type JsonObject = dict[str, Any]

PREVIEW_CHARS = 60
SNIPPET_TOKENS = 12


def shown(alias: str = "") -> str:
    """The SQL test for a message the user sees in the chat, on `messages` or its `alias`."""
    on = f"{alias}." if alias else ""
    return f"(({on}active = 1 OR {on}compacted = 1) AND {on}summary = 0)"


SHOWN = shown()
NOT_HIDDEN = "coalesce(json_extract(display_metadata, '$.hidden'), 0) = 0"
_NOT_A_PAGE_ASK = (
    "NOT EXISTS (SELECT 1 FROM meetings WHERE chat_session_id=sessions.id)"
    " AND NOT EXISTS (SELECT 1 FROM page_asks WHERE session_id=sessions.id)"
)
_NOT_A_BRIEF = (
    "NOT EXISTS (SELECT 1 FROM briefs JOIN tasks ON tasks.id = briefs.task_id"
    " WHERE tasks.session_id = sessions.id)"
)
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
    title: str | None = None
    title_source: TitleSource | None = None
    instructions: str | None = None
    prompt_version: str | None = None
    surface: str | None = None
    chat_options: ChatOptions = ChatOptions()

    @property
    def chat_mode(self) -> ChatMode:
        return self.chat_options.chat_mode

    @property
    def model_override(self) -> str | None:
        return self.chat_options.model_override

    @property
    def effort_override(self) -> Effort | None:
        return self.chat_options.effort_override


@dataclass(frozen=True)
class ToolCall:
    """A function call the model made: `arguments` is the JSON text it sent, kept verbatim."""

    call_id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class StoredNote:
    """What Atlas wrote into the conversation after a message, sent as written on every later call
    (docs/adr/2026-10-22-the-conversation-is-written-once.md)."""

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
    """One message in a session's history, in the one format the harness stores and sends."""

    role: Role
    content: str
    api_content: str | None = None
    # Assistant: reasoning items (encrypted, or Kimi's and DeepSeek's as text), resent verbatim.
    reasoning_items: Sequence[JsonObject] = ()
    tool_calls: Sequence[ToolCall] = ()
    tool_call_id: str | None = None
    tool_name: str | None = None
    display_metadata: DisplayMetadata = DisplayMetadata()
    # Compression's summary of the messages before it: a `user` message sent ahead of every other
    # active one, never shown to the user.
    summary: bool = False
    # Assistant: the model that wrote `reasoning_items`, the only one they are sent back to.
    reasoning_model: str | None = None
    pictures: Sequence[Picture] = ()
    source_refs: tuple[SourceRef, ...] = ()
    notes: Sequence[StoredNote] = ()
    handoff_json: str | None = None


@dataclass(frozen=True)
class StoredMessage:
    id: int
    message: Message


@dataclass(frozen=True)
class DisplayMessage:
    """A stored message as the user sees it: what they wrote, never the copy sent to the model."""

    id: int
    role: Role
    content: str
    created_at: float
    tool_calls: Sequence[ToolCall] = ()
    tool_call_id: str | None = None
    display_metadata: DisplayMetadata = DisplayMetadata()
    compacted: bool = False
    handoff_json: str | None = None


def _session_from_row(row: tuple[Any, ...]) -> Session:
    return Session(*row[:11], chat_options=ChatOptions(row[11], row[12], row[13]))


def find_session(connection: sqlite3.Connection, session_id: str) -> Session | None:
    """The stored session, or None when no message has been sent to it yet."""
    row = connection.execute(
        "SELECT id, source, model, started_at, last_activity_at, message_count, title,"
        " title_source, instructions, prompt_version, surface,"
        " COALESCE(chat_mode, 'teammate'), model_override, effort_override"
        " FROM sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    return _session_from_row(row) if row else None


LISTED_SOURCES = frozenset({"chat", "compose"})


def the_reps_sessions(connection: sqlite3.Connection) -> list[Session]:
    """Every session the user had with Atlas, most recently active first: their chats and Compose,
    never Atlas's own work."""
    rows = connection.execute(
        "SELECT id, source, model, started_at, last_activity_at, message_count, title,"
        " title_source, instructions, prompt_version, surface,"
        " COALESCE(chat_mode, 'teammate'), model_override, effort_override FROM sessions"
        " WHERE source IN ('chat', 'compose')"
        f" AND {_NOT_A_PAGE_ASK} AND {_NOT_A_BRIEF}"
        " ORDER BY last_activity_at DESC, rowid DESC"
    ).fetchall()
    return [_session_from_row(row) for row in rows]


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
    chat_options: ChatOptions | None = None,
) -> None:
    with transaction(connection):
        connection.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at, instructions,"
            " chat_mode, model_override, effort_override) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, source, model, now, now, instructions, *option_columns(chat_options)),
        )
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
    params = (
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
        message.handoff_json,
    )
    with transaction(connection):
        cursor = connection.execute(
            "INSERT INTO messages (session_id, role, content, api_content, reasoning_items,"
            " reasoning_model, tool_calls, tool_call_id, tool_name, display_metadata, summary,"
            " created_at, task_id, source_refs, chat_display_metadata, handoff_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            params,
        )
        connection.execute(
            "UPDATE sessions SET message_count = message_count + 1,"
            " tool_call_count = tool_call_count + ?, last_activity_at = ? WHERE id = ?",
            (len(message.tool_calls), now, session_id),
        )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


class NotARepMessage(LookupError): ...


class CompactedMessage(NotARepMessage): ...


def check_editable_message(
    connection: sqlite3.Connection, session_id: str, message_id: int
) -> None:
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
    """Take one of the user's messages, and every message after it by id, out of the
    conversation; they stay stored, and compression's summary stays. Raises `NotARepMessage`,
    changing nothing, when `message_id` isn't an active user message of this session;
    `CompactedMessage` when compression summarized it."""
    with transaction(connection):
        check_editable_message(connection, session_id, message_id)
        connection.execute(
            "UPDATE messages SET active = 0"
            " WHERE session_id = ? AND id >= ? AND active = 1 AND summary = 0",
            (session_id, message_id),
        )


def _model_text(content: str, api_content: str | None) -> str | None:
    if api_content is None:
        return None
    text = redact_values(api_content)
    return None if text == content else text


def set_model_text(connection: sqlite3.Connection, message_id: int, text: str) -> None:
    """Set `message_id`'s model text (`api_content`), stored as NULL when it equals `content`."""
    with transaction(connection):
        connection.execute(
            "UPDATE messages SET api_content = NULLIF(?, content) WHERE id = ?", (text, message_id)
        )


def set_model_texts(
    connection: sqlite3.Connection, session_id: str, texts: Sequence[tuple[int, str]]
) -> None:
    """Set `api_content` for each active message named in one transaction."""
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
    compacted (kept, searchable and shown) under a new summary for its task. Returns its id."""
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
    """Name the session unless its title outranks this one, in one statement so a rename racing an
    automatic title is never lost. Ranks: derived < llm < rep (allow-word: rep). Returns whether
    it landed; False when the session isn't stored."""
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
    """Give the reply to the user's message `message_id` their rating, or take it off (None), kept
    on the reply's first assistant message. Returns False, changing nothing, when `message_id`
    isn't a user message the session shows or no reply follows it yet."""
    with transaction(connection):
        rows = connection.execute(
            "SELECT id, role, display_metadata FROM messages"
            f" WHERE session_id = ? AND id >= ? AND {SHOWN} ORDER BY id",
            (session_id, message_id),
        ).fetchall()
        if (
            not rows
            or rows[0][0] != message_id
            or rows[0][1] != "user"
            or display_of(rows[0][2]).out_of_band
        ):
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
    """How many messages the user has sent in the session, replaced ones included."""
    (count,) = connection.execute(
        "SELECT COUNT(*) FROM messages WHERE session_id = ? AND role = 'user' AND summary = 0",
        (session_id,),
    ).fetchone()
    return count


def typed_by_user(connection: sqlite3.Connection, session_id: str) -> list[str]:
    """The user's own words in the chat, oldest first."""
    rows = connection.execute(
        "SELECT content FROM messages WHERE session_id=? AND role='user' AND summary=0 ORDER BY id",
        (session_id,),
    )
    return [str(content) for (content,) in rows]


def user_message(
    connection: sqlite3.Connection, session_id: str, message_id: int
) -> Message | None:
    """The original press, even after compression, within its own session."""
    row = connection.execute(
        "SELECT content,api_content FROM messages WHERE id=? AND session_id=? AND role='user'",
        (message_id, session_id),
    ).fetchone()
    return Message("user", row[0], api_content=row[1]) if row else None


def _task_filter() -> tuple[str, tuple[object, ...]]:
    task_id = model_task_context.get()
    if not task_id:
        return "", ()
    return (
        " AND (task_id IS NULL OR task_id=? OR task_id IN (SELECT id FROM tasks "
        "WHERE message_id<(SELECT message_id FROM tasks WHERE id=?) "
        f"AND status IN {TASKS.sql('finished')}))",
        (task_id, task_id),
    )


def active_messages(connection: sqlite3.Connection, session_id: str) -> list[Message]:
    """The current task's applicable summary, then visible originals not covered by it."""
    return [stored.message for stored in active_history(connection, session_id)]


def active_history(connection: sqlite3.Connection, session_id: str) -> list[StoredMessage]:
    key = (session_id, model_task_context.get())
    stamp = change_stamp(connection)
    cached = session_cache.get(connection, key, stamp)
    if cached is not None:
        return list(cached)
    filter_task, task_args = _task_filter()
    args: tuple[object, ...] = (session_id, *task_args)
    visible_summary = connection.execute(
        "SELECT id FROM messages WHERE session_id=? AND summary=1 "
        "AND (active=1 OR compacted=1)" + filter_task + " ORDER BY id DESC LIMIT 1",
        args,
    ).fetchone()
    summary_id = visible_summary[0] if visible_summary else -1
    rows = connection.execute(
        "SELECT id, role, content, api_content, reasoning_items, tool_calls, tool_call_id,"
        " tool_name, display_metadata, summary, reasoning_model, source_refs,"
        " chat_display_metadata, handoff_json FROM messages"
        " WHERE session_id=? AND (id=? OR (summary=0 AND (active=1 OR compacted=1) "
        "AND NOT (role='assistant' AND handoff_json IS NOT NULL) "
        "AND id NOT IN (SELECT message_id FROM compaction_coverage WHERE summary_id=?)))"
        + filter_task
        + " ORDER BY summary DESC, id",
        (session_id, summary_id, summary_id, *task_args),
    ).fetchall()
    notes = _notes(connection, [row[0] for row in rows])

    def _s(row: tuple[Any, ...]) -> StoredMessage:
        return StoredMessage(row[0], replace(_message(row[1:]), notes=tuple(notes.get(row[0], ()))))

    result = tuple(_s(row) for row in rows)
    session_cache.put(connection, key, stamp, result)
    return list(result)


def active_message_rows(
    connection: sqlite3.Connection, session_id: str, columns: str
) -> list[dict[str, Any]]:
    """The raw column dicts of the session's active visible messages, ordered by id."""
    filter_task, task_args = _task_filter()
    cursor = connection.execute(
        "WITH latest_summary AS ("
        " SELECT id FROM messages WHERE session_id=? AND summary=1"
        " AND (active=1 OR compacted=1)" + filter_task + " ORDER BY id DESC LIMIT 1"
        ")"
        f" SELECT {columns} FROM messages"
        " WHERE session_id=? AND ("
        " id = COALESCE((SELECT id FROM latest_summary), -1)"
        " OR (summary=0 AND (active=1 OR compacted=1)"
        " AND id NOT IN (SELECT message_id FROM compaction_coverage"
        " WHERE summary_id = COALESCE((SELECT id FROM latest_summary), -1)))"
        ")" + filter_task + " ORDER BY id",
        (session_id, *task_args, session_id, *task_args),
    )
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor]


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


def _message(r: tuple[Any, ...]) -> Message:
    return Message(
        r[0],
        r[1],
        r[2],
        json.loads(r[3]) if r[3] else (),
        _tool_calls(r[4]),
        r[5],
        r[6],
        display_of(r[7], r[11]),
        summary=bool(r[8]),
        reasoning_model=r[9],
        source_refs=read_sources(r[10]) if r[0] == "tool" or r[10] else (),
        handoff_json=r[12],
    )


def is_page_session(connection: sqlite3.Connection, session_id: str) -> bool:
    sql = f"SELECT 1 FROM sessions WHERE id=? AND NOT ({_NOT_A_PAGE_ASK})"
    return connection.execute(sql, (session_id,)).fetchone() is not None


def drop_notes_holding(connection: sqlite3.Connection, words: str) -> None:
    """Delete every message note whose text holds `words`, in any session."""
    rewrite_notes_holding(connection, words, lambda _note: None)


def rewrite_notes_holding(
    connection: sqlite3.Connection, words: str, rewrite: Callable[[StoredNote], StoredNote | None]
) -> None:
    """Rewrite or delete every message note whose text holds `words`, in any session."""
    with transaction(connection):
        rows = connection.execute(
            "SELECT id, note FROM message_notes WHERE instr(note, ?) > 0", (words,)
        ).fetchall()
        for note_id, text in rows:
            note = StoredNote.read(text)
            if (rewritten := rewrite(note)) is None:
                connection.execute("DELETE FROM message_notes WHERE id = ?", (note_id,))
            elif rewritten != note:
                connection.execute(
                    "UPDATE message_notes SET note = ? WHERE id = ?", (rewritten.text(), note_id)
                )


def tool_result(connection: sqlite3.Connection, session_id: str, call_id: str) -> str | None:
    """What the session's active call `call_id` returned, as stored; None before it has."""
    row = connection.execute(
        "SELECT content FROM messages WHERE session_id=? AND role='tool'"
        " AND tool_call_id=? AND active=1 ORDER BY id DESC LIMIT 1",
        (session_id, call_id),
    ).fetchone()
    return str(row[0]) if row else None


def first_message(connection: sqlite3.Connection, session_id: str) -> str:
    """The session's first user message as the user sees it; "" before there is one."""
    row = connection.execute(
        f"SELECT content FROM messages WHERE session_id=? AND role='user'"
        f" AND {SHOWN} AND {NOT_HIDDEN} ORDER BY id LIMIT 1",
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
    """The session's conversation as the user sees it, in order: compacted messages included,
    messages an edit or regenerate deactivated and compression's summaries left out. Only the
    messages from `from_id` on and before `before`, when given."""
    rows = connection.execute(
        "SELECT id, role, content, created_at, tool_calls, tool_call_id, display_metadata,"
        " compacted, chat_display_metadata, handoff_json FROM messages"
        f" WHERE session_id = ? AND {SHOWN} AND id >= ? AND id < ? ORDER BY id",
        (session_id, from_id or 0, before if before is not None else _NO_END),
    ).fetchall()
    return [
        DisplayMessage(
            r[0],
            r[1],
            r[2],
            r[3],
            _tool_calls(r[4]),
            r[5],
            display_of(r[6], r[8]),
            compacted=bool(r[7]),
            handoff_json=r[9],
        )
        for r in rows
    ]


_NO_END = 2**63 - 1

_TURN_START = (
    f"session_id = ? AND {SHOWN} AND role = 'user'"
    " AND coalesce(json_extract(display_metadata, '$.out_of_band'), 0) = 0"
)


def display_turn(
    connection: sqlite3.Connection, session_id: str, start: int
) -> list[DisplayMessage]:
    """The turn starting at `start`, up to the next turn's start (`page_start`'s)."""
    row = connection.execute(
        f"SELECT id FROM messages WHERE {_TURN_START} AND id > ? ORDER BY id LIMIT 1",
        (session_id, start),
    ).fetchone()
    return display_history(connection, session_id, from_id=start, before=row[0] if row else None)


def current_reply_id(connection: sqlite3.Connection, session_id: str) -> int | None:
    """The id of the Atlas reply being written in `session_id`, following the same reply boundaries
    as `history_messages`; None when the newest shown turn is a user message with no reply yet."""
    start = connection.execute(
        f"SELECT id FROM messages WHERE {_TURN_START} ORDER BY id DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    rows = connection.execute(
        "SELECT id, role, display_metadata, chat_display_metadata FROM messages"
        f" WHERE session_id = ? AND {SHOWN} AND id >= ? ORDER BY id",
        (session_id, start[0] if start is not None else 0),
    ).fetchall()
    reply_id: int | None = None
    for message_id, role, display, chat_display in rows:
        meta = display_of(display, chat_display)
        if role == "user":
            if meta.hidden or (meta.out_of_band and reply_id is None):
                reply_id = int(message_id)
            elif not meta.out_of_band:
                reply_id = None
        elif role == "assistant" and (meta.posted or reply_id is None):
            reply_id = int(message_id)
    return reply_id


def page_start(
    connection: sqlite3.Connection, session_id: str, *, turns: int, before: int | None
) -> tuple[int, int | None]:
    """Where a page of the session's newest `turns` user messages before `before` starts (a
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


def delete_session(connection: sqlite3.Connection, session_id: str, *, now: float) -> bool:
    """Delete a stored session at `now` with its messages, saved results, runs' Traces (queued for
    deletion in Langfuse) and its frozen prompt unless another session shares it; its recorded
    usage stays. False when it isn't stored."""
    with transaction(connection):
        frozen = connection.execute(
            "SELECT system_prompt_hash, tools_hash, tool_catalog_hash FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if frozen is None:
            return False
        ran = [
            r[0]
            for r in connection.execute("SELECT id FROM runs WHERE session_id = ?", (session_id,))
        ]
        trace_outbox.queue_deletion(connection, ran, now=now)
        traces.forget_coding_jobs_of(connection, session_id, profile=config.profile_name(), now=now)
        named = traces.texts_of_runs(connection, ran)
        connection.execute("DELETE FROM desktop_beats WHERE session_id = ?", (session_id,))
        connection.execute(
            "UPDATE execution_cards SET discussion_session_id = NULL"
            " WHERE discussion_session_id = ?",
            (session_id,),
        )
        connection.execute(
            "DELETE FROM teammates WHERE session_id = ? AND deleted = 1", (session_id,)
        )
        connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        frozen_prompts.drop_unused(connection, *frozen)
        traces.drop_unused_texts(connection, named)
    saved_results.forget(session_id)
    return True


FORGETTING = (
    Sessions(
        "the user's chats and Compose",
        lambda db: [s.id for s in the_reps_sessions(db)],
        the_users=True,
    ),
)
