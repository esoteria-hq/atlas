"""What a card's tool tells the model in a chat, Grok Bot's way: drafting doesn't end its turn,
the user's Send wakes it with what went (`api/chat_wakes.py`), and a dismissal reaches it with
its next turn; a card that spends holds the turn, and its outcome wakes it
(`docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`)."""

from atlas.store import sessions
from atlas.tools.registry import ToolContext

WOKEN_ON_SEND = (
    " Nothing has been sent; the user reviews, may edit, and sends or dismisses it from the card."
    " When they press Send you're woken with what went out; you learn of a dismissal on your next"
    " turn."
)


def woken_on_send(context: ToolContext) -> str:
    """`WOKEN_ON_SEND` for a card a chat raised; nothing for one on Approvals."""
    return WOKEN_ON_SEND if _in_chat(context) else ""


def _in_chat(context: ToolContext) -> bool:
    return (
        sessions.sources(context.database, [context.session_id]).get(context.session_id) == "chat"
    )
