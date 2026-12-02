"""The session context: what one session's frozen prompt holds that another session of its kind
doesn't (the day it started, the user's memory, the Rolodex's index, its folder, its own
instructions or assignment), frozen after the instructions every session of that kind shares and
sent as the conversation's first message, as Grok Bot sends its <user_info>
(docs/adr/2026-11-05-the-session-context-is-the-first-message.md)."""

from collections.abc import Iterable

OPEN = "<session_context>"
CLOSE = "</session_context>"
# Read with the frozen text, so a store or topic the context holds counts as held
# (`memory.context.current_memory_context`).
_LEAD = (
    "This conversation's context, part of your instructions, as it stood when the conversation "
    "started."
)
_SEPARATOR = "\n\n"


def appended(instructions: str, context: Iterable[str]) -> str:
    """The frozen text: `instructions`, then the non-empty `context` parts inside one session
    context block; `instructions` alone when there are none."""
    parts = [part for part in context if part]
    if not parts:
        return instructions
    block = "\n\n".join([OPEN, _LEAD, *parts, CLOSE])
    return f"{instructions}{_SEPARATOR}{block}" if instructions else block


def split(frozen: str) -> tuple[str, str]:
    """`frozen` as sent: the instructions every session of its kind shares, and its session
    context block ("" when it has none, as a side call's instructions never do)."""
    if frozen.startswith(OPEN):
        return "", frozen
    instructions, found, context = frozen.partition(_SEPARATOR + OPEN)
    return (instructions, OPEN + context) if found else (frozen, "")
