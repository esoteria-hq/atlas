"""Make native lists from complete data answers and fence known excluded people before lookups."""

from dataclasses import replace
from typing import Any

from atlas.integrations.blitz_search import companies_of, people_of
from atlas.store import atlas_lookup_exclusions, prospects
from atlas.store.company_lists import make_company_list
from atlas.tools.atlas_data_rows import listed_company, prospects_of
from atlas.tools.registry import ToolContext

type Body = dict[str, Any]


def excluded(args: Body, context: ToolContext) -> bool:
    """Recheck known identities immediately before provider dispatch, including after rate waits."""
    return atlas_lookup_exclusions.excluded(
        context.database,
        email=str(args.get("email", "")),
        linkedin=str(args.get("person_linkedin_url", "")),
        phone=str(args.get("phone", "")),
    )


def retain(kind: str, raw: Body | list[Body], args: Body, context: ToolContext) -> Body:
    """Keep people and company answers as native lists for ordinary campaign tools."""
    if not isinstance(raw, dict):
        return {}
    if kind in {"people", "waterfall", "person"}:
        return _people(kind, raw, args, context)
    if kind in {"companies", "company_matches", "company"}:
        return _companies(kind, raw, context)
    return {}


def _people(kind: str, raw: Body, args: Body, context: ToolContext) -> Body:
    rows: list[Body] = raw.get("results", [])
    if kind == "waterfall":
        rows = [row["person"] for row in rows if "person" in row]
    elif kind == "person":
        rows = [raw["person"]] if raw.get("found") else []
    found = people_of({"results": rows})
    if not found:
        return {}
    people = prospects_of(found)
    if kind == "person":
        email, phone = str(args.get("email", "")), str(args.get("phone", ""))
        people = [
            replace(
                row,
                email=email,
                phone=phone,
                email_status="from_atlas_data_partner" if email else "",
                phone_status="from_atlas_data_partner" if phone else "",
            )
            for row in people
        ]
    listed = prospects.make_list(
        context.database,
        name="Atlas people",
        ask=context.run_state.task.instruction if context.run_state.task else "",
        source="blitz",
        search={"from_call": context.run_state.tool_call_id},
        people=people,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        now=context.clock().timestamp(),
    )
    return {"prospect_list_id": listed.list.id, "left_out": listed.left_out}


def _companies(kind: str, raw: Body, context: ToolContext) -> Body:
    rows: list[Body] = raw.get("results", [])
    if kind == "company_matches":
        rows = [row["company"] for row in rows if "company" in row]
    elif kind == "company":
        rows = [raw["company"]] if raw.get("found") else []
    found = companies_of({"results": rows})
    if not found:
        return {}
    listed = make_company_list(
        context.database,
        name="Atlas companies",
        ask=context.run_state.task.instruction if context.run_state.task else "",
        search={"from_call": context.run_state.tool_call_id},
        companies=[listed_company(each) for each in found],
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        now=context.clock().timestamp(),
    )
    return {"company_list_id": listed.id}
