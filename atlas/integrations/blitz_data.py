"""Validate full Blitz results and metering before billing; remove shared account usage."""

from dataclasses import dataclass
from typing import cast

from atlas.integrations.blitz import Blitz, BlitzError
from atlas.integrations.blitz_catalogue import Body, Operation


@dataclass(frozen=True)
class Answer:
    arguments: Body
    data: Body | list[Body]
    found: int
    records: int
    request_id: str | None


async def ask(blitz: Blitz, operation: Operation, args: Body, most: int) -> Answer:
    """One paid page or lookup, with confirmed usage no greater than its reserved maximum.

    A malformed response is uncertain, never billable; its claim reserves possible supplier
    usage. Empty pages retain their cursor, so callers can continue inside the paid quote.
    """
    body = {**args, "max_results": most} if operation.paged else args
    raw = await blitz.data(operation.name, body)
    if not isinstance(raw, dict):
        raise _invalid()
    usage = raw.get("fair_usage")
    if not isinstance(usage, dict):
        raise _invalid()
    usage = cast(Body, usage)
    records = usage.get("records_used")
    if isinstance(records, bool) or not isinstance(records, int) or records < 0:
        raise _invalid()
    try:
        found = _found(operation, raw)
        if records > most or found > most or (not found and records):
            raise _invalid()
    except BlitzError as error:
        error.records = records
        raise
    reference = usage.get("request_id")
    data = {key: value for key, value in raw.items() if key != "fair_usage"}
    data["fair_usage"] = {"records_used": records, "request_id": reference}
    return Answer(body, data, found, records, reference if isinstance(reference, str) else None)


def _found(operation: Operation, raw: Body) -> int:
    if operation.paged:
        results = raw.get("results")
        if not isinstance(results, list) or not all(
            isinstance(row, dict) for row in cast(list[object], results)
        ):
            raise _invalid()
        return len(cast(list[object], results))
    if not isinstance(raw.get("found"), bool):
        raise _invalid()
    if not raw["found"]:
        return 0
    field = {
        "company_linkedin": "company_linkedin_url",
        "company_domain": "email_domain",
    }.get(operation.result, operation.result)
    value = raw.get(field)
    if operation.result == "distribution":
        valid = isinstance(value, list) and all(
            isinstance(row, dict) for row in cast(list[object], value)
        )
    elif operation.result in {"person", "company"}:
        valid = isinstance(value, dict) and bool(cast(Body, value))
    else:
        valid = isinstance(value, str) and bool(value.strip())
    if not valid:
        raise _invalid()
    return 1


def _invalid() -> BlitzError:
    return BlitzError(
        "Atlas's data partner returned an incomplete or unmetered answer; nothing was charged.",
        unknown=True,
    )
