"""The executor of the action decision when a call's card is made (`carry_out`): it applies one
`CardDecision` and gives what the model is told. A card that goes now is approved, what let it go
kept (`requested_actions`), and carried out through its receipt (`receipt_execution`); a card the
decision takes back (Stacked's refusal among them) is withdrawn before the user sees it, letting go
of what it held; a send Atlas already made, made again, is kept on that send as not made again
(`sends_not_made_again`); a computerUse Subagent's website send moves to its parent's chat. Every
other answer is told as decided."""

import json
from typing import cast

from atlas.approvals import approvals
from atlas.authority import AuthorityChanged
from atlas.connections.reach import Using
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.store import approvals as approvals_store
from atlas.store import requested_actions, sales_receipts, sends_not_made_again, sessions
from atlas.store.approvals import Card, find_card, finish
from atlas.store.db import transaction
from atlas.tools import receipt_execution
from atlas.tools.action_decision.decision import (
    AsksInChat,
    CardDecision,
    GoesNow,
    LeftToCheck,
    Refused,
    Repeats,
    Stacked,
    WaitsInParentChat,
    WaitsOnCard,
    Withdraws,
    Withheld,
)
from atlas.tools.card_claims import now_a_card
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_outcome import tool_error

# What a tool's proposal says of its card, which Stacked's receipt replaces.
_PROPOSAL_ONLY = frozenset({"approval_id", "message", "warnings"})


async def carry_out(decision: CardDecision, proposed: str, context: ToolContext) -> str:
    """Apply `decision` on the card the running call proposed, which it said `proposed` of, and
    give the call's result. Raises what carrying out a card that goes now raises when the task's
    authority changes as it runs (`AuthorityChanged`), but for Stacked's, whose receipt is then
    unknown."""
    match decision:
        case GoesNow():
            return await _requested(decision, context)
        case Stacked(answer=answer):
            said = await _stacked(answer, context)
            kept = {k: v for k, v in json.loads(proposed).items() if k not in _PROPOSAL_ONLY}
            return json.dumps(kept | json.loads(said), ensure_ascii=False)
        case WaitsInParentChat():
            approvals_store.move_to_session(context.database, decision.card.id, decision.session_id)
            return decision.output
        case Repeats(of=Card() as repeated, withdraws=Withdraws(card=card, unseen=True)):
            # Its card forgotten and the repeat kept on the send it repeats, together.
            task = context.task
            with transaction(context.database):
                _forget_unseen(card, context)
                sends_not_made_again.keep(
                    context.database,
                    repeated.id,
                    task.id if task else None,
                    now=context.clock().timestamp(),
                )
            return decision.output
        case Refused() | Withheld() | LeftToCheck() | Repeats():
            if decision.withdraws is not None:
                await _withdraw(decision.withdraws, context)
            return decision.output
        case WaitsOnCard(card_id=str() as card_id):
            return _names_its_card(decision.output, card_id, context)
        case WaitsOnCard() | AsksInChat():
            return decision.output


def _names_its_card(output: str, card_id: str, context: ToolContext) -> str:
    """The result of a call that waits on the card `card_id`, saying first that the card is now
    in front of the user and its id, as every card's tool says it (`card_claims.now_a_card`)."""
    card = find_card(context.database, card_id)
    try:
        said: object = json.loads(output)
    except ValueError:
        return output
    if card is None or not isinstance(said, dict) or "card" in said:
        return output
    source = sessions.sources(context.database, [card.session_id]).get(card.session_id)
    told = now_a_card(f"“{card.summary}”", card.id, in_chat=source == "chat")
    return json.dumps({"card": told, **cast(dict[str, object], said)}, ensure_ascii=False)


async def _requested(decision: GoesNow, context: ToolContext) -> str:
    """A card the user's request lets go at once, carried out: its receipt, or why it wasn't
    confirmed."""
    done = await _goes(decision, context)
    if done.status != "sent":
        return tool_error(
            done.problem or "The requested change could not be confirmed.",
            receipt_id=done.id,
            status=done.status,
            uncertain=done.status == "unknown",
        )
    result = json.loads((done.outcome or {}).get("answer", "{}"))
    return json.dumps(
        {
            "receipt_id": done.id,
            "status": done.status,
            "result_id": done.result_id,
            "result_link": done.result_link,
            "message": f"Completed: {done.summary}.",
            **result,
        },
        ensure_ascii=False,
    )


async def _stacked(answer: GoesNow | Refused, context: ToolContext) -> str:
    """Stacked's answer applied: its card carried out and its sales receipt observed (unknown when
    the task's authority changed as it ran), or its refusal with the card dismissed."""
    if isinstance(answer, Refused):
        if answer.withdraws is not None:
            await _withdraw(answer.withdraws, context)
        return answer.output
    try:
        done = await _goes(answer, context)
    except AuthorityChanged as error:
        unknown = finish(context.database, answer.card.id, "unknown", problem=str(error))
        assert unknown is not None
        done = unknown
    return json.dumps(sales_receipts.observed(context.database, done, context.clock().isoformat()))


async def _goes(decision: GoesNow, context: ToolContext) -> Card:
    """Approve the card, keep what let it go, and carry it out through its receipt."""
    task = context.task
    assert task is not None
    card = decision.card
    with transaction(context.database):
        approved = approvals.approve(
            context.database, card.id, {}, now=context.clock().timestamp(), by=None
        )
        requested_actions.record(context.database, card.id, task.id, decision.allowed)
    return await receipt_execution.execute(approved, context, decision.guard)


def _forget_unseen(card: Card, context: ToolContext) -> None:
    """Forget `card`, still pending, as if never made (`Withdraws(unseen=True)`)."""
    current = find_card(context.database, card.id)
    if current is not None and current.status == "pending":
        approvals_store.forget_unseen(context.database, card.id)


async def _withdraw(withdrawn: Withdraws, context: ToolContext) -> None:
    """Dismiss a card nobody decided, before the user sees it, while it is still pending, letting
    go of what it held (a parked page, a spend request)."""
    now = context.clock().timestamp()
    current = find_card(context.database, withdrawn.card.id)
    if current is None or current.status != "pending":
        return
    if withdrawn.unseen:
        approvals_store.forget_unseen(context.database, current.id)
        return
    dismissed = approvals.dismiss(context.database, withdrawn.card.id, now=now, by=None)
    if isinstance(context.providers, Providers):
        computer = context.cloud_computer
        await approvals.release(
            dismissed,
            Using(
                context.database,
                context.providers,
                context.clock,
                cloud_computer=computer if isinstance(computer, CloudComputer) else None,
            ),
        )
