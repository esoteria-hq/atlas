"""Whether a tool call is in the user's own chat, where they are there to see what it does
(`in_users_chat`), and whether the user is there at all (`user_is_there`): their chat, or a login
card's sign-in work their Continue on the card started. A saved login is filled only where the user
is there: a routine's, Atlas's own or an event's run never does, nor a Subagent, nor a run Atlas
carried on by itself after the user's turn had ended (a background command's news, a busy model
provider's wait, work that lost its place, the user's Continue after a stop): nobody may be there
to see it. The chat its own helpers' reports wake is still the user's turn, as Grok Bot's chat is
(.scratch/cloud-computer-grok/spec.md, Routines and logins;
docs/adr/2026-10-29-a-run-nobody-watches-leaves-a-login-card.md,
docs/adr/2026-11-15-a-login-cards-sign-in-fills-the-saved-login-first.md,
docs/adr/2026-11-18-the-chat-its-helpers-wake-is-still-the-users-turn.md)."""

from atlas.store import login_cards, waits
from atlas.tools.registry import ToolContext

# What a run of the chat's work waits on that keeps the user's turn (their answer or Secure Form,
# their Hand back, their yes on a card, the chat's own helpers): a run carried on from one is still
# theirs.
_USERS_WAITS = sorted(waits.STILL_THE_USERS_TURN)
# The time of the chat's newest message the user wrote themselves, when it is the newest user
# message at all (Atlas's own words carried into the chat, and compression summaries, aren't).
_USERS_NEWEST = (
    "SELECT created_at FROM messages WHERE session_id=? AND role='user' AND active=1 "
    "AND summary=0 AND NOT COALESCE(json_extract(display_metadata,'$.from_atlas'),0) "
    "AND id=(SELECT max(id) FROM messages WHERE session_id=? AND role='user' AND active=1 "
    "AND summary=0)"
)
# A run of the task that ended after the user's newest words other than on the user or its own
# helpers (answered, stopped, failed, or waiting on a command or a busy provider): the run now
# going is one Atlas carried on.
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
    task = context.task
    if context.trigger != "chat":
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


# When the user last pressed Continue on the login card whose sign-in work this is.
_CONTINUED_AT = "SELECT max(created_at) FROM task_authority WHERE task_id=? AND instruction=?"


def user_is_there(context: ToolContext) -> bool:
    """True where `in_users_chat` is, and for a login card's own sign-in work once the user
    pressed Continue on the card (`login_cards.CONTINUED`), with no run of it ended since but on
    the user (their Secure Form, their Hand back), nor picked up again by Atlas after losing its
    place: the user started it, so they are there to see what it signs in to."""
    if in_users_chat(context):
        return True
    task = context.task
    if task is None or task.toolset != login_cards.TOOLSET or task.parent_id is not None:
        return False
    database = context.database
    pressed = database.execute(_CONTINUED_AT, (task.id, login_cards.CONTINUED)).fetchone()[0]
    if pressed is None:
        return False
    if database.execute(_ENDED_SINCE, (task.id, pressed, *_USERS_WAITS)).fetchone():
        return False
    resumed = database.execute("SELECT 1 FROM task_resumes WHERE task_id=?", (task.id,))
    return resumed.fetchone() is None
