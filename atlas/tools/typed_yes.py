"""The user's later typed yes sends the exact already-shown draft through its existing card.
Grok: "'Send it' while the card is showing counts as pressing Send". When Atlas sends directly
(SendEmail, SendSlackMessage or SendIMessage), exactly matching the email, Slack message or text
waiting in this chat, that card is what goes. Auto Review
checks it first as it checks any send now (the user's words are its trusted input), and a block
leaves the card waiting with the reviewer's reason; allowed, the call proposes that card as the
user's typed yes (`proposed_cards.TypedYes`), which dispatch has the API decide as their yes
(`approvals.DecidedBy` "typed") and carry out as any yes is
(`api.approval_cards.ApprovalDesk.typed_yes`). Whether it goes is the action decision's,
as for any card that goes at once (`action_decision.when_a_card_is_made.at_once`): whatever keeps
the card for the user's click (the floor, Needs approval, a Subagent's or a round's work, nothing
to check it) keeps it waiting here too. What the send answers (`replying_to`, a text's `answers`:
the newest message as Atlas reads it now) is no part of the match: the user's "send it" names the
draft that shows, though the other person wrote again since."""

import json

from atlas.store.approvals import JsonObject
from atlas.store.requested_actions import Allowed
from atlas.tools.action_decision.sends import (
    later_user_direction,
    same_draft,
    sent_directly,
    waiting_drafts,
)
from atlas.tools.action_decision.when_a_card_is_made import at_once
from atlas.tools.proposed_cards import TypedYes, proposes
from atlas.tools.registry import ToolContext


async def said_to_send(
    kind: str, connection_id: str | None, payload: JsonObject, context: ToolContext
) -> str | None:
    """The call's result when it sends now exactly what a draft card of `kind` waits with in this
    chat: the card to decide as the user's typed yes, or, blocked, the card left waiting with the
    reviewer's reason. None when no such card waits or it waits for the user's click."""
    if not sent_directly(kind, context):
        return None
    card = next(
        (
            each
            for each in waiting_drafts(kind, connection_id, context)
            if same_draft(each.payload, payload) and later_user_direction(each, context)
        ),
        None,
    )
    if card is None:
        return None
    goes = await at_once(card, context, confirmed_draft=True)
    if goes is None:
        return None
    if not isinstance(goes, Allowed):
        # Its draft card is the user's approval, still waiting: nothing for this step to bind.
        said: JsonObject = json.loads(goes.output)
        said["waiting_card"] = said.pop("approval_id", card.id)
        return json.dumps(said, ensure_ascii=False)
    said_so = json.dumps(
        {
            "approval_id": card.id,
            "message": "Sending the draft the user said to send, as it showed on its card.",
        },
        ensure_ascii=False,
    )
    return proposes(TypedYes(card.id), said_so)
