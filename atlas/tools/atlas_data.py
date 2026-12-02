"""Discoverable full data operations, quote-gated at execution, with retained complete results."""

import json
from functools import partial
from typing import cast

from atlas import config
from atlas.approvals import blitz_share
from atlas.integrations.blitz import Blitz, lookups_configured
from atlas.integrations.blitz_catalogue import OPERATIONS, Operation
from atlas.integrations.blitz_data import Answer, ask
from atlas.store import atlas_data_results
from atlas.store.atlas_balance import NotCovered
from atlas.store.db import transaction
from atlas.tools import atlas_data_lists
from atlas.tools.atlas_lookup_gate import LookupNotAsked, asked, charged, free_asked, gate
from atlas.tools.discovery import schema_problem
from atlas.tools.registry import JsonObject, StatusKind, ToolContext, Words, register, tool_error


async def execute(operation: Operation, args: JsonObject, context: ToolContext) -> str:
    """One validated operation; paid calls use the exact quote line, free utilities never spend."""
    try:
        operation.validate(args)
        if operation.step is None:
            answer = await _free(operation, args, context)
            if isinstance(answer, str):
                return tool_error(answer)
            return _saved(operation, args, answer, context, cost=0)
        passed = gate(context, operation.step, doing=operation.description[:100], things="records")
        if isinstance(passed, str):
            return tool_error(passed)
        lookups, quote = passed
        most = int(args.get("max_results", 10)) if operation.paged else 1

        async def dispatch(room: int) -> Answer:
            if atlas_data_lists.excluded(args, context):
                raise LookupNotAsked(
                    "This person is left out, so nothing was looked up or charged."
                )
            return await ask(lookups, operation, args, room)

        try:
            result = await asked(context, quote, most, dispatch)
        except LookupNotAsked as excluded:
            return tool_error(str(excluded))
        if isinstance(result, str):
            return tool_error(result)
        claim, paid_answer = result
        with transaction(context.database):
            try:
                cost = charged(
                    context,
                    claim,
                    found=paid_answer.found,
                    records=paid_answer.records,
                    reference=paid_answer.request_id,
                )
            except NotCovered as error:
                return tool_error(str(error))
            return _saved(operation, paid_answer.arguments, paid_answer.data, context, cost=cost)
    except (ValueError, NotCovered) as error:
        return tool_error(str(error))


async def _free(
    operation: Operation, args: JsonObject, context: ToolContext
) -> JsonObject | list[JsonObject] | str:
    lookups = context.blitz
    if not isinstance(lookups, Blitz):
        return "Atlas's own lookups aren't available."
    result = await free_asked(context, partial(lookups.data, operation.name, args))
    if isinstance(result, str):
        return result
    if operation.result != "status":
        return result
    if not isinstance(result, dict) or not isinstance(result.get("valid"), bool):
        return "Atlas's data partner returned an incomplete service status."
    share = config.blitz_share()
    assert share is not None
    now = context.clock().timestamp()
    return {
        "valid": result["valid"],
        "records_a_month": share.records_a_month,
        "records_used": blitz_share.used(context.database, now),
        "records_available": blitz_share.left_to_ask(context.database, share, now),
        "requests_a_second": share.requests_a_second,
        "starts_again": blitz_share.starts_again(now),
        "allowed_apis": result.get("allowed_apis", []),
    }


def _saved(
    operation: Operation,
    args: JsonObject,
    raw: JsonObject | list[JsonObject],
    context: ToolContext,
    *,
    cost: int,
) -> str:
    if isinstance(raw, dict) and "fair_usage" in raw:
        usage = cast(JsonObject, raw["fair_usage"])
        raw = {
            **raw,
            "fair_usage": {k: usage[k] for k in ("records_used", "request_id") if k in usage},
        }
    identity = atlas_data_results.save(
        context.database,
        session_id=context.session_id,
        tool=operation.name,
        arguments=args,
        result=raw,
        now=context.clock().timestamp(),
    )
    native = atlas_data_lists.retain(operation.result, raw, args, context)
    content = json.dumps(raw, ensure_ascii=False)
    return json.dumps(
        {
            "result_id": identity,
            **native,
            "charged_micro_usd": cost,
            "data": raw if len(content) <= 12000 else None,
            "preview": content[:12000] if len(content) > 12000 else None,
            "cursor": raw.get("cursor") if isinstance(raw, dict) else None,
            "message": "Retained the complete answer. Read more with ReadPartnerResult;"
            " this operation reads one page only. Reuse the result rather than paying again.",
        },
        ensure_ascii=False,
    )


def read(args: JsonObject, context: ToolContext) -> str:
    problem = schema_problem(_READ["parameters"], args)
    if problem:
        return tool_error(problem)
    try:
        return json.dumps(
            atlas_data_results.read(
                context.database,
                str(args["result_id"]),
                start=int(args.get("start", 0)),
                limit=int(args.get("limit", 12000)),
            ),
            ensure_ascii=False,
        )
    except ValueError as error:
        return tool_error(str(error))


_READ: JsonObject = {
    "description": "Read the whole answer a data partner tool (FindPartner…, GetPartner…,"
    " ReadPartner…, ListPartner…) kept, a page of its JSON text at a time, with no new supplier"
    " call or charge. Not for a new lookup: call the partner tool itself. Returns the result's"
    " tool, arguments and time, a page of its content, its total_characters and the start of the"
    " next page.",
    "parameters": {
        "type": "object",
        "properties": {
            "result_id": {
                "type": "string",
                "description": "Required. The result_id a data partner tool returned.",
            },
            "start": {
                "type": "integer",
                "minimum": 0,
                "description": "Optional. The character to start at, from the last page's"
                " next_start; default 0.",
            },
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20000,
                "description": "Optional. How many characters to read, 1 to 20000; default 12000.",
            },
        },
        "required": ["result_id"],
        "additionalProperties": False,
    },
}


def _schema(operation: Operation) -> JsonObject:
    price = (
        f" Requires the accepted Sales quote's {operation.step} line."
        " Requests are bounded by that line; only confirmed records are charged."
        if operation.step
        else " Free; no paid quote needed."
    )
    return {
        "description": "Atlas data partner: "
        + operation.description
        + price
        + " Not for the user's everyday prospecting, which the paid finders do (FindProspects,"
        " FindProspectCompanies, FindProspectEmails, FindProspectPhones). One page per call;"
        " preserve cursors. Returns result_id (read the whole answer with ReadPartnerResult at no"
        " charge), the data or a preview of it, charged_micro_usd, and the list the people or"
        " companies found were kept as.",
        "parameters": operation.parameters,
    }


# What the step line says of each of the partner's operations (`blitz_catalogue.OPERATIONS`); an
# operation with none fails here, as Atlas starts.
_WORDS: dict[str, Words] = {
    "GetPartnerStatus": ("check", "your data service availability"),
    "FindPartnerDecisionMaker": ("find", "a company's decision maker"),
    "FindPartnerEmployees": ("find", "employees at a company"),
    "FindPartnerPeople": ("find", "matching people"),
    "FindPartnerCompanies": ("find", "matching companies"),
    "FindPartnerHiringCompanies": ("find", "companies that are hiring"),
    "FindPartnerCompaniesByPeople": ("find", "companies with matching employees"),
    "FindPartnerJobs": ("find", "matching job openings"),
    "ListPartnerCompanyJobs": ("find", "a company's job openings"),
    "ReadPartnerPerson": ("read", "a person's professional profile"),
    "GetPartnerWorkEmail": ("find", "a work email"),
    "GetPartnerPhone": ("find", "a direct phone number"),
    "FindPartnerPersonByEmail": ("find", "a person from their email"),
    "FindPartnerPersonByPhone": ("find", "a person from their phone number"),
    "ReadPartnerCompany": ("read", "a company profile"),
    "GetPartnerCompanyLinkedIn": ("find", "a company's LinkedIn page"),
    "GetPartnerCompanyDomain": ("find", "a company's email domain"),
    "GetPartnerEmployeeCountries": ("check", "where a company's employees work"),
    "GetPartnerEmployeeDepartments": ("check", "a company's employee departments"),
}
# The operations that look up one person, which the Status line shows as looking up who that
# is rather than prospecting.
_STATUS: dict[str, StatusKind] = {
    "ReadPartnerPerson": "people",
    "FindPartnerPersonByEmail": "people",
    "FindPartnerPersonByPhone": "people",
}


for _operation in OPERATIONS.values():
    register(
        _operation.name,
        _schema(_operation),
        partial(execute, _operation),
        check_fn=lookups_configured,
        spends_credits=_operation.step is not None,
        namespace="atlas-data",
        step=_WORDS[_operation.name],
        status=_STATUS.get(_operation.name),
    )
register(
    "ReadPartnerResult", _READ, read, namespace="atlas-data", step=("read", "saved data results")
)
