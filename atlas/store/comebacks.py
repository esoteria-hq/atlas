"""Where an Open item's due Next check goes
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md): back to the user's
chat that opened the item, as a turn of Atlas's own there (a Comeback), once that chat is quiet;
held while the chat's turn isn't finished; else, for Atlas's own item or one whose chat is gone,
a Wake-up as before. Whose item it is was settled by the first work to write it
(`next_check_authority`). Also what a Comeback is told as it starts (when the user last wrote, the
chat's Comebacks since and what they said, its other open items), whose turn is one
(`item_of`), and what each came back for, as the chat's history shows it (`in_chat`)."""

import json
import sqlite3
from dataclasses import dataclass
from typing import cast

from atlas.store import next_check_authority, next_checks, open_items, tasks
from atlas.store.approvals import proposed_by
from atlas.store.lifecycles import OPEN_ITEM_MONITORING, OPEN_ITEMS, TASKS
from atlas.store.question_steps import SEND_TO_USER
from atlas.store.sessions import REPS_CHAT, SHOWN


@dataclass(frozen=True)
class WakeUp:
    """Atlas's own item, or one whose chat is gone: the check starts its Wake-up."""


@dataclass(frozen=True)
class Comeback:
    """The chat that opened the item, quiet now: the check comes back there."""

    session_id: str


@dataclass(frozen=True)
class Hold:
    """That chat's turn isn't finished: the check stays due and the next pass looks again."""

    why: str


type Destination = WakeUp | Comeback | Hold


def destination(database: sqlite3.Connection, item: open_items.Item) -> Destination:
    """Where the item's due Next check goes: a Comeback when a task the user asked for in one of
    their chats (as their chat list shows it) wrote the item first and that chat's newest turn has
    finished, or it has none; a Hold while that turn is ready, running or waiting; a Wake-up for
    any other item."""
    chat = opened_in(database, item.id)
    if chat is None:
        return WakeUp()
    newest = tasks.latest_top_level(database, chat)
    if newest is not None and not tasks.terminal(newest):
        return Hold(f"its chat's turn {newest.id} is {newest.status}")
    return Comeback(chat)


def opened_in(database: sqlite3.Connection, item_id: str) -> str | None:
    """The user's chat that opened the item, by session id: the chat of the task the user asked
    for that wrote it first, when it is one of their chats as the chat list shows them; None for
    any other item."""
    kept = next_check_authority.of(database, item_id)
    if kept is None or kept.origin != "task_continuation" or not kept.continues_task_id:
        return None
    continued = tasks.find(database, kept.continues_task_id)
    if continued is None or not a_users_chat(database, continued.session_id):
        return None
    return continued.session_id


def item_of(database: sqlite3.Connection, task_id: str) -> str | None:
    """The Open item whose due Next check the task is the Comeback of, by id: the item of the
    `atlas.check` row admitted to that chat turn; None for any other task."""
    row = database.execute(
        "SELECT json_extract(o.context_json,'$.item') FROM proactive_observations o "
        "JOIN tasks t ON t.id=o.task_id WHERE o.task_id=? AND o.source=? AND t.trigger='chat'",
        (task_id, next_checks.SOURCE),
    ).fetchone()
    return str(row[0]) if row and row[0] else None


def behind_the_user(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """Whether the ready Comeback `task` waits for the user's turn: they wrote in its chat after it
    was admitted and that turn hasn't finished, so theirs goes first and the Comeback after it
    (let go then if their turn moved or ended the check)."""
    if task.status != "ready" or item_of(database, task.id) is None:
        return False
    newest = tasks.latest_top_level(database, task.session_id)
    return newest is not None and newest.id != task.id and not tasks.terminal(newest)


def passed_over(task: str) -> str:
    """SQL true while the task whose id is the SQL expression `task` is a Comeback that ended
    (silent, spoke, failed or let go) leaving nothing of its own waiting on the user: no card of
    its in play. Readers of a chat's newest turn read past it, so a card an earlier turn left
    waiting still marks the chat, and a turn nobody asked for shows no "Didn't finish"; its retry
    or its item's stuck card carries a failure."""
    return (
        f"(EXISTS (SELECT 1 FROM tasks c JOIN proactive_observations o ON o.task_id=c.id "
        f"WHERE c.id={task} AND c.trigger='chat' AND o.source='{next_checks.SOURCE}' "
        f"AND c.status IN {TASKS.sql('finished')}) AND NOT {proposed_by(task)})"
    )


def latest_shown(database: sqlite3.Connection, session_id: str) -> tasks.Task | None:
    """The chat's newest top-level task as the user follows it: past each Comeback
    `passed_over` names."""
    row = database.execute(
        "SELECT id FROM tasks t WHERE session_id=? AND parent_id IS NULL "
        f"AND NOT {passed_over('t.id')} ORDER BY rowid DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    return tasks.find(database, row[0]) if row else None


@dataclass(frozen=True)
class ComebackFor:
    """What one of a chat's Comebacks came back for: its Open item, by id and in its words, when
    it came (its hidden wake's time, Unix seconds), and when Atlas looks at that item next, or
    None (`in_chat`)."""

    item_id: str
    item: str
    at: float
    next_check_at: float | None


def in_chat(database: sqlite3.Connection, session_id: str, *, now: float) -> dict[int, ComebackFor]:
    """Each of the chat's Comebacks by the id of the hidden wake that started it, with its Open
    item. The item's next check is on its newest Comeback in the chat alone, while the item is
    open and followed and the check is after `now`; an earlier one's next look has come. That
    newest one may show nothing (silent, or still at work): the history then says the check under
    the newest one the user saw, on whatever page holds it (`api.history.history_comebacks`)."""
    rows = database.execute(
        "SELECT t.message_id,i.id,i.text,m.created_at,CASE WHEN i.status NOT IN "
        f"{OPEN_ITEMS.sql('closed')} AND i.monitoring NOT IN "
        f"{OPEN_ITEM_MONITORING.sql('inactive')} AND i.check_at>? THEN i.check_at END "
        "FROM tasks t JOIN proactive_observations o ON o.task_id=t.id "
        "JOIN open_items i ON i.id=json_extract(o.context_json,'$.item') "
        "JOIN messages m ON m.id=t.message_id "
        "WHERE t.session_id=? AND t.trigger='chat' AND o.source=? ORDER BY t.message_id",
        (now, session_id, next_checks.SOURCE),
    ).fetchall()
    newest = {str(item_id): int(message_id) for message_id, item_id, *_ in rows}
    return {
        int(message_id): ComebackFor(
            str(item_id),
            str(text),
            float(at),
            float(check_at) if check_at is not None and newest[item_id] == message_id else None,
        )
        for message_id, item_id, text, at, check_at in rows
    }


def cut_away(database: sqlite3.Connection, session_id: str, message_id: int, *, now: float) -> None:
    """The user's cut from their message `message_id` (Ask it again, an edit) takes away the hidden
    wake of each of the chat's Comebacks still waiting for a place after it: each is let go
    rather than run without its wake, and its item's check comes back (`hand_back`), so the next
    pass comes back once the user's turn has ended. One running holds the chat: no cut is taken
    then."""
    waiting = [
        (str(task_id), held)
        for (task_id,) in database.execute(
            "SELECT t.id FROM tasks t JOIN proactive_observations o ON o.task_id=t.id "
            "WHERE t.session_id=? AND t.trigger='chat' AND t.status='ready' AND t.message_id>=? "
            "AND o.source=?",
            (session_id, message_id, next_checks.SOURCE),
        )
        for held in _held_by(database, str(task_id))
    ]
    for task_id, _ in waiting:
        tasks.stop(database, task_id, now=now, cancel_routines=False)
    hand_back(database, [held for _, held in waiting], now=now)


def _held_by(database: sqlite3.Connection, task_id: str) -> list[tuple[str, float]]:
    return [
        (str(item_id), float(check_at))
        for item_id, check_at in database.execute(
            "SELECT json_extract(context_json,'$.item'),json_extract(context_json,'$.check_at') "
            "FROM proactive_observations WHERE task_id=? AND source=?",
            (task_id, next_checks.SOURCE),
        )
        if item_id and check_at is not None
    ]


# Why a Comeback's inbox row has no work once its chat is deleted, as its end says it.
CHAT_DELETED = "its chat was deleted"


def leaving(database: sqlite3.Connection, session_id: str) -> list[tuple[str, float]]:
    """Each Open item whose due check a Comeback in the chat took, by id, with the check time
    it fired for: the checks the chat's deletion would leave due with no work of their own. The
    row of each Comeback not finished yet, running or waiting, is marked as going with the chat,
    so once its work is gone the row ends dropped saying so (`wake_up_ends`)."""
    database.execute(
        "UPDATE proactive_observations SET closed_reason=? WHERE source=? AND task_id IN "
        "(SELECT id FROM tasks WHERE session_id=? AND trigger='chat' "
        f"AND status IN {TASKS.sql('unfinished')})",
        (CHAT_DELETED, next_checks.SOURCE, session_id),
    )
    return [
        (str(item_id), float(check_at))
        for item_id, check_at in database.execute(
            "SELECT json_extract(o.context_json,'$.item'),"
            "json_extract(o.context_json,'$.check_at') FROM proactive_observations o "
            "JOIN tasks t ON t.id=o.task_id "
            "WHERE t.session_id=? AND t.trigger='chat' AND o.source=?",
            (session_id, next_checks.SOURCE),
        )
        if item_id and check_at is not None
    ]


def hand_back(database: sqlite3.Connection, held: list[tuple[str, float]], *, now: float) -> None:
    """Once the chat that held them is deleted, check each item `leaving` named again now, when
    its check still stands as it fired (open, followed and not moved): the firing's row went with
    the chat's work, so the next pass starts a Wake-up for it with nowhere to come back to. Not a
    failure, so it counts toward no stuck card."""
    for item_id, check_at in held:
        item = open_items.get(database, item_id)
        if item is None or item.status != "open" or item.monitoring != "active":
            continue
        if item.check_at != check_at:
            continue
        open_items.change(
            database,
            item.id,
            item.revision,
            {
                # A firing is one per check time: at the very time it fired, the next pass
                # would find that firing used and start nothing.
                "check_at": max(now, check_at + 1),
                "check_reason": "its chat was deleted while Atlas came back there",
            },
            evidence="The chat this check came back to was deleted before the check ended.",
            task_id="",
            now=now,
        )


def hand_back_left(database: sqlite3.Connection, *, now: float) -> None:
    """As the engine starts, hand back each check a deleted chat's Comeback took whose hand-back
    the last engine never reached: `forget_session` stops the Comeback and marks its row going
    with the chat (`leaving`) before it awaits, and hands the check back only after, so an engine
    stopped in between left the check due with its row taken by a turn that will never run.
    A check handed back already, or moved since, is left as it is (`hand_back`)."""
    hand_back(
        database,
        [
            (str(item_id), float(check_at))
            for item_id, check_at in database.execute(
                "SELECT json_extract(o.context_json,'$.item'),"
                "json_extract(o.context_json,'$.check_at') FROM proactive_observations o "
                "LEFT JOIN tasks t ON t.id=o.task_id WHERE o.source=? AND o.closed_reason=? "
                f"AND (t.id IS NULL OR t.status NOT IN {TASKS.sql('unfinished')})",
                (next_checks.SOURCE, CHAT_DELETED),
            )
            if item_id and check_at is not None
        ],
        now=now,
    )


def untold(database: sqlite3.Connection, task_id: str) -> str | None:
    """The Open item of the Comeback `task_id`, by id, while its run hasn't been told of it yet:
    nothing is written after its hidden wake. None once it has been, and for any other task."""
    item = item_of(database, task_id)
    if item is None:
        return None
    noted = database.execute(
        "SELECT 1 FROM message_notes n JOIN tasks t ON t.message_id=n.message_id WHERE t.id=?",
        (task_id,),
    ).fetchone()
    return None if noted else item


def last_wrote(database: sqlite3.Connection, session_id: str) -> float | None:
    """When the user last wrote in the chat (never Atlas's own words, a hidden wake among them);
    None when they never did."""
    row = database.execute(
        f"SELECT max(created_at) FROM messages WHERE session_id=? AND role='user' AND {SHOWN} "
        "AND coalesce(json_extract(display_metadata,'$.from_atlas'),0)=0 "
        "AND coalesce(json_extract(display_metadata,'$.hidden'),0)=0",
        (session_id,),
    ).fetchone()
    return row[0] if row else None


def earlier(
    database: sqlite3.Connection, session_id: str, *, since: float, besides: str
) -> list[str]:
    """The chat's Comebacks other than `besides` that began after `since`, by task id, oldest
    first."""
    return [
        str(task_id)
        for (task_id,) in database.execute(
            "SELECT t.id FROM tasks t WHERE t.session_id=? AND t.trigger='chat' "
            "AND t.created_at>? AND t.id<>? AND EXISTS(SELECT 1 FROM proactive_observations o "
            "WHERE o.task_id=t.id AND o.source=?) ORDER BY t.created_at,t.rowid",
            (session_id, since, besides, next_checks.SOURCE),
        )
    ]


def said(database: sqlite3.Connection, task_id: str) -> str | None:
    """The words the chat turn `task_id` last showed the user as a message: a SendToUser text it
    sent, or words it ended on that were sent for it; None when it showed none."""
    calls: dict[str, str] = {}
    last: str | None = None
    for role, content, tool_calls, call_id, tool_name, shown in database.execute(
        "SELECT role,content,tool_calls,tool_call_id,tool_name,chat_display_metadata "
        "FROM messages WHERE task_id=? ORDER BY id",
        (task_id,),
    ):
        if role == "assistant":
            for call in json.loads(tool_calls or "[]"):
                if call.get("name") == SEND_TO_USER:
                    calls[str(call.get("call_id"))] = str(call.get("arguments") or "")
            if json.loads(shown or "{}").get("sent") and content.strip():
                last = content.strip()
        elif role == "tool" and tool_name == SEND_TO_USER and was_sent(content):
            words = text_sent(calls.get(str(call_id), ""))
            last = words or last
    return last


def others(database: sqlite3.Connection, session_id: str, *, besides: str) -> list[open_items.Item]:
    """The chat's other open items: those a turn of it wrote first, oldest first."""
    return [
        item
        for (identifier,) in database.execute(
            "SELECT i.id FROM open_items i JOIN tasks t ON t.id=i.check_continues_task_id "
            "WHERE i.status='open' AND i.check_origin='task_continuation' AND t.session_id=? "
            "AND i.id<>? ORDER BY i.created_at,i.id",
            (session_id, besides),
        )
        if (item := open_items.get(database, identifier)) is not None
    ]


def was_sent(result: str) -> bool:
    """Whether a SendToUser result says its message reached the user."""
    try:
        parsed: object = json.loads(result or "{}")
    except ValueError:
        return False
    return isinstance(parsed, dict) and cast(dict[str, object], parsed).get("sent") is True


def text_sent(arguments: str) -> str:
    """The text a SendToUser call's arguments send; empty for a card or a file."""
    try:
        parsed: object = json.loads(arguments or "{}")
    except ValueError:
        return ""
    if not isinstance(parsed, dict):
        return ""
    sent = cast(dict[str, object], parsed)
    return str(sent.get("content") or "").strip() if sent.get("type", "text") == "text" else ""


def a_users_chat(database: sqlite3.Connection, session_id: str) -> bool:
    """Whether the session is one of the user's chats, as the chat list shows them."""
    return (
        database.execute(
            f"SELECT 1 FROM sessions WHERE id=? AND {REPS_CHAT}", (session_id,)
        ).fetchone()
        is not None
    )
