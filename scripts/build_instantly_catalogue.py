"""Builds atlas/integrations/catalogues/instantly.json from Instantly's published OpenAPI
description of its API v2: the methods `SearchInstantlyMethods` and `RunInstantlyMethod` offer
(old Atlas's 66, each checked against the published paths), and every method Atlas refuses by
name (`atlas.integrations.instantly_catalogue.refusal`), with whether each only reads.

Run by hand when Instantly's API changes (`uv run python scripts/build_instantly_catalogue.py`),
and commit the result: Atlas never fetches it at runtime.
"""

import re

from catalogue_steps import (
    CATALOGUES,
    Json,
    about_text,
    fetched_json,
    field,
    parameter,
    short,
    write_catalogue,
)

from atlas.integrations.instantly_catalogue import refusal

SOURCE = "https://api.instantly.ai/openapi/api_v2.json"
OUT = CATALOGUES / "instantly.json"
PREFIX = "/api/v2"

# The methods Atlas offers, as old Atlas chose them (packages/tools/src/instantly_catalog.ts,
# 2026-09-28): every read a rep can use and the changes a campaign needs. Paths under API v2;
# a path parameter's name doesn't matter.
OFFERED: list[tuple[str, str]] = [
    ("GET", "/campaigns"),
    ("GET", "/campaigns/{id}"),
    ("GET", "/campaigns/search-by-contact"),
    ("POST", "/campaigns"),
    ("PATCH", "/campaigns/{id}"),
    ("POST", "/campaigns/{id}/activate"),
    ("POST", "/campaigns/{id}/pause"),
    ("GET", "/campaigns/analytics"),
    ("GET", "/campaigns/analytics/daily"),
    ("POST", "/leads/list"),
    ("GET", "/leads/{id}"),
    ("POST", "/leads"),
    ("PATCH", "/leads/{id}"),
    ("POST", "/leads/add"),
    ("POST", "/leads/move"),
    ("GET", "/lead-lists"),
    ("POST", "/lead-lists"),
    ("PATCH", "/lead-lists/{id}"),
    ("GET", "/lead-lists/{id}/verification-stats"),
    ("GET", "/emails"),
    ("GET", "/emails/{id}"),
    ("GET", "/emails/unread/count"),
    ("POST", "/emails/reply"),
    ("GET", "/accounts"),
    ("GET", "/accounts/{id}"),
    ("POST", "/accounts/warmup-analytics"),
    ("POST", "/accounts/warmup/enable"),
    ("POST", "/accounts/warmup/disable"),
    ("POST", "/email-verification"),
    ("GET", "/email-verification/{email}"),
    ("GET", "/campaigns/analytics/overview"),
    ("GET", "/campaigns/analytics/steps"),
    ("GET", "/campaigns/{id}/sending-status"),
    ("POST", "/campaigns/{id}/export"),
    ("GET", "/subsequences"),
    ("GET", "/subsequences/{id}"),
    ("GET", "/subsequences/analytics"),
    ("GET", "/subsequences/{id}/analytics/steps"),
    ("GET", "/subsequences/{id}/sending-status"),
    ("POST", "/subsequences/{id}/pause"),
    ("GET", "/lead-labels"),
    ("POST", "/lead-labels"),
    ("PATCH", "/lead-labels/{id}"),
    ("GET", "/block-lists-entries"),
    ("POST", "/block-lists-entries/bulk-create"),
    ("PATCH", "/emails/{id}"),
    ("POST", "/emails/threads/{thread_id}/mark-as-read"),
    ("GET", "/accounts/analytics/daily"),
    ("GET", "/account-campaign-mappings/{email}"),
    ("POST", "/supersearch-enrichment/count-leads-from-supersearch"),
    ("POST", "/supersearch-enrichment/preview-leads-from-supersearch"),
    ("GET", "/supersearch-enrichment/saved-searches"),
    ("GET", "/supersearch-enrichment/saved-searches/{id}"),
    ("GET", "/inbox-placement-tests"),
    ("GET", "/inbox-placement-analytics"),
    ("POST", "/inbox-placement-analytics/stats-by-test-id"),
    ("POST", "/inbox-placement-analytics/stats-by-date"),
    ("POST", "/inbox-placement-analytics/deliverability-insights"),
    ("GET", "/inbox-placement-reports"),
    ("GET", "/custom-tags"),
    ("GET", "/custom-tag-mappings"),
    ("POST", "/custom-tags"),
    ("POST", "/custom-tags/toggle-resource"),
    ("GET", "/background-jobs/{id}"),
    ("GET", "/workspaces/current"),
    ("GET", "/audit-logs"),
]
_ABOUT, _FIELD = 300, 100
_METHODS = ("get", "post", "patch", "put", "delete")
# The scopes a method needs, as its description lists them: `campaigns:read`, `all:update`.
_SCOPE = re.compile(r"`([a-z_]+):([a-z_]+)`")
# Words a rep would use for what a method does, which its summary doesn't say.
HINTS: dict[str, str] = {
    "listAccount": "sending accounts mailboxes inboxes email accounts",
    "getCampaignAnalytics": "how is a campaign doing numbers stats sent opened replied bounced",
    "getDailyCampaignAnalytics": "per day by day numbers",
    "listEmail": "replies unibox inbox received emails conversation",
    "countUnreadEmails": "unread replies how many",
    "listLeads": "leads in a campaign or list people prospects contacts",
    "listBlockListEntry": "blocked domains addresses do not contact blocklist",
    "getWarmupAnalytics": "warm-up health deliverability",
    "getCampaignSendingStatus": "why isn't it sending",
    "searchByContact": "which campaigns is a person in by lead email",
    "listCampaignSubsequence": "follow-up subsequences of a campaign",
}


def main() -> None:
    document = fetched_json(SOURCE)
    schemas: Json = document.get("components", {}).get("schemas", {})
    offered = {(method, _shape(path)) for method, path in OFFERED}
    found: set[tuple[str, str]] = set()
    operations: list[Json] = []
    for full_path, item in document["paths"].items():
        path = str(full_path).removeprefix(PREFIX)
        for method in _METHODS:
            operation = item.get(method)
            if not operation or "operationId" not in operation:
                continue
            http_method, reads = method.upper(), _reads(method, operation)
            key = (http_method, _shape(path))
            if key not in offered and refusal(http_method, path, reads=reads) is None:
                continue
            found.add(key)
            operations.append(_operation(path, http_method, operation, reads, schemas))
    missing = sorted(offered - found)
    if missing:
        raise SystemExit(f"Instantly no longer publishes: {missing}")
    operations.sort(key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": SOURCE, "operations": operations})
    reading = sum(entry["reads"] for entry in operations)
    print(f"wrote {len(operations)} Instantly methods ({reading} read) to {OUT}")


def _shape(path: str) -> str:
    """The path with each parameter's name left out: /accounts/{id} is /accounts/{email}."""
    return re.sub(r"\{[^}]+\}", "{}", path)


def _reads(method: str, operation: Json) -> bool:
    """Whether the method only reads: a scope it accepts is a read scope (a POST such as
    /leads/list can be); without scopes, a GET."""
    scopes = _SCOPE.findall(str(operation.get("description", "")))
    return any(kind == "read" for _, kind in scopes) if scopes else method == "get"


def _operation(path: str, http_method: str, operation: Json, reads: bool, schemas: Json) -> Json:
    parameters: Json = {}
    for given in operation.get("parameters", []):
        if "name" not in given or given.get("in") not in ("path", "query"):
            continue
        kind = given.get("schema", {}).get("type", "string")
        parameters[given["name"]] = parameter(
            given["in"],
            kind if isinstance(kind, str) else "string",
            short(given.get("description", ""), _FIELD),
            required=bool(given.get("required")),
        )
    tags = operation.get("tags") or [""]
    entry: Json = {
        "id": str(operation["operationId"]),
        "method": http_method,
        "path": path,
        "family": str(tags[0]),
        "about": _about(operation),
        "parameters": parameters,
        "reads": reads,
    }
    body = _body(operation, schemas)
    if body:
        entry["body"] = body
    if entry["id"] in HINTS:
        entry["hints"] = HINTS[entry["id"]]
    return entry


def _about(operation: Json) -> str:
    """The summary, then the description's first paragraph that isn't about scopes or limits."""
    summary, description = str(operation.get("summary", "")), operation.get("description", "")
    return about_text(summary, description, skip=("Requires", "**Rate Limit"), limit=_ABOUT)


def _body(operation: Json, schemas: Json) -> Json:
    """One level of the request body: each field's type and what it is."""
    content = operation.get("requestBody", {}).get("content", {}).get("application/json", {})
    schema: Json = content.get("schema", {})
    if "$ref" in schema:
        schema = schemas.get(str(schema["$ref"]).rsplit("/", 1)[-1], {})
    fields: Json = {}
    for name, described in list(schema.get("properties", {}).items())[:40]:
        kind = described.get("type") or "object"
        if not isinstance(kind, str):
            kind = next((k for k in kind if k != "null"), "object")
        fields[name] = field(kind, short(described.get("description", ""), _FIELD))
    return fields


if __name__ == "__main__":
    main()
