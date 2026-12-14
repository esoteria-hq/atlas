"""HubSpot between Atlas and AutomationBench: Atlas speaks CRM v3/v4 and dated `2026-09`
catalogue paths (including type ids such as `0-3` for deals) with `{id, properties}` records,
while AutomationBench simulates a subset of v3 routes returning flat records and `{"error": ...}`
bodies with status 200."""

import re
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

import httpx
from fastapi.testclient import TestClient

from evals.automationbench.calls import (
    Fetch,
    Json,
    answer,
    asked_as_sent,
    body_of,
    json_object,
    json_objects,
    one_call,
    parsed,
)
from evals.automationbench.world import Asked
from tests.api.rpc import Rpc
from tests.fakes.fake_hubspot import FakeHubSpot, HubSpotUser

API = "https://api.hubapi.com"
BENCH_OWNER_ID = "301"
BENCH_USER_ID = 9001
BENCH_PORTAL_ID = 4512345

# HubSpot's standard object type ids and singular names mapped to AutomationBench's plural names.
_OBJECT_TYPES: dict[str, str] = {
    "0-1": "contacts",
    "0-2": "companies",
    "0-3": "deals",
    "0-5": "tickets",
    "0-27": "tasks",
    "0-46": "notes",
    "0-47": "meetings",
    "0-48": "calls",
    "0-49": "emails",
    "contact": "contacts",
    "company": "companies",
    "deal": "deals",
    "ticket": "tickets",
    "task": "tasks",
    "note": "notes",
    "meeting": "meetings",
    "call": "calls",
    "email": "emails",
    "engagement": "engagements",
}

_LISTABLE = frozenset({"contacts", "companies", "deals", "tickets"})
_ACTIVITIES = frozenset({"notes", "emails", "calls", "meetings", "tasks"})
_ENVELOPE = frozenset({"id", "properties", "createdAt", "updatedAt", "archived", "associations"})
_LOCAL_CONTACT_FILTER_PROPS = frozenset(
    {"lastmodifieddate", "hs_lastmodifieddate", "createdate", "hs_linkedin_url"}
)
_ERROR_CATEGORIES: dict[int, str] = {
    400: "VALIDATION_ERROR",
    401: "INVALID_AUTHENTICATION",
    403: "MISSING_SCOPES",
    404: "OBJECT_NOT_FOUND",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMIT",
}

_DATED_OBJECTS = re.compile(r"^/crm/(?:v[34]/objects|objects/\d{4}-\d{2}(?:-beta)?)/([^/]+)(.*)$")
_DATED_ASSOCIATIONS = re.compile(
    r"^/crm/(?:v[34]/associations|associations/\d{4}-\d{2}(?:-beta)?)/([^/]+)/([^/]+)(.*)$"
)
_DATED_OWNERS = re.compile(r"^/crm/(?:v3/owners|owners/\d{4}-\d{2}(?:-beta)?)(/.*)?$")
_DATED_PIPELINES = re.compile(
    r"^/crm/(?:v3/pipelines|pipelines/\d{4}-\d{2}(?:-beta)?)/([^/]+)(.*)$"
)
_DATED_ACCOUNT = re.compile(r"^/account-info/(?:v3|\d{4}-\d{2}(?:-beta)?)/details/?$")
_ASSOC_PUT = re.compile(
    r"^/crm/v3/objects/([^/]+)/([^/]+)/associations/(?:default/)?([^/]+)/([^/]+)(?:/[^/]+)?$"
)
_ASSOC_GET = re.compile(r"^/crm/v3/objects/([^/]+)/([^/]+)/associations/([^/]+)$")

# Default HubSpot sales and support pipelines, matching AutomationBench's seeded stages.
_DEAL_STAGES: tuple[tuple[str, str, bool, str], ...] = (
    ("appointmentscheduled", "Appointment Scheduled", False, "0.2"),
    ("qualifiedtobuy", "Qualified to Buy", False, "0.4"),
    ("presentationscheduled", "Presentation Scheduled", False, "0.6"),
    ("decisionmakerboughtin", "Decision Maker Bought-In", False, "0.8"),
    ("contractsent", "Contract Sent", False, "0.9"),
    ("closedwon", "Closed Won", True, "1.0"),
    ("closedlost", "Closed Lost", True, "0.0"),
)
_TICKET_STAGES: tuple[tuple[str, str, bool, str], ...] = (
    ("1", "New", False, "OPEN"),
    ("2", "Waiting on contact", False, "OPEN"),
    ("3", "Waiting on us", False, "OPEN"),
    ("4", "Closed", True, "CLOSED"),
)


def connect_hubspot(rpc: Rpc, browser: TestClient, fake: FakeHubSpot, address: str) -> None:
    """Connect HubSpot through Atlas's OAuth callback, matching `_connect_salesforce`."""
    user = HubSpotUser(BENCH_OWNER_ID, BENCH_USER_ID, address, "Bench", "User")
    fake.user(user)
    url: str = rpc.call("connection.start", {"provider": "hubspot"})["url"]
    query = dict(parse_qsl(urlsplit(url).query))
    fake.accept_code("bench-code", user)
    response = browser.get(
        "/oauth/callback", params={"code": "bench-code", "state": query["state"]}
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"HubSpot OAuth callback failed ({response.status_code}): {response.text}"
        )


class HubSpot:
    """Translates Atlas's HubSpot calls to AutomationBench's simulated HubSpot routes."""

    def __init__(
        self,
        user_address: str = "agent@company.example.com",
        *,
        owner_id: str = BENCH_OWNER_ID,
        user_id: int = BENCH_USER_ID,
        portal_id: int = BENCH_PORTAL_ID,
        time_zone: str = "UTC",
    ) -> None:
        self._user = user_address
        self._owner_id = owner_id
        self._user_id = user_id
        self._portal_id = portal_id
        self._time_zone = time_zone

    def owns(self, request: httpx.Request) -> bool:
        return request.url.host == "api.hubapi.com" and not request.url.path.startswith("/oauth/")

    def answer_here(self, request: httpx.Request) -> httpx.Response | None:
        path = _canonical_path(request.url.path)
        if request.method == "GET" and path == "/account-info/v3/details":
            return answer(request, 200, {"portalId": self._portal_id, "timeZone": self._time_zone})
        if request.method == "GET" and path.startswith("/crm/v3/owners"):
            return self._answer_owners(request, path)
        if request.method == "GET" and path.startswith("/crm/v3/pipelines/"):
            return _answer_pipelines(request, path)
        parts = path.strip("/").split("/")
        if parts[:3] == ["crm", "v3", "objects"] and len(parts) >= 4 and parts[3] in _ACTIVITIES:
            if request.method == "GET" and len(parts) == 4:
                return answer(request, 200, {"results": []})
            if request.method == "POST" and parts[4:] == ["search"]:
                return answer(request, 200, {"total": 0, "results": []})
            if request.method == "POST" and parts[4:] == ["batch", "read"]:
                return answer(request, 200, {"status": "COMPLETE", "results": []})
        return None

    def asked(self, request: httpx.Request) -> Asked:
        sent = asked_as_sent(request)
        path = _canonical_path(request.url.path)
        if request.method == "PUT" and (assoc := _ASSOC_PUT.match(path)) is not None:
            path = _deal_association_path(
                assoc.group(1), assoc.group(2), assoc.group(3), assoc.group(4)
            )
        return Asked(sent.method, f"{API}{path}", sent.params, sent.body)

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        path = _canonical_path(request.url.path)
        parts = path.strip("/").split("/")
        if parts[:3] == ["crm", "v4", "associations"] and len(parts) >= 6:
            return await self._answer_v4_associations(request, parts[3], parts[4], parts[5:], fetch)
        if request.method == "GET" and (assoc_get := _ASSOC_GET.match(path)) is not None:
            return await self._get_associations(
                request, assoc_get.group(1), assoc_get.group(2), assoc_get.group(3), fetch
            )
        if parts[:3] == ["crm", "v3", "objects"] and len(parts) >= 4:
            obj = parts[3]
            tail = parts[4:]
            if request.method == "POST" and tail == ["search"] and obj in _LISTABLE:
                return await self._search(request, obj, fetch)
            if request.method == "GET" and len(tail) == 1 and obj in _LISTABLE:
                return await self._get_one(request, obj, tail[0], fetch)
            if request.method == "POST" and tail == ["batch", "read"] and obj in _LISTABLE:
                return await self._batch_read(request, obj, fetch)
            if request.method == "POST" and tail == ["batch", "create"]:
                return await self._batch_create(request, obj, fetch)
            if request.method == "POST" and tail == ["batch", "update"]:
                return await self._batch_update(request, obj, fetch)
            if request.method == "POST" and tail == ["batch", "upsert"]:
                return await self._batch_upsert(request, obj, fetch)
        return await one_call(self, request, fetch)

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        decoded = parsed(text)
        found = json_object(decoded)
        if found is None:
            return answer(request, 200, decoded)
        if (err := _error_from(request, found)) is not None:
            return err
        path = _canonical_path(request.url.path)
        parts = path.strip("/").split("/")
        if not found and (request.method == "DELETE" or path.endswith("/batch/archive")):
            return answer(request, 204)
        if "results" in found:
            body: Json = {"results": [_record(item) for item in json_objects(found["results"])]}
            if "total" in found:
                body = {"total": found["total"], **body}
            if (next_after := _next_after(found)) is not None:
                body["paging"] = {"next": {"after": next_after}}
            return answer(request, 200, body)
        if request.method == "POST" and parts[:3] == ["crm", "v3", "objects"] and len(parts) == 4:
            return answer(request, 201, _record(found))
        if "id" in found:
            return answer(request, 200, _record(found))
        return answer(request, 200, found)

    def _owner_dict(self) -> Json:
        return {
            "id": self._owner_id,
            "email": self._user,
            "firstName": "Bench",
            "lastName": "User",
            "userId": self._user_id,
            "archived": False,
        }

    def _answer_owners(self, request: httpx.Request, path: str) -> httpx.Response:
        owner = self._owner_dict()
        suffix = path.removeprefix("/crm/v3/owners").strip("/")
        if not suffix:
            wanted = request.url.params.get("email", "").strip().lower()
            matched = [owner] if not wanted or wanted == self._user.lower() else []
            return answer(request, 200, {"results": matched})
        if suffix == self._owner_id:
            return answer(request, 200, owner)
        return _hubspot_error(request, 404, f"Owner {suffix} not found.")

    async def _list_all(
        self, request: httpx.Request, obj: str, fetch: Fetch
    ) -> tuple[list[Json] | None, httpx.Response | None]:
        items: list[Json] = []
        after: str | None = None
        seen_cursors: set[str] = set()
        while True:
            params: Json = {"limit": "100"}
            if after is not None:
                params["after"] = after
            text = await fetch(Asked("GET", f"{API}/crm/v3/objects/{obj}", params))
            found = json_object(parsed(text))
            if found is None:
                return items, None
            if (err := _error_from(request, found)) is not None:
                return None, err
            items.extend(json_objects(found.get("results")))
            next_after = _next_after(found)
            if next_after is None or next_after in seen_cursors:
                return items, None
            seen_cursors.add(next_after)
            after = next_after

    async def _search(self, request: httpx.Request, obj: str, fetch: Fetch) -> httpx.Response:
        body = json_object(body_of(request)) or {}
        if obj == "contacts" and not _needs_local_contact_search(body):
            return await one_call(self, request, fetch)
        raw_items, err = await self._list_all(request, obj, fetch)
        if err is not None:
            return err
        records = [_record(item) for item in (raw_items or [])]
        matched = [r for r in records if _matches_search(r, body)]
        matched = _sort_records(matched, body.get("sorts"))
        after = _parse_int(body.get("after"), 0)
        limit = min(_parse_int(body.get("limit"), 10), 200)
        if after < 0 or limit <= 0:
            return _hubspot_error(
                request, 400, f"Invalid pagination parameters (limit={limit}, after={after})."
            )
        page = matched[after : after + limit]
        result: Json = {"total": len(matched), "results": page}
        if after + limit < len(matched):
            result["paging"] = {"next": {"after": str(after + limit)}}
        return answer(request, 200, result)

    async def _get_one(
        self, request: httpx.Request, obj: str, record_id: str, fetch: Fetch
    ) -> httpx.Response:
        id_prop = request.url.params.get("idProperty", "")
        custom_prop = bool(id_prop and id_prop not in {"id", "hs_object_id"})
        if obj == "contacts" and not custom_prop:
            return await one_call(self, request, fetch)
        if obj == "deals" and not custom_prop:
            direct = await one_call(self, request, fetch)
            if direct.status_code != 404 or "no handler for get" not in direct.text.lower():
                return direct
        raw_items, err = await self._list_all(request, obj, fetch)
        if err is not None:
            return err
        key_prop = id_prop if custom_prop else "id"
        for item in raw_items or []:
            wrapped = _record(item)
            if _matches_id(wrapped, record_id, key_prop):
                return answer(request, 200, wrapped)
        return _hubspot_error(request, 404, f"{obj.rstrip('s').title()} {record_id} not found")

    async def _batch_read(self, request: httpx.Request, obj: str, fetch: Fetch) -> httpx.Response:
        body = json_object(body_of(request)) or {}
        inputs = json_objects(body.get("inputs"))
        id_prop = str(body.get("idProperty") or "")
        custom_prop = bool(id_prop and id_prop not in {"id", "hs_object_id"})
        if obj == "contacts" and not custom_prop:
            results: list[Json] = []
            for entry in inputs:
                contact_id = str(entry.get("id") or "")
                if not contact_id:
                    continue
                text = await fetch(Asked("GET", f"{API}/crm/v3/objects/contacts/{contact_id}", {}))
                found = json_object(parsed(text))
                if found is None:
                    continue
                if (err := _error_from(request, found)) is not None:
                    if err.status_code == 404:
                        continue
                    return err
                results.append(_record(found))
            return answer(request, 200, {"status": "COMPLETE", "results": results})
        raw_items, err = await self._list_all(request, obj, fetch)
        if err is not None:
            return err
        wrapped = [_record(item) for item in (raw_items or [])]
        key_prop = id_prop if custom_prop else "id"
        matched: list[Json] = []
        for entry in inputs:
            target = str(entry.get("id") or "")
            if not target:
                continue
            hit = next((r for r in wrapped if _matches_id(r, target, key_prop)), None)
            if hit is not None:
                matched.append(hit)
        return answer(request, 200, {"status": "COMPLETE", "results": matched})

    async def _batch_create(self, request: httpx.Request, obj: str, fetch: Fetch) -> httpx.Response:
        inputs = json_objects((json_object(body_of(request)) or {}).get("inputs"))
        calls = [Asked("POST", f"{API}/crm/v3/objects/{obj}", {}, entry) for entry in inputs]
        return await _run_batch(request, calls, fetch, status=201)

    async def _batch_update(self, request: httpx.Request, obj: str, fetch: Fetch) -> httpx.Response:
        inputs = json_objects((json_object(body_of(request)) or {}).get("inputs"))
        calls = [
            Asked(
                "PATCH",
                f"{API}/crm/v3/objects/{obj}/{entry.get('id') or ''}",
                {},
                {"properties": json_object(entry.get("properties")) or {}},
            )
            for entry in inputs
        ]
        return await _run_batch(request, calls, fetch, status=200)

    async def _batch_upsert(self, request: httpx.Request, obj: str, fetch: Fetch) -> httpx.Response:
        inputs = json_objects((json_object(body_of(request)) or {}).get("inputs"))
        existing: list[Json] = []
        if obj in _LISTABLE:
            raw_items, err = await self._list_all(request, obj, fetch)
            if err is not None:
                return err
            existing = [_record(item) for item in (raw_items or [])]
        calls: list[Asked] = []
        for entry in inputs:
            target = str(entry.get("id") or "")
            id_prop = str(entry.get("idProperty") or "id")
            props = dict(json_object(entry.get("properties")) or {})
            hit = next((r for r in existing if _matches_id(r, target, id_prop)), None)
            if hit is not None:
                calls.append(
                    Asked(
                        "PATCH",
                        f"{API}/crm/v3/objects/{obj}/{hit['id']}",
                        {},
                        {"properties": props},
                    )
                )
            else:
                if target and id_prop not in {"id", "hs_object_id"} and id_prop not in props:
                    props[id_prop] = target
                calls.append(
                    Asked("POST", f"{API}/crm/v3/objects/{obj}", {}, {"properties": props})
                )
        return await _run_batch(request, calls, fetch, status=200)

    async def _get_associations(
        self, request: httpx.Request, from_obj: str, from_id: str, to_obj: str, fetch: Fetch
    ) -> httpx.Response:
        links, err = await self._deal_links(request, from_obj, to_obj, fetch)
        if err is not None:
            return err
        return answer(request, 200, {"results": _to_items(links.get(from_id, []))})

    async def _answer_v4_associations(
        self, request: httpx.Request, from_obj: str, to_obj: str, tail: list[str], fetch: Fetch
    ) -> httpx.Response:
        inputs = json_objects((json_object(body_of(request)) or {}).get("inputs"))
        if request.method == "POST" and tail == ["batch", "read"]:
            links, err = await self._deal_links(request, from_obj, to_obj, fetch)
            if err is not None:
                return err
            results = [
                {"from": {"id": fid}, "to": _to_items(targets)}
                for entry in inputs
                if (targets := links.get(fid := str(entry.get("id") or ""), []))
            ]
            return answer(request, 200, {"status": "COMPLETE", "results": results})
        if request.method == "POST" and tail in (
            ["batch", "create"],
            ["batch", "associate", "default"],
        ):
            results: list[Json] = []
            for entry in inputs:
                from_id = str((json_object(entry.get("from")) or {}).get("id") or "")
                to_id = str((json_object(entry.get("to")) or {}).get("id") or "")
                put_path = _deal_association_path(from_obj, from_id, to_obj, to_id)
                found = json_object(parsed(await fetch(Asked("PUT", f"{API}{put_path}", {})))) or {}
                if (err := _error_from(request, found)) is not None:
                    return err
                results.append(
                    {
                        "from": {"id": from_id},
                        "to": {"id": to_id},
                        "associationSpec": entry.get("types") or [],
                    }
                )
            return answer(request, 201, {"status": "COMPLETE", "results": results})
        return await one_call(self, request, fetch)

    async def _deal_links(
        self, request: httpx.Request, from_obj: str, to_obj: str, fetch: Fetch
    ) -> tuple[dict[str, list[str]], httpx.Response | None]:
        """Build `{from_id: [to_id, ...]}` from AutomationBench deals' association lists."""
        pair = (from_obj, to_obj)
        if pair not in {
            ("deals", "contacts"),
            ("deals", "companies"),
            ("contacts", "deals"),
            ("companies", "deals"),
        }:
            return {}, None
        deals, err = await self._list_all(request, "deals", fetch)
        if err is not None:
            return {}, err
        field = "associated_contact_ids" if "contacts" in pair else "associated_company_ids"
        links: dict[str, list[str]] = {}
        for deal in deals or []:
            deal_id = str(deal.get("id") or "")
            others = [str(x) for x in cast(list[Any], deal.get(field) or []) if x]
            if from_obj == "deals" and others:
                links[deal_id] = others
            elif from_obj != "deals":
                for other_id in others:
                    links.setdefault(other_id, []).append(deal_id)
        return links, None


def _object_name(raw: str) -> str:
    return _OBJECT_TYPES.get(raw.lower(), raw.lower())


def _canonical_path(path: str) -> str:
    """Normalize dated (`2026-09`) paths, v3/v4 prefixes, type ids (`0-3`) and singular names."""
    if _DATED_ACCOUNT.match(path):
        return "/account-info/v3/details"
    if (owners := _DATED_OWNERS.match(path)) is not None:
        return f"/crm/v3/owners{owners.group(1) or ''}"
    if (pipelines := _DATED_PIPELINES.match(path)) is not None:
        return f"/crm/v3/pipelines/{_object_name(pipelines.group(1))}{pipelines.group(2)}"
    if (assoc := _DATED_ASSOCIATIONS.match(path)) is not None:
        return (
            f"/crm/v4/associations/{_object_name(assoc.group(1))}"
            f"/{_object_name(assoc.group(2))}{assoc.group(3)}"
        )
    if (objects := _DATED_OBJECTS.match(path)) is not None:
        obj = _object_name(objects.group(1))
        rest = objects.group(2)
        if (assoc_put := _ASSOC_PUT.match(f"/crm/v3/objects/{obj}{rest}")) is not None:
            from_id, to_obj, to_id = (
                assoc_put.group(2),
                _object_name(assoc_put.group(3)),
                assoc_put.group(4),
            )
            prefix = "/default/" if "/associations/default/" in rest else "/"
            return f"/crm/v3/objects/{obj}/{from_id}/associations{prefix}{to_obj}/{to_id}"
        if (assoc_get := _ASSOC_GET.match(f"/crm/v3/objects/{obj}{rest}")) is not None:
            from_id, to_obj = assoc_get.group(2), _object_name(assoc_get.group(3))
            return f"/crm/v3/objects/{obj}/{from_id}/associations/{to_obj}"
        return f"/crm/v3/objects/{obj}{rest}"
    return path


def _deal_association_path(from_obj: str, from_id: str, to_obj: str, to_id: str) -> str:
    """AutomationBench puts deals on the left of deal associations; flip symmetric calls."""
    from_obj, to_obj = _object_name(from_obj), _object_name(to_obj)
    if to_obj == "deals" and from_obj in {"contacts", "companies"}:
        return f"/crm/v3/objects/deals/{to_id}/associations/{from_obj}/{from_id}"
    return f"/crm/v3/objects/{from_obj}/{from_id}/associations/{to_obj}/{to_id}"


def _answer_pipelines(request: httpx.Request, path: str) -> httpx.Response:
    parts = path.removeprefix("/crm/v3/pipelines/").strip("/").split("/")
    obj = parts[0]
    if obj == "deals":
        pipeline = _pipeline_dict("default", "Sales Pipeline", _DEAL_STAGES, ticket=False)
    elif obj == "tickets":
        pipeline = _pipeline_dict("0", "Support Pipeline", _TICKET_STAGES, ticket=True)
    else:
        return answer(request, 200, {"results": []})
    if len(parts) == 1:
        return answer(request, 200, {"results": [pipeline]})
    if parts[1] != pipeline["id"]:
        return _hubspot_error(request, 404, f"Pipeline {parts[1]} not found.")
    if len(parts) == 2:
        return answer(request, 200, pipeline)
    if parts[2] == "stages":
        return answer(request, 200, {"results": pipeline["stages"]})
    return _hubspot_error(request, 404, f"No pipeline endpoint for {path}.")


def _pipeline_dict(
    pipeline_id: str,
    label: str,
    stages: tuple[tuple[str, str, bool, str], ...],
    *,
    ticket: bool,
) -> Json:
    meta_key = "ticketState" if ticket else "probability"
    return {
        "id": pipeline_id,
        "label": label,
        "displayOrder": 0,
        "stages": [
            {
                "id": stage_id,
                "label": stage_label,
                "displayOrder": order,
                "metadata": {"isClosed": "true" if closed else "false", meta_key: extra},
            }
            for order, (stage_id, stage_label, closed, extra) in enumerate(stages)
        ],
    }


def _record(flat: Json) -> Json:
    """Wrap AutomationBench's flat display dict into HubSpot v3's `{id, properties}` envelope."""
    props: Json = dict(json_object(flat.get("properties")) or {})
    for key, value in flat.items():
        if key not in _ENVELOPE and key not in props:
            props[key] = value
    record_id = str(flat.get("id") or props.get("hs_object_id") or "")
    if record_id and "hs_object_id" not in props:
        props["hs_object_id"] = record_id
    if created := flat.get("createdAt"):
        props.setdefault("createdate", created)
    if updated := flat.get("updatedAt"):
        props.setdefault("lastmodifieddate", updated)
        props.setdefault("hs_lastmodifieddate", updated)
    if flat.get("linkedin_url") is not None:
        props.setdefault("hs_linkedin_url", flat["linkedin_url"])
    if flat.get("employee_count") is not None:
        props.setdefault("numberofemployees", str(flat["employee_count"]))
    out: Json = {
        "id": record_id,
        "properties": props,
        "archived": bool(flat.get("archived", False)),
    }
    if "createdAt" in flat:
        out["createdAt"] = flat["createdAt"]
    if "updatedAt" in flat:
        out["updatedAt"] = flat["updatedAt"]
    return out


def _error_from(request: httpx.Request, found: Json) -> httpx.Response | None:
    raw = found.get("error")
    if raw is None:
        return None
    if isinstance(raw, dict):
        err = cast(Json, raw)
        status = _parse_int(err.get("code"), 400)
        message = str(err.get("message") or "HubSpot error.")
        return _hubspot_error(request, status, message)
    message = str(raw)
    status = 404 if "not found" in message.lower() else 400
    return _hubspot_error(request, status, message)


def _hubspot_error(request: httpx.Request, status: int, message: str) -> httpx.Response:
    category = _ERROR_CATEGORIES.get(status, "ERROR")
    return answer(request, status, {"status": "error", "message": message, "category": category})


def _needs_local_contact_search(body: Json) -> bool:
    if str(body.get("query") or "").strip():
        return True
    for group in json_objects(body.get("filterGroups")):
        for flt in json_objects(group.get("filters")):
            prop = str(flt.get("propertyName") or "")
            if prop in _LOCAL_CONTACT_FILTER_PROPS or prop.startswith("associations."):
                return True
    return False


def _matches_search(record: Json, body: Json) -> bool:
    groups = json_objects(body.get("filterGroups"))
    if groups and not any(_matches_group(record, group) for group in groups):
        return False
    query = str(body.get("query") or "").strip().lower()
    if query:
        words = query.split()
        props = json_object(record.get("properties")) or {}
        haystack = " ".join(str(v) for v in props.values() if v is not None).lower()
        if not all(word in haystack for word in words):
            return False
    return True


def _matches_group(record: Json, group: Json) -> bool:
    filters = json_objects(group.get("filters"))
    return not filters or all(_matches_filter(record, flt) for flt in filters)


def _matches_filter(record: Json, flt: Json) -> bool:
    prop, op = str(flt.get("propertyName") or ""), str(flt.get("operator") or "EQ").upper()
    props = json_object(record.get("properties")) or {}
    if prop.startswith("associations."):
        assoc_key = f"associated_{prop.removeprefix('associations.').rstrip('s')}_ids"
        linked = {str(x).lower() for x in cast(list[Any], props.get(assoc_key) or [])}
        if op == "IN":
            return bool(linked & {str(v).lower() for v in cast(list[Any], flt.get("values") or [])})
        return str(flt.get("value") or "").lower() in linked
    actual = _prop_value(record, prop)
    if op == "HAS_PROPERTY":
        return actual is not None and actual != ""
    if op == "NOT_HAS_PROPERTY":
        return actual is None or actual == ""
    if actual is None:
        return False
    actual_str, want_str = str(actual).lower(), str(flt.get("value") or "").lower()
    if op in {"EQ", "=", "NEQ", "CONTAINS_TOKEN", "NOT_CONTAINS_TOKEN"}:
        return {
            "EQ": actual_str == want_str,
            "=": actual_str == want_str,
            "NEQ": actual_str != want_str,
            "CONTAINS_TOKEN": want_str in actual_str,
            "NOT_CONTAINS_TOKEN": want_str not in actual_str,
        }[op]
    if op in {"IN", "NOT_IN"}:
        values = {str(v).lower() for v in cast(list[Any], flt.get("values") or [])}
        return (actual_str in values) if op == "IN" else (actual_str not in values)
    if op == "BETWEEN":
        return (
            _comparable(actual, flt.get("value")) >= 0
            and _comparable(actual, flt.get("highValue")) <= 0
        )
    if op in {"LT", "LTE", "GT", "GTE"}:
        cmp = _comparable(actual, flt.get("value"))
        return {"LT": cmp < 0, "LTE": cmp <= 0, "GT": cmp > 0, "GTE": cmp >= 0}[op]
    return False


def _comparable(left: Any, right: Any) -> int:
    l_num, r_num = _as_number(left), _as_number(right)
    if l_num is not None and r_num is not None:
        return -1 if l_num < r_num else (1 if l_num > r_num else 0)
    l_str, r_str = str(left).lower(), str(right).lower()
    return -1 if l_str < r_str else (1 if l_str > r_str else 0)


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        pass
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.timestamp() * 1000.0


def _sort_records(records: list[Json], raw_sorts: Any) -> list[Json]:
    if not isinstance(raw_sorts, list):
        return records
    sorts: list[tuple[str, bool]] = []
    for entry in cast(list[Any], raw_sorts):
        if isinstance(entry, str):
            sorts.append((entry.lstrip("-"), entry.startswith("-")))
        elif isinstance(entry, dict):
            spec = cast(Json, entry)
            prop = str(spec.get("propertyName") or "")
            desc = str(spec.get("direction") or "ASCENDING").upper().startswith("DESC")
            sorts.append((prop, desc))
    ordered = list(records)
    for prop, desc in reversed(sorts):
        present = [r for r in ordered if _prop_value(r, prop) not in (None, "")]
        absent = [r for r in ordered if _prop_value(r, prop) in (None, "")]
        present.sort(key=lambda r: _sort_key(_prop_value(r, prop)), reverse=desc)
        ordered = present + absent
    return ordered


def _prop_value(record: Json, prop: str) -> Any:
    if prop in {"id", "hs_object_id"}:
        return record.get("id")
    return (json_object(record.get("properties")) or {}).get(prop)


def _sort_key(value: Any) -> tuple[int, float, str]:
    num = _as_number(value)
    if num is not None:
        return (0, num, "")
    return (1, 0.0, str(value).lower())


def _matches_id(record: Json, wanted: str, key_prop: str) -> bool:
    actual = _prop_value(record, key_prop)
    if actual is None:
        return False
    return str(actual).lower() == wanted.lower() if key_prop == "email" else str(actual) == wanted


def _to_items(targets: list[str]) -> list[Json]:
    return [{"toObjectId": int(t) if t.isdigit() else t, "associationTypes": []} for t in targets]


def _next_after(found: Json) -> str | None:
    paging = json_object(found.get("paging")) or {}
    after = (json_object(paging.get("next")) or {}).get("after")
    return str(after) if after is not None else None


async def _run_batch(
    request: httpx.Request, calls: list[Asked], fetch: Fetch, *, status: int
) -> httpx.Response:
    results: list[Json] = []
    errors: list[Json] = []
    first_error: httpx.Response | None = None
    for call in calls:
        found = json_object(parsed(await fetch(call))) or {}
        if (err := _error_from(request, found)) is not None:
            first_error = first_error or err
            errors.append(cast(Json, err.json()))
        else:
            results.append(_record(found))
    if calls and not results and first_error is not None:
        return first_error
    payload: Json = {"status": "COMPLETE", "results": results}
    if errors:
        payload["errors"] = errors
    return answer(request, status, payload)


def _parse_int(value: Any, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        return int(str(value))
    except ValueError:
        return -1
