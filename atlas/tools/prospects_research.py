"""`RunClayResearch`: researching each company on a prospect list in Clay against the user's
question, with the research function the user built there
(docs/adr/2026-10-09-proposing-never-blocks-a-run.md)."""

import json
from typing import Annotated, Any, cast

import httpx
from pydantic import BaseModel, Field

from atlas.approvals import approvals, cost_cards
from atlas.approvals.cost_cards import credits
from atlas.approvals.spent import dropped_first
from atlas.connections.clay_research import Balance, balance, companies
from atlas.connections.reach import NotConnected, Reach
from atlas.integrations.clay import CREDITS_PER_COMPANY, FUNCTION_ID
from atlas.integrations.errors import ProviderError
from atlas.store.prospects import ProspectList, drop_left_out, find_list, rows_to_research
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
    schema_from_model,
    tool_error,
    within_scope,
)


async def prospects_research(args: JsonObject, context: ToolContext) -> str:
    resolved = _research_request(args, context)
    if isinstance(resolved, str):
        return resolved
    listed, question, chosen = resolved
    left_out = len(drop_left_out(context.database, listed.id))
    dropped = f" {dropped_first(left_out)}" if left_out else ""
    rows = rows_to_research(context.database, listed.id, question, rows=chosen)
    found, nameless = companies(rows)
    unnamed = (
        f" {nameless:,} of its rows name no company, so they can't be researched."
        if nameless
        else ""
    )
    if not found:
        return _answer(
            {"list_id": listed.id, "list": listed.name},
            f"No kept row on “{listed.name}”{' among those chosen' if chosen else ''} is"
            f" waiting for an answer to that question, so there's nothing to research.{unnamed}"
            f"{dropped}",
        )
    try:
        reach = reach_from(context, text(args, "account"), "clay")
    except NotConnected as error:
        return tool_error(str(error))
    scoped = await within_scope("RunClayResearch", {**args, "account": reach.account}, context)
    if isinstance(scoped, str):
        return tool_error(scoped)
    context = scoped
    credits_each = _credits_each(reach)
    left, refused = await _balance(reach)
    if left is not None and left.credits < credits_each:
        return _answer(
            {"list_id": listed.id, "list": listed.name, "balance": left.credits},
            "Clay says the user has no credits left for research, so no card was proposed: the"
            " user can buy more in Clay.",
        )
    wanted = count(args, "count", len(found), at_most=len(found))
    payload: JsonObject = {
        "app": "Clay",
        "action": f"Research each company: “{question}”",
        "work": "clay.research",
        "list_id": listed.id,
        "prospect_list": listed.name,
        "question": question,
        "function_id": reach.connection.settings.get(FUNCTION_ID, ""),
        "rows": chosen,
        "count": wanted,
        "most": len(found),
        "unit": "companies",
        "credits_each": credits_each,
        "estimated_credits": wanted * credits_each,
        "balance": None if left is None else left.credits,
        "actions": None if left is None else left.actions,
        "left_out": left_out,
    }
    if refused:
        payload["balance_problem"] = "Clay didn't share your balance."
    card = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        reach=reach,
        kind="credits.spend",
        payload=payload,
        summary=f"Research “{listed.name}” in Clay",
        now=context.clock().timestamp(),
        account=reach.connection.name,
    )
    covered = sum(len(company.rows) for company in found[:wanted])
    has = refused or (
        "Clay didn't say how many the user has"
        if left is None
        else f"the user has {credits(left.credits)}"
    )
    said = (
        f"Proposed: researching {_companies(wanted)} ({covered:,} rows) on “{listed.name}” in"
        f" Clay (about {credits(wanted * credits_each)} credits; {has}) is waiting for the user's"
        " approval in Atlas. Nothing was sent to Clay and no credits have been spent."
    )
    result: dict[str, Any] = {"approval_id": card.id, "list_id": listed.id}
    if warnings := cost_cards.warnings(payload):
        result["warnings"] = warnings
    return proposes(ProposedCard(card.id), _answer(result, said + unnamed + dropped))


def _credits_each(reach: Reach) -> float:
    try:
        given = float(reach.connection.settings.get(CREDITS_PER_COMPANY, "1"))
    except ValueError:
        return 1.0
    return given if given > 0 else 1.0


async def _balance(reach: Reach) -> tuple[Balance | None, str]:
    try:
        return await balance(reach), ""
    except ProviderError as error:
        if error.kind == "not_allowed":
            return None, f"Clay didn't share the user's balance ({error})"
        return None, ""
    except httpx.HTTPError:
        return None, ""


def _companies(n: int) -> str:
    return "1 company" if n == 1 else f"{n:,} companies"


def _research_request(
    args: JsonObject, context: ToolContext
) -> tuple[ProspectList, str, list[int]] | str:
    named, question = text(args, "list"), text(args, "question")
    if named is None:
        return tool_error("Say which list: its id or name.")
    if question is None:
        return tool_error("Say what to find out about each company, as a question.")
    listed = find_list(context.database, named)
    if listed is None:
        return tool_error(no_list_named(context, named))
    chosen = _parse_rows(args.get("rows"))
    if isinstance(chosen, str):
        return tool_error(chosen)
    return listed, question, chosen


def _parse_rows(raw: object) -> list[int] | str:
    if raw is None:
        return []
    if not isinstance(raw, list):
        return "Choose nonempty positive row numbers, or omit rows for every kept row."
    items = cast(list[object], raw)
    if not items or any(type(row) is not int or row <= 0 for row in items):
        return "Choose nonempty positive row numbers, or omit rows for every kept row."
    return cast(list[int], items)


def _answer(result: dict[str, Any], message: str) -> str:
    return json.dumps({**result, "message": message}, ensure_ascii=False)


class RunClayResearchParams(BaseModel):
    prospect_list: str = Field(alias="list", description="Required. The list's id or name.")
    question: str = Field(
        description="Required. What to find out about each company, as a question"
        " Clay can answer Yes, No or Unclear.",
    )
    rows: list[Annotated[int, Field(ge=1)]] | None = Field(
        default=None,
        min_length=1,
        description="Optional. Only these rows, by number; default every kept row.",
    )
    count: int | None = Field(
        default=None,
        description="Optional. How many companies, the first that many; default all of them.",
    )
    account: str | None = Field(
        default=None,
        description="Optional. The Clay workspace, when the user connected several.",
    )


_RESEARCH: JsonObject = schema_from_model(
    "Research kept prospect companies with the selected account's configured Clay "
    "function, with the user's Clay credits. Load using-clay; a connection alone exposes no "
    "arbitrary function. "
    + USES_CREDITS
    + " Explicitly requested Stacked research runs directly after runtime scope verification; "
    "otherwise the exact card remains pending. Retain asynchronous job identity, evidence "
    "and partial results. No Atlas dollar quote applies; an email result alone is not "
    "verification. Not for one company the user asks about (web research does that). "
    "Returns how many companies were researched, each row's answer (Yes, No or Unclear, why "
    "and its source) kept on the list, or the card waiting for the user's yes.",
    RunClayResearchParams,
)

register(
    "RunClayResearch",
    _RESEARCH,
    prospects_research,
    needs=Account("clay"),
    spends_credits=True,
    namespace="atlas",
    step=("research", "prospects"),
    status="prospecting",
    effects=Effects(makes_card=True, acts=True),
    row=("Research people", "spends"),
    from_others=True,
)
