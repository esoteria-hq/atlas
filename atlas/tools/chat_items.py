"""Which of the user's chats opened an Open item, as a chat's turn reads it, and the refusal of a
write that would make another chat's item its own: that item's check comes back to the chat that
opened it (`comebacks.opened_in`,
docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import sqlite3

from atlas.store import comebacks, sessions
from atlas.store import open_items as document
from atlas.tools.registry import ToolContext


def opened(database: sqlite3.Connection, item_id: str, session: str) -> str:
    """Which of the user's chats opened the item, as a turn of the chat `session` reads it:
    "opened in this chat", or "opened in another chat (“<its title>”)"; "" when `session` is no
    chat of theirs, or no chat of theirs opened the item. Its check comes back to that chat."""
    if not comebacks.a_users_chat(database, session):
        return ""
    chat = comebacks.opened_in(database, item_id)
    if chat is None:
        return ""
    if chat == session:
        return "opened in this chat"
    found = sessions.find_session(database, chat)
    title = (found.title if found else None) or sessions.preview(
        sessions.first_message(database, chat)
    )
    return f"opened in another chat (“{title}”)"


def anothers(context: ToolContext, item: document.Item, values: dict[str, object]) -> str:
    """The refusal of a chat's write that would make another chat's item about something else:
    its heading changes. That item's check comes back to the chat that opened it, so this chat's
    own decision needs an item of its own (live run 2026-11-17-00-03-14-6030: Odense rewrote
    Aarhus's item as its own). Closing it, or a write that keeps what it is about, goes through.
    "" for any other write."""
    if str(values.get("text", "")).strip() == item.text.strip():
        return ""
    where = opened(context.database, item.id, context.session_id)
    if not where.startswith("opened in another chat"):
        return ""
    return (
        f"Nothing was written: item {item.id} was {where}, and this write changes what it is "
        "about. Open a new item for this chat's own decision: write its block with no id. Leave "
        "that item as it is; close it only when the user asks."
    )
