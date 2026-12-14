"""`EnrichProspectList`: multi-provider email waterfall across connected people-finder apps, on a
`credits.spend` card (`work: "prospects.waterfall"`)."""

from __future__ import annotations

import json
from typing import Annotated, Any, cast

from pydantic import BaseModel, Field

from atlas.approvals import approvals, cost_cards
from atlas.approvals.cost_cards import credits
from atlas.approvals.spent import dropped_first
from atlas.connections.prospect_waterfall import (
    CREDITS_PER_EMAIL,
    DEFAULT_ORDER,
    plan_waterfall,
    provider_balance,
)
from atlas.store.prospects import drop_left_out, find_list, rows_without_email
from atlas.tools.action_words import USES_CREDITS
from atlas.tools.arguments import count, text
from atlas.tools.connected import using
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.prospects import no_list_named
from atlas.tools.registry import (
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
    within_scope,
)


async def enrich_prospect_list(args: JsonObject, context: ToolContext) -> str:
    named = text(args, "list")
    if named is None:
        return tool_error("Say which list: its id or name.")
    listed = find_list(context.database, named)
    if listed is None:
        return tool_error(no_list_named(context, named))
    chosen = _selected_rows(args)
    if chosen is None:
        return tool_error("Choose nonempty positive row numbers, or omit rows for every kept row.")
    preferred = _preferred_providers(args)
    left_out = len(drop_left_out(context.database, listed.id))
    dropped = f" {dropped_first(left_out)}" if left_out else ""
    waiting = len(rows_without_email(context.database, listed.id, rows=chosen))
    if not waiting:
        return _answer(
            {"list_id": listed.id, "list": listed.name},
            f"Every kept row on “{listed.name}” has an email or was looked up already, so"
            f" there's nothing to spend credits on.{dropped}",
        )
    steps, missing = plan_waterfall(using(context), preferred=preferred)
    if missing:
        return tool_error(
            f"Provider(s) not connected or unsupported for email waterfall: {', '.join(missing)}."
            f" Supported providers: {', '.join(DEFAULT_ORDER)}."
        )
    if not steps:
        return tool_error(
            "No email-finder provider is connected. Ask the user to connect one or more of"
            f" {', '.join(DEFAULT_ORDER)} on the Connectors page."
        )
    primary = steps[0]
    scoped = await within_scope(
        "EnrichProspectList",
        {**args, "account": primary.reach.account or primary.name},
        context,
    )
    if isinstance(scoped, str):
        return tool_error(scoped)
    context = scoped

    balances = [await provider_balance(step) for step in steps]
    combined_balance: float | None = (
        sum(b for b in balances if b is not None)
        if balances and all(b is not None for b in balances)
        else None
    )
    if combined_balance is not None and combined_balance < CREDITS_PER_EMAIL:
        return _answer(
            {"list_id": listed.id, "list": listed.name, "balance": combined_balance},
            "The connected email-finder providers report no credits left, so no card was proposed.",
        )

    wanted = count(args, "count", waiting, at_most=waiting)
    sample_rows = _sample_rows(args)
    if sample_rows is not None:
        wanted = min(wanted, sample_rows, waiting)

    chain_label = " → ".join(step.name for step in steps)
    action_label = (
        f"Email waterfall ({chain_label}) — {wanted}-row test run"
        if sample_rows is not None
        else f"Email waterfall ({chain_label})"
    )
    payload: JsonObject = {
        "app": chain_label,
        "action": action_label,
        "work": "prospects.waterfall",
        "list_id": listed.id,
        "prospect_list": listed.name,
        "rows": chosen,
        "count": wanted,
        "most": waiting,
        "unit": "people",
        "credits_each": CREDITS_PER_EMAIL,
        "estimated_credits": wanted * CREDITS_PER_EMAIL,
        "balance": combined_balance,
        "left_out": left_out,
        "providers": [
            {
                "provider": step.provider_id,
                "name": step.name,
                "connection_id": step.reach.connection.id,
            }
            for step in steps
        ],
    }
    if sample_rows is not None:
        payload["sample_rows"] = sample_rows
    card = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        reach=primary.reach,
        kind="credits.spend",
        payload=payload,
        summary=f"Enrich emails ({chain_label}) for “{listed.name}”",
        now=context.clock().timestamp(),
        account=primary.reach.account or primary.name,
    )
    has = (
        "one or more providers didn't report a credit balance"
        if combined_balance is None
        else f"the user has {credits(combined_balance)} combined credits"
    )
    said = (
        f"Proposed: enriching {wanted:,} people on “{listed.name}” via {chain_label} (up to"
        f" {credits(wanted * CREDITS_PER_EMAIL)} credits; {has}) is waiting for the user's approval"
        f" in Atlas. No credits have been spent.{dropped}"
    )
    result: dict[str, Any] = {
        "approval_id": card.id,
        "list_id": listed.id,
        "providers": [step.provider_id for step in steps],
    }
    if warnings := cost_cards.warnings(payload):
        result["warnings"] = warnings
    return proposes(ProposedCard(card.id), _answer(result, said))


def _selected_rows(args: JsonObject) -> list[int] | None:
    raw = args.get("rows")
    if raw is None:
        return []
    if not isinstance(raw, list):
        return None
    chosen = cast(list[object], raw)
    if not chosen or any(type(row) is not int or row <= 0 for row in chosen):
        return None
    return [cast(int, row) for row in chosen]


def _preferred_providers(args: JsonObject) -> list[str] | None:
    raw = args.get("providers")
    if raw is None:
        return None
    if not isinstance(raw, list):
        return None
    names = [str(item).strip().lower() for item in cast(list[object], raw) if str(item).strip()]
    return names or None


def _sample_rows(args: JsonObject) -> int | None:
    raw = args.get("sample_rows")
    if type(raw) is int and raw >= 1:
        return raw
    return None


def _answer(result: dict[str, Any], message: str) -> str:
    return json.dumps({**result, "message": message}, ensure_ascii=False)


class EnrichProspectListParams(BaseModel):
    list_ref: str = Field(alias="list", description="Required. The list's id or name.")
    providers: list[str] | None = Field(
        default=None,
        description="Optional. Ordered list of provider ids to chain (e.g. ['hunter', 'prospeo',"
        " 'apollo']). Defaults to connected providers in standard waterfall order.",
    )
    rows: list[Annotated[int, Field(ge=1)]] | None = Field(
        default=None,
        min_length=1,
        description="Optional. Only enrich these kept row numbers; default every kept row missing"
        " an email.",
    )
    count: int | None = Field(
        default=None,
        ge=1,
        description="Optional. How many waiting rows to enrich; default all of them.",
    )
    sample_rows: int | None = Field(
        default=None,
        ge=1,
        description="Optional. Preview on only the first N rows (for example 1) before spending"
        " credits on the full list.",
    )


_SCHEMA: JsonObject = schema_from_model(
    "Run a multi-provider email enrichment waterfall across whichever people-finder providers the"
    " user connected (Hunter, Prospeo, Tomba, Icypeas, Blitz, Apollo). Cascades only still-missing"
    " rows to each next provider, writes found emails onto the prospect list, and marks remaining"
    " misses as not_found so retries are idempotent. "
    + USES_CREDITS
    + " Supports sample_rows (e.g. 1) to test a single row before enriching the full list.",
    EnrichProspectListParams,
)

register(
    "EnrichProspectList",
    _SCHEMA,
    enrich_prospect_list,
    needs=None,
    spends_credits=True,
    namespace="atlas",
    step=("fill", "in emails via waterfall"),
    status="prospecting",
    effects=Effects(makes_card=True, acts=True),
    from_others=True,
)
