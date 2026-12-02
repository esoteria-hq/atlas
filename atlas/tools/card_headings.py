"""Apply a call's checked heading to the cards it created, using their fields and chat, and to
the Atlas card whose work made them, so a card waiting on a draft never keeps the name of what
woke it (.scratch/proactivity/spec.md)."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atlas.tools.registry import ToolContext


def give_heading(context: "ToolContext", heading: object) -> None:
    """The heading the model wrote for the cards this call made, each checked against what it
    came from: its own fields and the chat. None: the call gave none."""
    from atlas.store import approvals, card_headings, sessions

    if heading is None:
        return
    made = approvals.cards_of_call(context.database, context.session_id, context.tool_call_id)
    if not made:
        return
    chat = "\n".join(
        message.content
        for message in sessions.active_messages(context.database, context.session_id)
    )
    for card in made:
        source = card_headings.source_of(card.summary, card.payload, chat)
        other = card_headings.other_money(card.payload)
        if kept := card_headings.checked(heading, source, other_currency=other):
            approvals.set_heading(context.database, card.id, kept)
            _title_owning_card(context, kept)


def _title_owning_card(context: "ToolContext", heading: str) -> None:
    """The Atlas card a draft belongs to takes its heading; a saved routine's card keeps the
    routine's name, and the user's own discussion of a card leaves the card as it is."""
    from atlas.store import execution_cards

    if context.task is None:
        return
    owner = execution_cards.owning_card(context.database, context.task.id, discussions=False)
    card = execution_cards.find(context.database, owner) if owner else None
    if card is not None and card.origin_kind != "routine":
        execution_cards.retitle(context.database, card.task_id, heading)
