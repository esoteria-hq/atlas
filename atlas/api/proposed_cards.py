"""The API's desk for the card a run's call proposed (`DeskCards`, the production adapter of
`tools.tool_context.CardDesk`): it applies the action decision on that card
(`tools.actions.apply_proposed`). A typed "send it" (`tools.typed_yes`) decides its draft card
as the user's typed yes on the approval desk and carries it out as any yes is, the step's result
saying it is on its way or why it can't go; once the decision on any other card is applied, one
reply card waits per thread (`one_reply.keep_one_reply`), the Rolodex's followers hear of any
change, and the sends that went at once are looked for (`ApprovalDesk.look_for_sent`)."""

import json

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.one_reply import keep_one_reply
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.approvals import approvals
from atlas.tools.actions import apply_proposed
from atlas.tools.proposed_cards import Proposal
from atlas.tools.registry import ToolContext, tool_error


class DeskCards:
    """The run's `CardDesk`, on the profile's approval desk and its Rolodex followers."""

    def __init__(self, followers: RolodexFollowers, desk: ApprovalDesk) -> None:
        self._followers = followers
        self._desk = desk

    async def apply(self, proposal: Proposal, output: str, context: ToolContext) -> str:
        return await apply_proposed(proposal, output, context, self)

    def typed_yes(self, card_id: str) -> str:
        """On its way, its outcome heard with the card; or the refusal, the card still
        waiting."""
        try:
            card = self._desk.typed_yes(card_id)
        except approvals.CardRefused as refused:
            return tool_error(f"{refused} The draft still waits for the user's Send.")
        return json.dumps(
            {
                "status": "sending",
                "message": f"Sending on the user's word: {card.summary}.",
                "next": "It goes exactly as its card showed it; how it went comes with the card. "
                "Don't send it again.",
            },
            ensure_ascii=False,
        )

    def settled(self, output: str, context: ToolContext, *, waiting: bool) -> str:
        result = keep_one_reply(self._desk, output, context) if waiting else output
        self._followers.check()
        self._desk.look_for_sent(context.session_id, context.tool_call_id)
        return result
