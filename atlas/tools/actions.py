"""The action decision applied on the card a call proposed (`apply_proposed`), for the adapters of
the run's desk (`tool_context.CardDesk`), never for dispatch itself: the card is decided when it
is made (`action_decision.when_a_card_is_made.decide_card`), that decision applied
(`action_decision.carry_out`), and what only the API does after it asked of the adapter
(`Settles`). A typed "send it" goes straight to the adapter, as the user's yes."""

from typing import Protocol

from atlas.store.approvals import find_card
from atlas.tools.action_decision.carry_out import carry_out
from atlas.tools.action_decision.decision import WaitsOnCard
from atlas.tools.action_decision.when_a_card_is_made import decide_card
from atlas.tools.proposed_cards import Proposal, TypedYes
from atlas.tools.tool_context import ToolContext


class Settles(Protocol):
    """What a desk does around the decision: decide a waiting draft as the user's typed yes, and
    settle the step once the decision on its card is applied."""

    def typed_yes(self, card_id: str) -> str:
        """The step's result once the waiting draft `card_id` is decided as the user's typed yes
        and carried out as any yes is: on its way, or why it can't go (it still waits)."""
        ...

    def settled(self, output: str, context: ToolContext, *, waiting: bool) -> str:
        """The step's result `output` (the decision on its card applied) once the step is
        settled: when the decision left the card `waiting` for the user, one reply card waits
        per thread (a newer reply replaces the one waiting, and the result says so); then the
        Rolodex's followers hear of any change, and a send that went at once is looked for
        until it is seen sent."""
        ...


async def apply_proposed(
    proposal: Proposal, output: str, context: ToolContext, desk: Settles
) -> str:
    """The call's result once the card it proposed (and said `output` of) is decided and the
    decision applied: carried out through its receipt, left waiting, withheld, or refused; or,
    for a typed "send it", once `desk` decided the draft as the user's yes. `context` has a
    task. Raises what carrying out a card raises when the task's authority changes as it runs."""
    if isinstance(proposal, TypedYes):
        return desk.typed_yes(proposal.card_id)
    decision = await decide_card(find_card(context.database, proposal.card_id), output, context)
    result = await carry_out(decision, output, context)
    return desk.settled(result, context, waiting=isinstance(decision, WaitsOnCard))
