"""`EnrichProspectList`: multi-provider email waterfall across connected people-finder apps, on a
`credits.spend` card (`work: "prospects.waterfall"`)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Annotated, Any, cast

from pydantic import BaseModel, Field

from atlas.approvals import approvals, cost_cards
from atlas.approvals.cost_cards import credits
from atlas.approvals.spent import dropped_first
from atlas.connections.prospect_waterfall import (
    CREDITS_PER_EMAIL,
    DEFAULT_ORDER,
    WaterfallStep,
    plan_waterfall,
    provider_balance,
)
from atlas.store.prospects import ProspectList, drop_left_out, find_list, rows_without_email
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


@dataclass(frozen=True)
class _WaterfallPlan:
    listed: ProspectList
    chosen: list[int]
    steps: list[WaterfallStep]
    left_out: int
    waiting: int


def _prepare_waterfall(args: JsonObject, context: ToolContext) -> _WaterfallPlan | str:
    named = text(args, "list")
    if named is None:
        return "Say which list: its id or name."
    listed = find_list(context.database, named)
    if listed is None:
        return no_list_named(context, named)
    chosen = _selected_rows(args)
    if chosen is None:
        return "Choose nonempty positive row numbers, or omit rows for every kept row."
    left_out = len(drop_left_out(context.database, listed.id))
    waiting = len(rows_without_email(context.database, listed.id, rows=chosen))
    steps, missing = plan_waterfall(using(context), preferred=_preferred_providers(args))
    if missing:
        return (
            f"Provider(s) not connected or unsupported for email waterfall: {', '.join(missing)}."
            f" Supported providers: {', '.join(DEFAULT_ORDER)}."
        )
    if waiting and not steps:
        return (
            "No email-finder provider is connected. Ask the user to connect one or more of"
            f" {', '.join(DEFAULT_ORDER)} on the Connectors page."
        )
    return _WaterfallPlan(listed, chosen, steps, left_out, waiting)


async def _combined_balance(steps: list[WaterfallStep]) -> float | None:
    balances = [await provider_balance(step) for step in steps]
    if balances and all(b is not None for b in balances):
        return sum(b for b in balances if b is not None)
    return None


def _propose_waterfall_card(
    plan: _WaterfallPlan,
    args: JsonObject,
    context: ToolContext,
    combined_balance: float | None,
) -> str:
    wanted = count(args, "count", plan.waiting, at_most=plan.waiting)
    sample_rows = _sample_rows(args)
    if sample_rows is not None:
        wanted = min(wanted, sample_rows, plan.waiting)
    primary = plan.steps[0]
    chain_label = " → ".join(step.name for step in plan.steps)
    action_label = (
        f"Get work emails ({wanted}-row test run)" if sample_rows is not None else "Get work emails"
    )
    payload: JsonObject = {
        "app": chain_label,
        "action": action_label,
        "work": "prospects.waterfall",
        "list_id": plan.listed.id,
        "prospect_list": plan.listed.name,
        "rows": plan.chosen,
        "count": wanted,
        "most": plan.waiting,
        "unit": "people",
        "credits_each": CREDITS_PER_EMAIL,
        "estimated_credits": wanted * CREDITS_PER_EMAIL,
        "balance": combined_balance,
        "left_out": plan.left_out,
        "providers": [
            {
                "provider": step.provider_id,
                "name": step.name,
                "connection_id": step.reach.connection.id,
            }
            for step in plan.steps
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
        summary=f"Enrich emails ({chain_label}) for “{plan.listed.name}”",
        now=context.clock().timestamp(),
        account=primary.reach.account or primary.name,
    )
    dropped = f" {dropped_first(plan.left_out)}" if plan.left_out else ""
    has = (
        "one or more providers didn't report a credit balance"
        if combined_balance is None
        else f"the user has {credits(combined_balance)} combined credits"
    )
    est = wanted * CREDITS_PER_EMAIL
    people_word = "person" if wanted == 1 else "people"
    credit_word = "credit" if est == 1 else "credits"
    said = (
        f"Proposed: enriching {wanted:,} {people_word} on “{plan.listed.name}” via {chain_label}"
        f" (up to {credits(est)} {credit_word}; {has}) is waiting for the user's approval in Atlas."
        f" No credits have been spent.{dropped}"
    )
    result: dict[str, Any] = {
        "approval_id": card.id,
        "list_id": plan.listed.id,
        "providers": [step.provider_id for step in plan.steps],
    }
    if warnings := cost_cards.warnings(payload):
        result["warnings"] = warnings
    return proposes(ProposedCard(card.id), _answer(result, said))


async def enrich_prospect_list(args: JsonObject, context: ToolContext) -> str:
    plan = _prepare_waterfall(args, context)
    if isinstance(plan, str):
        return tool_error(plan)
    if not plan.waiting:
        dropped = f" {dropped_first(plan.left_out)}" if plan.left_out else ""
        return _answer(
            {"list_id": plan.listed.id, "list": plan.listed.name},
            f"Every kept row on “{plan.listed.name}” has an email or was looked up already, so"
            f" there's nothing to spend credits on.{dropped}",
        )
    primary = plan.steps[0]
    scoped = await within_scope(
        "EnrichProspectList",
        {**args, "account": primary.reach.account or primary.name},
        context,
    )
    if isinstance(scoped, str):
        return tool_error(scoped)
    combined_balance = await _combined_balance(plan.steps)
    if combined_balance is not None and combined_balance < CREDITS_PER_EMAIL:
        return _answer(
            {"list_id": plan.listed.id, "list": plan.listed.name, "balance": combined_balance},
            "The connected email-finder providers report no credits left, so no card was proposed.",
        )
    return _propose_waterfall_card(plan, args, scoped, combined_balance)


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
