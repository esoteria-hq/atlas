"""Stacked execution, asked by the action decision when a call's card is made
(`action_decision.when_a_card_is_made`): scoped sales preparation and exact paid campaigns go now
through receipts, which its executor carries out (`action_decision.carry_out`); other outbound
effects retain their action-specific review. A Subagent's sends, launches and spends never run
here: their exact drafts go back to the Subagent for its report, and Atlas puts them on cards."""

from typing import cast

from atlas.approvals import app_launches, sales_exclusions, spend_approval
from atlas.authority import AuthorityChanged
from atlas.card_kinds import facts
from atlas.store import (
    action_reviews,
    requested_actions,
    sales_receipts,
    stackless_campaigns,
    tasks,
)
from atlas.store.approvals import Card
from atlas.store.card_recipients import recipients
from atlas.store.run_kind import Run
from atlas.tools.action_decision import levels
from atlas.tools.action_decision.decision import GoesNow, Refused, Stacked, Withdraws
from atlas.tools.registry import JsonObject, ToolContext, tool_error


def eligible(card: Card, run: Run) -> bool:
    """Whether Stacked execution may carry out `card` in `run`: scoped sales preparation or an
    exact paid campaign, and never a send, launch or spend of a Subagent's (Subagents draft and
    Atlas sends: their draft goes back in the Subagent's report)."""
    if run.subagent and facts(card.kind).kept_from_subagents:
        return False
    return card.kind in {
        "credits.spend",
        "instantly.send",
        "app.launch",
        "crm.change",
        "email.send",
    } or (
        card.kind == "tool.action"
        and card.payload.get("tool")
        in {"RunAppAction", "RunInstantlyMethod", "CreateInstantlyCampaign"}
    )


async def decide(card: Card, context: ToolContext) -> Stacked | None:
    """Stacked execution's answer once authenticated scope (`context.authorize`) permits it: the
    card goes now through Stacked's receipt, or is refused and dismissed (a repeat of an effect
    that has a receipt, a refused scope, someone the user left out, an authority that changed).
    None leaves the existing review policy in place. The model never supplies receipt payloads
    or an execution flag through a tool argument; scope reads the server-created exact effect."""
    task = context.task
    if task is None or context.authorize is None or not eligible(card, context.run):
        return None
    evidence = cast(JsonObject, card.payload.get("context") or {})
    if card.kind == "tool.action" and evidence.get("requires_exact_review"):
        return None
    if context.run.in_compose or context.run.atlas_own:
        return None
    dismissed = Withdraws(card)
    if previous := sales_receipts.repeated(context.database, card, task):
        return Stacked(
            Refused(
                tool_error(
                    f"This effect already has a {previous.status} receipt. "
                    "Read its outcome; do not repeat it.",
                    receipt_id=previous.id,
                ),
                dismissed,
            )
        )
    decision = await context.authorize(
        "stacked_sales_action",
        {
            "kind": card.kind,
            "account": card.account,
            "connection_id": card.connection_id,
            "effect": card.payload,
        },
        context,
    )
    if isinstance(decision, str) and card.kind == "email.send":
        # The email is a card the user decides; declining Stacked execution leaves it for their
        # click rather than dropping it.
        return None
    if isinstance(decision, str):
        return Stacked(Refused.because(decision, withdraws=dismissed))
    # Someone the user left out is refused before any card reaches them, waiting or not.
    if problem := _exclusion_problem(card, context):
        return Stacked(Refused.because(problem, withdraws=dismissed))
    if decision is not False:
        return None

    def guard() -> None:
        if not tasks.owned(context.database, task, now=context.clock().timestamp()):
            raise AuthorityChanged("The task changed or stopped before sales dispatch.")
        action_reviews.check(context.database, card.id, now=context.clock().timestamp())
        if problem := _exclusion_problem(card, context):
            raise AuthorityChanged(problem)
        if context.authority_guard:
            context.authority_guard()

    try:
        guard()
    except AuthorityChanged as error:
        # Nothing has been dispatched yet, so this is a definite not-done, never an unknown.
        return Stacked(Refused.because(str(error) + " Nothing was sent.", withdraws=dismissed))
    funded = stackless_campaigns.authorizing(
        context.database, context.tool_call_id, card.kind, card.payload, card.connection_id
    )
    if funded is None and (
        levels.waits_on_its_card(context)
        or card.kind in {"email.send", "instantly.send", "app.launch"}
    ):
        return None
    # A spend goes only with the user's Approve and passkey (`spend_approval`), never in scope.
    if spend_approval.charge_of(card.kind, card.payload) is not None:
        return None
    return Stacked(GoesNow(card, requested_actions.ASKED, guard))


def _exclusion_problem(card: Card, context: ToolContext) -> str | None:
    if card.kind == "email.send":
        return sales_exclusions.addresses_problem(
            context.database, recipients(card.kind, card.payload)
        )
    if card.kind == "app.launch":
        return app_launches.exclusion_problem(card.payload, context.database)
    if card.kind == "credits.spend" and card.payload.get("work") == "app.action":
        return sales_exclusions.lookup_problem(
            context.database,
            card.payload["arguments"],
            app_id=str(card.payload["app_id"]),
            action=str(card.payload["action"]),
        )
    return None
