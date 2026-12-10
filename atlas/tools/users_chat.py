"""Whether a tool call is in the user's own chat, and whether the user is there at all
(docs/specs/2026-10-29-cloud-computer.md).

See docs/adr/2026-10-29-a-run-nobody-watches-leaves-a-login-card.md,
docs/adr/2026-11-15-a-login-cards-sign-in-fills-the-saved-login-first.md and
docs/adr/2026-11-18-the-chat-its-helpers-wake-is-still-the-users-turn.md."""

from atlas.store import login_cards, waits
from atlas.tools.registry import ToolContext

_USERS_WAITS = sorted(waits.STILL_THE_USERS_TURN)
_USERS_NEWEST = (
    "SELECT created_at FROM messages WHERE session_id=? AND role='user' AND active=1 "
    "AND summary=0 AND NOT COALESCE(json_extract(display_metadata,'$.from_atlas'),0) "
    "AND id=(SELECT max(id) FROM messages WHERE session_id=? AND role='user' AND active=1 "
    "AND summary=0)"
)
_ENDED_SINCE = (
    "SELECT 1 FROM runs WHERE task_id=? AND ended_at>? AND (ending IN "
    "('answered','stopped','failed','crashed','cancelled') OR ending='waiting' AND "
    f"COALESCE(detail,'') NOT IN ({','.join('?' * len(_USERS_WAITS))}))"
)


def in_users_chat(context: ToolContext) -> bool:
    """True for a call of the user's chat's own run: started by the chat, in the chat toolset, no
    Subagent's, and still on the user's newest words, with no run of its task ended since but on
    the user or the chat's own helpers, nor picked up again by Atlas after losing its place
    (`task_resumes`)."""
    task = context.run_state.task
    if context.run_state.trigger != "chat":
        return False
    if task is None:
        return True
    if task.toolset != "chat" or task.parent_id is not None:
        return False
    database = context.database
    newest = database.execute(_USERS_NEWEST, (task.session_id, task.session_id)).fetchone()
    if newest is None:
        return False
    if database.execute(_ENDED_SINCE, (task.id, newest[0], *_USERS_WAITS)).fetchone():
        return False
    resumed = database.execute("SELECT 1 FROM task_resumes WHERE task_id=?", (task.id,))
    return resumed.fetchone() is None


def user_is_there(context: ToolContext) -> bool:
    """True where `in_users_chat` is, and for a login card's own sign-in work once the user
    pressed Continue on the card (`login_cards.mark_continued`), with no run of it ended since but
    on the user (their Secure Form, their Hand back), nor picked up again by Atlas after losing
    its place: the user started it, so they are there to see what it signs in to."""
    if in_users_chat(context):
        return True
    task = context.run_state.task
    if task is None or task.toolset != login_cards.TOOLSET or task.parent_id is not None:
        return False
    database = context.database
    pressed = login_cards.continued_at(database, task.id)
    if pressed is None:
        return False
    if database.execute(_ENDED_SINCE, (task.id, pressed, *_USERS_WAITS)).fetchone():
        return False
    resumed = database.execute("SELECT 1 FROM task_resumes WHERE task_id=?", (task.id,))
    return resumed.fetchone() is None
