"""`ProposeMailboxRenewal` (chat and a routine's run)."""

import json

from pydantic import BaseModel, Field

from atlas import config
from atlas.approvals import mailbox_renewals
from atlas.approvals.sales_quotes import QuoteRefused
from atlas.integrations.blitz import lookups_configured
from atlas.integrations.instantly_orders import DOMAIN_YEAR, MAILBOX_MONTH
from atlas.tools.registry import (
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)


def atlas_mailbox_renewal(args: JsonObject, context: ToolContext) -> str:
    try:
        made = mailbox_renewals.asked_for(
            context.database,
            session_id=context.session_id,
            tool_call_id=context.run_state.tool_call_id,
            months=args.get("months"),
            prices=config.price_list(),
            now=context.clock().timestamp(),
        )
    except QuoteRefused as refused:
        return tool_error(str(refused))
    told = [mailbox_renewals.told_the_model(card.payload) for card in made]
    return json.dumps(
        {
            "approval_ids": [card.id for card in made],
            "quoted": " ".join(each["quoted"] for each in told),
            "message": " ".join(each["message"] for each in told),
        }
    )


def mailboxes_priced() -> bool:
    """Whether Atlas mailboxes can be renewed here: Atlas's own service is switched on and the
    price list prices a mailbox month and a domain year."""
    prices = config.price_list()
    return (
        lookups_configured()
        and prices is not None
        and prices.has(MAILBOX_MONTH)
        and prices.has(DOMAIN_YEAR)
    )


class ProposeMailboxRenewalParams(BaseModel):
    months: int | None = Field(
        default=None,
        description="For how many more months, as the user said; leave it out when"
        " they didn't, and they choose on the card.",
    )


_SCHEMA: JsonObject = schema_from_model(
    "Propose renewing the user's Atlas mailboxes when the user asks to keep them: shows a"
    " renewal Quote card for the months the user chooses, priced by Atlas, never by you. Use it"
    " when no renewal quote is waiting for them, such as after the user dismissed one or its"
    " Pay failed; nothing is charged before the user presses Pay and renew. Not for a new"
    " campaign's mailboxes (ProposeSalesQuote). Returns the card's approval id, what it quotes"
    " and the words to tell the user, or why it was refused.",
    ProposeMailboxRenewalParams,
)

register(
    "ProposeMailboxRenewal",
    _SCHEMA,
    atlas_mailbox_renewal,
    check_fn=mailboxes_priced,
    namespace="atlas",
    step=("prepare", "a renewal quote for your approval"),
)
