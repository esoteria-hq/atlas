"""`FindApolloEmails`: getting work emails for a prospect list from Apollo, which spends the
rep's credits, so it proposes a `credits.spend` card (Apollo, how many people, the estimate and
the rep's balance, and how many on the list the rep left out were dropped from it first) and
returns at once (docs/adr/2026-10-09-proposing-never-blocks-a-run.md).
Nothing is spent before scoped Stacked authorization or the applicable review decision;
`atlas.approvals` then runs Apollo's bulk match and writes the
emails onto the rows. Phone numbers aren't offered: Apollo sends them later, to a web address
Atlas doesn't have."""

import json
from typing import Any, cast

import httpx

from atlas.approvals import approvals, cost_cards
from atlas.approvals.cost_cards import credits
from atlas.approvals.spent import dropped_first
from atlas.connections.apollo_emails import CREDITS_PER_EMAIL, credits_left
from atlas.connections.reach import NotConnected, Reach
from atlas.integrations.errors import ProviderError
from atlas.store.prospects import drop_left_out, find_list, rows_without_email
from atlas.tools.action_words import USES_CREDITS
from atlas.tools.arguments import count, text
from atlas.tools.connected import reach_from
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.prospects import no_list_named
from atlas.tools.registry import (
    Account,
    Effects,
    JsonObject,
    ToolContext,
    register,
    tool_error,
    within_scope,
)

NO_PHONES = (
    "Atlas can't get phone numbers from Apollo yet (Apollo sends them later, to a web address"
    " Atlas doesn't have), so the card gets emails only."
)


async def prospects_enrich(args: JsonObject, context: ToolContext) -> str:
    named = text(args, "list")
    if named is None:
        return tool_error("Say which list: its id or name.")
    listed = find_list(context.database, named)
    if listed is None:
        return tool_error(no_list_named(context, named))
    phones = NO_PHONES if args.get("phones") is True else ""
    left_out = len(drop_left_out(context.database, listed.id))
    dropped = f" {dropped_first(left_out)}" if left_out else ""
    raw = args.get("rows")
    chosen = cast(list[int], raw) if isinstance(raw, list) else []
    if raw is not None and (not chosen or any(type(row) is not int or row <= 0 for row in chosen)):
        return tool_error("Choose nonempty positive row numbers, or omit rows for every kept row.")
    waiting = len(rows_without_email(context.database, listed.id, rows=chosen))
    if not waiting:
        return _answer(
            {"list_id": listed.id, "list": listed.name},
            f"Every kept row on “{listed.name}” has an email or was looked up already, so"
            f" there's nothing to spend credits on.{dropped} {phones}".strip(),
        )
    try:
        reach = reach_from(context, text(args, "account"), "apollo")
    except NotConnected as error:
        return tool_error(str(error))
    scoped = await within_scope("FindApolloEmails", {**args, "account": reach.account}, context)
    if isinstance(scoped, str):
        return tool_error(scoped)
    context = scoped
    balance = await _balance(reach)
    if balance is not None and balance < CREDITS_PER_EMAIL:
        return _answer(
            {"list_id": listed.id, "list": listed.name, "balance": balance},
            "Apollo says the user has no credits left for emails this cycle, so no card was"
            " proposed: the user can buy more or wait for the next cycle in Apollo.",
        )
    wanted = count(args, "count", waiting, at_most=waiting)
    payload: JsonObject = {
        "app": "Apollo",
        "action": "Get work emails",
        "work": "apollo.emails",
        "list_id": listed.id,
        "prospect_list": listed.name,
        "rows": chosen,
        "count": wanted,
        "most": waiting,
        "unit": "people",
        "credits_each": CREDITS_PER_EMAIL,
        "estimated_credits": wanted * CREDITS_PER_EMAIL,
        "balance": balance,
        "left_out": left_out,
    }
    card = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        reach=reach,
        kind="credits.spend",
        payload=payload,
        summary=f"Get emails from Apollo for “{listed.name}”",
        now=context.clock().timestamp(),
    )
    has = (
        "Apollo didn't say how many the user has"
        if balance is None
        else (f"the user has {credits(balance)}")
    )
    said = (
        f"Proposed: getting emails from Apollo for {wanted:,} people on “{listed.name}” (about"
        f" {credits(wanted * CREDITS_PER_EMAIL)} credits; {has}) is waiting for the user's approval"
        f" in Atlas. No credits have been spent.{dropped}"
    )
    result: dict[str, Any] = {"approval_id": card.id, "list_id": listed.id}
    if warnings := cost_cards.warnings(payload):
        result["warnings"] = warnings
    return proposes(ProposedCard(card.id), _answer(result, f"{said} {phones}".strip()))


async def _balance(reach: Reach) -> float | None:
    try:
        return await credits_left(reach)
    except (ProviderError, httpx.HTTPError):
        return None


def _answer(result: dict[str, Any], message: str) -> str:
    return json.dumps({**result, "message": message}, ensure_ascii=False)


_ENRICH: JsonObject = {
    "description": (
        "Get work emails from Apollo for kept prospect rows that lack them, with the user's "
        "Apollo credits and selected account. Load using-apollo. "
        + USES_CREDITS
        + " An explicit scoped Stacked request runs directly after runtime verification; "
        "otherwise an exact card remains pending. No Atlas dollar quote applies. Phones "
        "requiring an unavailable callback are unsupported. Preserve partial results and "
        "verification status. Not for emails on Atlas's own Sales quote (FindProspectEmails). "
        "Returns how many rows got an email, with each email's verification status kept on the "
        "list, or the card waiting for the user's yes."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "list": {"type": "string", "description": "Required. The list's id or name."},
            "rows": {
                "type": "array",
                "items": {"type": "integer", "minimum": 1},
                "minItems": 1,
                "description": "Optional. Only these retained row numbers; default every kept row.",
            },
            "count": {
                "type": "integer",
                "description": "Optional. How many people, the first that many without an email;"
                " default all of them.",
            },
            "phones": {
                "type": "boolean",
                "description": "Optional. Whether the user asked for phone numbers too.",
            },
            "account": {
                "type": "string",
                "description": "Optional. The Apollo account, when the user connected several.",
            },
        },
        "required": ["list"],
    },
}

register(
    "FindApolloEmails",
    _ENRICH,
    prospects_enrich,
    needs=Account("apollo"),
    spends_credits=True,
    namespace="atlas",
    step=("fill", "in details on prospects"),
    status="prospecting",
    effects=Effects(makes_card=True, acts=True),
    row=("Enrich people", "spends"),
    from_others=True,
)
