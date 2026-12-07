"""Apply a call's checked heading to the cards it created and to the Atlas card whose work made
them."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atlas.tools.registry import ToolContext


def give_heading(context: "ToolContext", heading: object) -> None:
    """The heading the model wrote for the cards this call made, checked against what they came
    from: their fields and the chat. None: the call gave none."""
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
    summaries = "\n".join(card.summary for card in made)
    source = card_headings.source_of(summaries, [card.payload for card in made], chat)
    for card in made:
        other = card_headings.other_money(card.payload)
        if kept := card_headings.checked(heading, source, other_currency=other):
            approvals.set_heading(context.database, card.id, kept)
            _title_owning_card(context, kept)


def _title_owning_card(context: "ToolContext", heading: str) -> None:
    from atlas.store import execution_cards

    if context.task is None:
        return
    owner = execution_cards.owning_card(context.database, context.task.id, discussions=False)
    card = execution_cards.find(context.database, owner) if owner else None
    if card is not None and card.origin_kind != "routine":
        execution_cards.retitle(context.database, card.task_id, heading)
