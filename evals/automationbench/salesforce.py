"""Salesforce between Atlas and AutomationBench: AutomationBench simulates REST API v61.0 where
Atlas speaks v67.0, has no queryAll, and refuses with `{"error": words}` and status 200, so calls
are moved to v61.0, refusals become Salesforce's error lists, and the organization and its stages,
which a real org always has, are answered here. Batch requests are run step by step
(`salesforce_batches.py`)."""

import re
from typing import Any

import httpx

from evals.automationbench.calls import (
    Fetch,
    Json,
    answer,
    asked_as_sent,
    json_object,
    json_objects,
    one_call,
    parsed,
)
from evals.automationbench.salesforce_batches import is_batch, run_batch
from evals.automationbench.world import Asked

_VERSION = re.compile(r"/services/data/v\d+\.\d+/")
_FROM = re.compile(r"\bFROM\s+(\w+)", re.IGNORECASE)
_CODE = re.compile(r"^([A-Z_]{3,}):\s*")

# A new org's opportunity stages, in order: (API name, probability, closed, won).
_STAGES = [
    ("Prospecting", 10, False, False),
    ("Qualification", 10, False, False),
    ("Needs Analysis", 20, False, False),
    ("Value Proposition", 50, False, False),
    ("Id. Decision Makers", 60, False, False),
    ("Perception Analysis", 70, False, False),
    ("Proposal/Price Quote", 75, False, False),
    ("Negotiation/Review", 90, False, False),
    ("Closed Won", 100, True, True),
    ("Closed Lost", 0, True, False),
]


class Salesforce:
    def owns(self, request: httpx.Request) -> bool:
        host = request.url.host
        return host.endswith(".salesforce.com") and host != "login.salesforce.com"

    def answer_here(self, request: httpx.Request) -> httpx.Response | None:
        object = _object_of(request.url.params.get("q", ""))
        if object == "organization":
            return _records(request, [{"attributes": {"type": "Organization"}, "Name": "Bench"}])
        if object == "opportunitystage":
            return _records(
                request,
                [
                    {
                        "attributes": {"type": "OpportunityStage"},
                        "ApiName": name,
                        "MasterLabel": name,
                        "DefaultProbability": probability,
                        "IsClosed": closed,
                        "IsWon": won,
                        "IsActive": True,
                        "SortOrder": order,
                    }
                    for order, (name, probability, closed, won) in enumerate(_STAGES, 1)
                ],
            )
        return None

    def asked(self, request: httpx.Request) -> Asked:
        sent = asked_as_sent(request)
        url = _VERSION.sub("/services/data/v61.0/", sent.url).replace("/queryAll", "/query")
        params = dict(sent.params)
        if isinstance(soql := params.get("q"), str):
            params["q"] = soql.replace("SystemModstamp", "LastModifiedDate")
        return Asked(sent.method, url, params, sent.body)

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        if is_batch(request):
            return await run_batch(self, request, fetch)
        return await one_call(self, request, fetch)

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        found = json_object(parsed(text))
        if found is None:
            return answer(request, 200, parsed(text))
        if isinstance(error := found.get("error"), str):
            return _refusal(request, error)
        if "records" in found:
            records = json_objects(found["records"])
            object = _FROM.search(request.url.params.get("q", ""))
            kind = object.group(1) if object else ""
            body: Json = {
                "totalSize": found.get("totalSize", len(records)),
                "done": True,
                "records": [_record(record, kind) for record in records],
            }
            return answer(request, 200, body)
        if request.method == "PATCH" and not found:
            return answer(request, 204)
        if request.method == "POST" and "id" in found:
            return answer(request, 201, {"id": found["id"], "success": True, "errors": []})
        return answer(request, 200, found)


def _object_of(soql: str) -> str:
    found = _FROM.search(soql)
    return found.group(1).lower() if found else ""


def _record(record: Json, kind: str) -> Json:
    stamp = record.get("LastModifiedDate")
    with_stamp = {"SystemModstamp": stamp, **record} if stamp else record
    id = record.get("Id")
    attributes: Json = {"type": kind}
    if id:
        attributes["url"] = f"/services/data/v67.0/sobjects/{kind}/{id}"
    return {"attributes": attributes, **with_stamp}


def _records(request: httpx.Request, records: list[Json]) -> httpx.Response:
    return answer(request, 200, {"totalSize": len(records), "done": True, "records": records})


def _refusal(request: httpx.Request, words: str) -> httpx.Response:
    """AutomationBench's refusal as Salesforce's: a list of {errorCode, message}."""
    code = _CODE.match(words)
    missing = "not found" in words.lower()
    error_code = code.group(1) if code else ("NOT_FOUND" if missing else "INVALID_FIELD")
    message = _CODE.sub("", words)
    body: list[dict[str, Any]] = [{"errorCode": error_code, "message": message}]
    return answer(request, 404 if missing else 400, body)
