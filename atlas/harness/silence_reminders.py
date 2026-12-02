"""Grok Bot's two silence reminders, for a chat turn the user opened: one when the turn began with
tool calls and no text SendToUser (its start-of-turn acknowledgement reminder), one after several
tool calls with no SendToUser (its send-to-user silence reminder). Either goes once, as news on the
newest tool result, and the calls are counted again from it. Helpers, runs nobody watches, hidden
wakes and a turn after a turn-ending send get neither, as Grok Bot's subagents, automation runs
and silence-allowed revivals don't
(docs/adr/2026-11-04-a-silent-turn-is-reminded-to-send-as-grok-bot-does.md)."""

import json
import logging
import sqlite3
from collections.abc import Sequence
from typing import cast

from atlas.store.sessions import Message, active_messages
from atlas.tools.registry import REACT_TO_MESSAGE, SEND_TO_USER, concrete_call

# Grok Bot's thresholds (`DEFAULT_START_OF_TURN_ACK_THRESHOLD`,
# `DEFAULT_SEND_MESSAGE_REMINDER_THRESHOLD`): a reminder goes once more calls than these were made.
ACK_AFTER = 1
SEND_AFTER = 6

# Grok Bot's `REQUESTED_VOICE_MEMO_SILENCE_CLAUSE`, closing both reminders: a turn the user asked
# to hear spoken stays silent until its memo (the voice skill, SendToUser's `voice_memo`).
VOICE_MEMO_SILENCE = (
    "If they asked to hear the answer spoken, do not send an acknowledgement or status update. "
    f"Keep working in silence until the spoken answer is ready, then that first {SEND_TO_USER} is "
    "the memo."
)

# Grok Bot's `START_OF_TURN_ACK_REMINDER_MESSAGE`, without its cursor-agent card clause (Atlas has
# none).
START_OF_TURN_ACK = (
    f"You opened this turn by calling tools without first sending to the user, so they are "
    f"watching silence and may think the app froze. Acknowledge them RIGHT NOW by actually "
    f"invoking the {SEND_TO_USER} tool. Make a real tool/function call, not text you write. "
    f"Plain assistant text is NEVER shown to the user; only a real {SEND_TO_USER} tool invocation "
    f"reaches them, so if you don't call the tool they just keep seeing silence. Make that first "
    f"{SEND_TO_USER} a one-line text acknowledgement, before any further tool call, then continue "
    f"the work. A widget or attachment does not count as this acknowledgement. "
    f"{VOICE_MEMO_SILENCE}"
)

# Grok Bot's send-to-user silence reminder: its opening, its body (the delegation wording when the
# run can start a Subagent) and its progress-update clause.
_OPENING = (
    f"You have made several tool calls without a {SEND_TO_USER}, so the user is currently "
    f"watching silence."
)
_ONE_UPDATE = (
    "Send one brief update in a complete sentence, saying what you found or what happens next, "
    "not a play-by-play of each step, before continuing."
)
_BODY = (
    f"{_OPENING} Actually invoke the {SEND_TO_USER} tool now. Make a real tool/function call, not "
    f"text you write. Plain assistant text is NEVER shown to the user; only a real {SEND_TO_USER} "
    f"tool invocation reaches them, so if you don't call the tool they just keep seeing silence. "
    f"{_ONE_UPDATE}"
)
_DELEGATION_BODY = (
    f"{_OPENING} Invoke the {SEND_TO_USER} tool now. {_ONE_UPDATE} If this is nontrivial work "
    "that you should be delegating to a subagent, please do that instead of blocking yourself."
)
_NOT_FINISHED = (
    "This update does not finish the turn, so leave end_turn off. When the work is done, send the "
    f"final answer in its own {SEND_TO_USER} with end_turn: true; plain text you write after this "
    "update never reaches the user."
)
SEND_TO_USER_SILENCE = f"{_BODY} {_NOT_FINISHED} {VOICE_MEMO_SILENCE}"
DELEGATING_SEND_TO_USER_SILENCE = f"{_DELEGATION_BODY} {_NOT_FINISHED} {VOICE_MEMO_SILENCE}"

_REMINDERS = frozenset({START_OF_TURN_ACK, SEND_TO_USER_SILENCE, DELEGATING_SEND_TO_USER_SILENCE})

logger = logging.getLogger(__name__)


def after_step(connection: sqlite3.Connection, session_id: str, *, delegates: bool) -> str:
    """The reminder a chat's step calls for (`due`) on the session as it stands, logged as Grok
    Bot logs each one it injects."""
    reminder = due(active_messages(connection, session_id), delegates=delegates)
    if reminder:
        kind = "acknowledge" if reminder == START_OF_TURN_ACK else "send an update"
        logger.info("silence reminder for session %s: %s", session_id, kind)
    return reminder


def due(history: Sequence[Message], *, delegates: bool) -> str:
    """The reminder the next call's newest tool result carries, or "" for none. `history` is the
    session's active messages with their notes; `delegates` says the run can start a Subagent.
    The turn is read back to its opening: the user's own message opens one the reminders cover;
    a hidden or Atlas-written message, a summary, a turn-ending send or a reply with no calls
    before any user message means a turn nobody opened, which they don't."""
    calls, counting, acknowledged = 0, True, False
    for message in reversed(history):
        if message.role == "user":
            shown = message.display_metadata
            if message.summary or shown.hidden or shown.from_atlas:
                return ""
            break
        if message.role == "tool":
            if _ended_turn(message):
                return ""
            counting = counting and not any(note.news in _REMINDERS for note in message.notes)
            continue
        if not message.tool_calls:
            return ""
        made = [concrete_call(call.name, call.arguments) for call in message.tool_calls]
        names = [name for name, _ in made]
        acknowledged = acknowledged or any(_acknowledges(*call) for call in made)
        if counting and SEND_TO_USER in names:
            counting = False
        elif counting:
            calls += len(names)
    else:
        return ""
    if not acknowledged and calls > ACK_AFTER:
        return START_OF_TURN_ACK
    if calls > SEND_AFTER:
        return DELEGATING_SEND_TO_USER_SILENCE if delegates else SEND_TO_USER_SILENCE
    return ""


def _acknowledges(name: str, arguments: str) -> bool:
    """A text SendToUser, or a reaction: what Grok Bot takes as the turn's acknowledgement."""
    if name == REACT_TO_MESSAGE:
        return True
    if name != SEND_TO_USER:
        return False
    try:
        args: object = json.loads(arguments or "{}")
    except ValueError:
        return False
    return isinstance(args, dict) and cast(dict[str, object], args).get("type", "text") == "text"


def _ended_turn(result: Message) -> bool:
    try:
        output: object = json.loads(result.content)
    except ValueError:
        return False
    return isinstance(output, dict) and cast(dict[str, object], output).get("turn") == "ended"
