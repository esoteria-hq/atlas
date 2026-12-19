"""Salesforce between Atlas and AutomationBench: AutomationBench simulates REST API v61.0 where
Atlas speaks v67.0, has no queryAll or metadata routes, drops null PATCH values on Contact/Lead,
leaves Opportunity IsClosed/IsWon unsynced, projects unknown SOQL fields as null, and returns
errors with status 200."""

import re
from collections.abc import Callable
from dataclasses import dataclass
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
_ROOT_PATH = re.compile(r"^/services/data/(v\d+\.\d+)/?$")
_SOBJECTS_PATH = re.compile(r"^/services/data/(v\d+\.\d+)/sobjects/?$")
_DESCRIBE_PATH = re.compile(r"^/services/data/(v\d+\.\d+)/sobjects/([^/]+)/describe/?$")
_RECORD_PATH = re.compile(r"^/services/data/v\d+\.\d+/sobjects/([^/]+)/([^/]+)/?$")
_QUERY_PATH = re.compile(r"^/services/data/v\d+\.\d+/query(?:All)?/?$")
_FROM = re.compile(r"\bFROM\s+(\w+)", re.IGNORECASE)
_CODE = re.compile(r"^([A-Z_]{3,}):\s*")
_SOQL_STRING = re.compile(r"'(?:\\.|''|[^'\\])*'")
_WHERE_SPLIT = re.compile(r"\bWHERE\b", re.IGNORECASE)
_WHERE_END = re.compile(r"\b(?:ORDER\s+BY|GROUP\s+BY|LIMIT|OFFSET|ALL\s+ROWS)\b", re.IGNORECASE)


def _bool_pred(field: str, value: bool) -> re.Pattern[str]:
    pos, neg = ("true", "false") if value else ("false", "true")
    return re.compile(rf"(?<![.\w]){field}\s*(?:=\s*{pos}|(?:!=|<>)\s*{neg})\b", re.IGNORECASE)


_IS_DELETED_FALSE, _IS_DELETED_TRUE = _bool_pred("IsDeleted", False), _bool_pred("IsDeleted", True)
_IS_CLOSED_TRUE, _IS_CLOSED_FALSE = _bool_pred("IsClosed", True), _bool_pred("IsClosed", False)
_IS_WON_TRUE, _IS_WON_FALSE = _bool_pred("IsWon", True), _bool_pred("IsWon", False)

_NON_TEXT_KINDS = frozenset({"int", "double", "currency", "percent", "boolean", "date", "datetime"})
_NULL_TO_EMPTY_OBJECTS = frozenset({"contact", "lead"})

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


@dataclass(frozen=True)
class _Field:
    name: str
    kind: str
    ref: tuple[str, ...] = ()
    rel: str = ""
    readonly: bool = False


@dataclass(frozen=True)
class _Object:
    label: str
    plural: str
    fields: tuple[_Field, ...]
    extra_soql: tuple[str, ...] = ()
    writable: bool = True


def _fields(spec: str, *, audit: bool = True, with_owner: bool = True) -> tuple[_Field, ...]:
    items: list[_Field] = []
    for token in spec.split():
        left, _, ref_spec = token.partition(">")
        name, _, kind = left.partition(":")
        rel, _, targets = ref_spec.partition(":")
        ref = tuple(targets.split("|")) if targets else ()
        items.append(_Field(name, kind.removesuffix("!"), ref, rel, readonly=kind.endswith("!")))
    if audit:
        if with_owner:
            items.append(_Field("OwnerId", "reference", ("User",), "Owner"))
        items.extend(
            (
                _Field("CreatedDate", "datetime", readonly=True),
                _Field("LastModifiedDate", "datetime", readonly=True),
                _Field("SystemModstamp", "datetime", readonly=True),
            )
        )
    return tuple(items)


def _obj(
    spec: str,
    *,
    label: str = "",
    plural: str = "",
    extra: str = "",
    audit: bool = True,
    with_owner: bool = True,
    writable: bool = True,
) -> _Object:
    return _Object(
        label,
        plural,
        _fields(spec, audit=audit, with_owner=with_owner),
        tuple(extra.split()),
        writable,
    )


_SOBJECTS: dict[str, _Object] = {
    "Account": _obj(
        "Id:id! Name:string Type:picklist Industry:picklist Phone:phone Website:url Email:email"
        " BillingStreet:textarea BillingCity:string BillingState:string BillingPostalCode:string"
        " BillingCountry:string ParentId:reference>Parent:Account Description:textarea"
        " AnnualRevenue:currency NumberOfEmployees:int Tier:string HealthStatus:string"
        " Priority:string Currency:string LastActivity:datetime HealthScore:int"
        " DoNotContact:boolean Region:string Country:string ContractEnd:string"
        " ContractRenewalDate:string AutoRenew:boolean PaymentTerms:string",
        extra="AccountName AccountType Fax Rating ShippingStreet ShippingCity ShippingState"
        " ShippingPostalCode ShippingCountry Domain",
    ),
    "Contact": _obj(
        "Id:id! Name:string! FirstName:string LastName:string Email:email Phone:phone"
        " MobilePhone:phone Fax:phone AccountId:reference>Account:Account AccountName:string"
        " Title:string Department:string AssistantName:string AssistantEmail:email"
        " Description:textarea Notes:textarea Status:string Industry:string YearsAtCompany:int"
        " Role:string SeniorityLevel:string IsPrimary:boolean EngagementScore:int LeadScore:int"
        " WebinarRegistered:boolean EmailOptOut:boolean Timezone:string NdaStatus:string"
        " LeadSource:picklist MailingStreet:textarea MailingCity:string MailingState:string"
        " MailingPostalCode:string MailingCountry:string LastActivityDate:datetime",
        extra="DelegateEmail",
    ),
    "Lead": _obj(
        "Id:id! Name:string! FirstName:string LastName:string Company:string Email:email"
        " Phone:phone MobilePhone:phone Status:picklist Title:string Industry:picklist"
        " Rating:picklist LeadSource:picklist Description:textarea LinkedInUrl:url LeadScore:int"
        " HasOpenedEmail:boolean EmailOpens:int DaysSinceActivity:int LastActivityDate:datetime"
        " FirstTouchDate:datetime EstimatedValue:currency AnnualRevenue:currency"
        " NumberOfEmployees:int Street:textarea City:string State:string PostalCode:string"
        " Country:string",
        extra="IsConverted ConvertedAccountId ConvertedContactId ConvertedOpportunityId",
    ),
    "Opportunity": _obj(
        "Id:id! Name:string AccountId:reference>Account:Account"
        " ContactId:reference>Contact:Contact CampaignId:reference>Campaign:Campaign"
        " Type:picklist LeadSource:picklist Amount:currency CloseDate:date StageName:picklist"
        " Probability:percent IsClosed:boolean IsWon:boolean NextStep:string Description:textarea"
        " Competitor:string Risk_Level__c:string LastStageChangeDate:datetime Currency:string"
        " ProductType:string ContractEndDate:date TrialEndDate:date QuoteStatus:string"
        " QuoteNumber:string QuoteTermMonths:int QuoteSpecialTerms:textarea",
        plural="Opportunities",
    ),
    "Campaign": _obj(
        "Id:id! Name:string Type:picklist Status:picklist IsActive:boolean StartDate:date"
        " EndDate:date Description:textarea ParentId:reference>Parent:Campaign"
        " BudgetedCost:currency ExpectedRevenue:currency",
        extra="CampaignName CampaignType",
    ),
    "CampaignMember": _obj(
        "Id:id! CampaignId:reference>Campaign:Campaign ContactId:reference>Contact:Contact"
        " LeadId:reference>Lead:Lead Status:picklist",
        label="Campaign Member",
    ),
    "Case": _obj(
        "Id:id! Subject:string Description:textarea Status:picklist Priority:picklist"
        " Origin:picklist Type:picklist Reason:picklist AccountId:reference>Account:Account"
        " ContactId:reference>Contact:Contact ParentId:reference>Parent:Case SuppliedName:string"
        " IsClosed:boolean IsEscalated:boolean",
    ),
    "CaseComment": _obj(
        "Id:id! ParentId:reference>Parent:Case CommentBody:textarea IsPublished:boolean",
        label="Case Comment",
    ),
    "Task": _obj(
        "Id:id! Subject:string Status:picklist Priority:picklist ActivityDate:date"
        " IsClosed:boolean Description:textarea WhoId:reference>Who:Contact|Lead"
        " WhatId:reference>What:Account|Opportunity|Case|Campaign",
        extra="TaskSubtype Type CallType CompletedDateTime",
    ),
    "Event": _obj(
        "Id:id! Subject:string Location:string StartDateTime:datetime EndDateTime:datetime"
        " IsAllDayEvent:boolean Description:textarea WhoId:reference>Who:Contact|Lead"
        " WhatId:reference>What:Account|Opportunity|Case|Campaign",
    ),
    "Note": _obj("Id:id! ParentId:reference Title:string Body:textarea IsPrivate:boolean"),
    "Attachment": _obj(
        "Id:id! Name:string Body:base64 ParentId:reference Description:textarea"
        " ContentType:string IsPrivate:boolean",
    ),
    "Document": _obj(
        "Id:id! Name:string FolderId:reference>Folder:Folder Body:base64 Description:textarea"
        " Keywords:string ContentType:string IsPublic:boolean",
    ),
    "Folder": _obj("Id:id! Name:string Type:picklist AccessType:picklist DeveloperName:string"),
    "User": _obj(
        "Id:id! Name:string Email:email Username:string IsActive:boolean FirstName:string"
        " LastName:string Title:string Department:string Phone:phone"
        " ManagerId:reference>Manager:User Notes:textarea",
        extra="ProfileId RoleId UserRoleId",
        with_owner=False,
    ),
    "Organization": _obj("Id:id! Name:string!", audit=False, writable=False),
    "OpportunityStage": _obj(
        "ApiName:string! MasterLabel:string! DefaultProbability:percent!"
        " IsClosed:boolean! IsWon:boolean! IsActive:boolean! SortOrder:int!",
        label="Opportunity Stage",
        audit=False,
        writable=False,
    ),
}

_SOBJECT_BY_LOWER: dict[str, str] = {name.lower(): name for name in _SOBJECTS}


class Salesforce:
    def owns(self, request: httpx.Request) -> bool:
        host = request.url.host
        return host.endswith(".salesforce.com") and host != "login.salesforce.com"

    def answer_here(self, request: httpx.Request) -> httpx.Response | None:
        if request.method == "GET":
            path = request.url.path
            if (root := _ROOT_PATH.match(path)) is not None:
                return _resources(request, root.group(1))
            if (sobjects := _SOBJECTS_PATH.match(path)) is not None:
                return _describe_objects(request, sobjects.group(1))
            if (describe := _DESCRIBE_PATH.match(path)) is not None:
                return _describe_object(request, describe.group(1), describe.group(2))
        soql = request.url.params.get("q", "")
        object = _object_of(soql)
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
        if (
            request.method == "GET"
            and _QUERY_PATH.match(request.url.path)
            and soql
            and (invalid := _validate_soql_fields(soql)) is not None
        ):
            return _error_response(request, 400, "INVALID_FIELD", invalid)
        return None

    def asked(self, request: httpx.Request) -> Asked:
        sent = asked_as_sent(request)
        url = _VERSION.sub("/services/data/v61.0/", sent.url).replace("/queryAll", "/query")
        params = dict(sent.params)
        if isinstance(soql := params.get("q"), str):
            params["q"] = _rewrite_soql(soql)
        body = sent.body
        if sent.method == "PATCH" and (patch_body := json_object(body)) is not None:
            match = _RECORD_PATH.match(request.url.path)
            if match is not None and match.group(1).lower() in _NULL_TO_EMPTY_OBJECTS:
                body = _clear_nulls(match.group(1), patch_body)
        return Asked(sent.method, url, params, body)

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        if is_batch(request):
            return await run_batch(self, request, fetch)
        if request.method == "GET" and _QUERY_PATH.match(request.url.path):
            soql = request.url.params.get("q", "")
            if _needs_enrichment(soql):
                return await _answer_enriched_query(self, request, soql, fetch)
        return await one_call(self, request, fetch)

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        found = json_object(parsed(text))
        if found is None:
            return answer(request, 200, parsed(text))
        if (refusal := _error_from_payload(request, found)) is not None:
            return refusal
        if "search_records" in found:
            records = [
                _record(
                    record,
                    str((json_object(record.get("attributes")) or {}).get("type") or ""),
                )
                for record in json_objects(found["search_records"])
            ]
            return answer(request, 200, {"searchRecords": records})
        if "records" in found:
            records = json_objects(found["records"])
            object = _FROM.search(request.url.params.get("q", ""))
            kind = _canonical_object(object.group(1)) if object else ""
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
        if (
            request.method == "GET"
            and (match := _RECORD_PATH.match(request.url.path)) is not None
            and match.group(1).lower() == "opportunity"
        ):
            return answer(request, 200, _sync_opportunity(found))
        return answer(request, 200, found)


def _canonical_object(name: str) -> str:
    return _SOBJECT_BY_LOWER.get(name.lower(), name)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.casefold())


def _resources(request: httpx.Request, version: str) -> httpx.Response:
    base = f"/services/data/{version}"
    names = (
        "sobjects",
        "query",
        "queryAll",
        "search",
        "composite",
        "actions",
        "analytics",
        "limits",
    )
    return answer(request, 200, {name: f"{base}/{name}" for name in names})


def _sobject_summary(version: str, name: str, spec: _Object) -> Json:
    base = f"/services/data/{version}/sobjects/{name}"
    label = spec.label or name
    return {
        "name": name,
        "label": label,
        "labelPlural": spec.plural or f"{label}s",
        "custom": name.endswith("__c"),
        "queryable": True,
        "createable": spec.writable,
        "updateable": spec.writable,
        "deletable": spec.writable,
        "searchable": spec.writable,
        "urls": {
            "sobject": base,
            "describe": f"{base}/describe",
            "rowTemplate": f"{base}/{{ID}}",
        },
    }


def _describe_objects(request: httpx.Request, version: str) -> httpx.Response:
    return answer(
        request,
        200,
        {
            "encoding": "UTF-8",
            "maxBatchSize": 200,
            "sobjects": [_sobject_summary(version, name, spec) for name, spec in _SOBJECTS.items()],
        },
    )


def _field_describe(field: _Field) -> Json:
    described: Json = {
        "name": field.name,
        "label": field.name,
        "type": field.kind,
        "custom": field.name.endswith("__c"),
        "nillable": field.name != "Id",
        "createable": not field.readonly,
        "updateable": not field.readonly,
        "filterable": True,
    }
    if field.ref:
        described["referenceTo"] = list(field.ref)
    if field.rel:
        described["relationshipName"] = field.rel
    return described


def _describe_object(request: httpx.Request, version: str, raw_name: str) -> httpx.Response:
    name = _SOBJECT_BY_LOWER.get(raw_name.lower())
    if name is None:
        return _error_response(request, 404, "NOT_FOUND", "The requested resource does not exist")
    spec = _SOBJECTS[name]
    body = {
        **_sobject_summary(version, name, spec),
        "fields": [_field_describe(field) for field in spec.fields],
    }
    return answer(request, 200, body)


def _clear_nulls(object_name: str, body: Json) -> Json:
    canonical = _SOBJECT_BY_LOWER.get(object_name.lower())
    kinds = (
        {field.name.lower(): field.kind for field in _SOBJECTS[canonical].fields}
        if canonical is not None
        else {}
    )
    return {
        key: ""
        if value is None and kinds.get(key.lower(), "string") not in _NON_TEXT_KINDS
        else value
        for key, value in body.items()
    }


def _split_select(soql: str) -> tuple[list[str], str, str] | None:
    stripped = soql.strip()
    head = re.match(r"^SELECT\s+", stripped, re.IGNORECASE)
    if head is None:
        return None
    i, length, depth, in_quote = head.end(), len(stripped), 0, False
    fields: list[str] = []
    start = i
    from_start: int | None = None
    while i < length:
        ch = stripped[i]
        if in_quote:
            if ch == "\\" and i + 1 < length:
                i += 2
                continue
            if ch == "'":
                if i + 1 < length and stripped[i + 1] == "'":
                    i += 2
                    continue
                in_quote = False
            i += 1
            continue
        if ch == "'":
            in_quote = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and ch == ",":
            fields.append(stripped[start:i].strip())
            start = i + 1
        elif (
            depth == 0
            and stripped[i : i + 4].upper() == "FROM"
            and (i == head.end() or stripped[i - 1].isspace())
            and i + 4 < length
            and stripped[i + 4].isspace()
        ):
            fields.append(stripped[start:i].strip())
            from_start = i + 4
            break
        i += 1
    if from_start is None:
        return None
    obj_match = re.match(r"^([A-Za-z_]\w*)([\s\S]*)$", stripped[from_start:].lstrip())
    if obj_match is None:
        return None
    return [f for f in fields if f], obj_match.group(1), obj_match.group(2)


def _known_fields(canonical_obj: str) -> set[str]:
    spec = _SOBJECTS[canonical_obj]
    names = {_norm(f.name) for f in spec.fields}
    names.update(_norm(extra) for extra in spec.extra_soql)
    names.add("isdeleted")
    return names


def _relationship_field(canonical_obj: str, rel_name: str) -> _Field | None:
    folded = rel_name.lower()
    for field in _SOBJECTS[canonical_obj].fields:
        if field.rel and field.rel.lower() == folded:
            return field
    return None


def _validate_soql_fields(soql: str) -> str | None:
    split = _split_select(soql)
    if split is None:
        return None
    fields, raw_obj, _ = split
    canonical = _SOBJECT_BY_LOWER.get(raw_obj.lower())
    if canonical is None:
        return None
    for item in fields:
        if item == "*" or "(" in item or ")" in item or " " in item:
            continue
        if "." not in item:
            if _norm(item) not in _known_fields(canonical):
                return f"No such column '{item}' on entity '{canonical}'."
            continue
        parts = item.split(".")
        if len(parts) == 2 and parts[0].lower() == canonical.lower():
            if _norm(parts[1]) not in _known_fields(canonical):
                return f"No such column '{parts[1]}' on entity '{canonical}'."
            continue
        current = canonical
        for hop in parts[:-1]:
            rel = _relationship_field(current, hop)
            targets: tuple[str, ...] = rel.ref if rel is not None else ()
            first = next(iter(targets), None)
            if first is None:
                return f"Didn't understand relationship '{hop}' in field path '{item}'."
            if len(targets) > 1:
                current = ""
                break
            current = first
        if current and _norm(parts[-1]) not in _known_fields(current):
            return f"No such column '{parts[-1]}' on entity '{current}'."
    return None


def _map_outside_strings(text: str, transform: Callable[[str], str]) -> str:
    parts: list[str] = []
    pos = 0
    for match in _SOQL_STRING.finditer(text):
        if match.start() > pos:
            parts.append(transform(text[pos : match.start()]))
        parts.append(match.group(0))
        pos = match.end()
    if pos < len(text):
        parts.append(transform(text[pos:]))
    return "".join(parts)


def _rewrite_soql(soql: str) -> str:
    rewritten = soql.replace("SystemModstamp", "LastModifiedDate")
    where_match = _WHERE_SPLIT.search(rewritten)
    if where_match is None:
        return rewritten
    prefix = rewritten[: where_match.end()]
    tail = rewritten[where_match.end() :]
    end_match = _WHERE_END.search(tail)
    where_body = tail[: end_match.start()] if end_match else tail
    suffix = tail[end_match.start() :] if end_match else ""
    is_opp = _object_of(rewritten) == "opportunity"

    def replace_predicates(segment: str) -> str:
        out = _IS_DELETED_FALSE.sub("Id IS NOT NULL", segment)
        out = _IS_DELETED_TRUE.sub("Id IS NULL", out)
        if is_opp:
            out = _IS_CLOSED_TRUE.sub("(IsClosed = true OR StageName LIKE 'Closed%')", out)
            out = _IS_CLOSED_FALSE.sub("(IsClosed = false AND StageName NOT LIKE 'Closed%')", out)
            out = _IS_WON_TRUE.sub("(IsWon = true OR StageName LIKE 'Closed Won%')", out)
            out = _IS_WON_FALSE.sub("(IsWon = false AND StageName NOT LIKE 'Closed Won%')", out)
        return out

    return prefix + _map_outside_strings(where_body, replace_predicates) + suffix


def _needs_enrichment(soql: str) -> bool:
    split = _split_select(soql)
    if split is None:
        return False
    fields, raw_obj, _ = split
    canonical = _SOBJECT_BY_LOWER.get(raw_obj.lower())
    if canonical is None:
        return False
    if any("." in f and "(" not in f for f in fields):
        return True
    if canonical == "Opportunity":
        lowered = {f.lower() for f in fields}
        wants_closed_or_won = "isclosed" in lowered or "iswon" in lowered
        has_all = "*" in lowered or any(f.startswith("fields(") for f in lowered)
        if wants_closed_or_won and not has_all and "stagename" not in lowered:
            return True
    return False


async def _fetch_related(
    app: Salesforce,
    request: httpx.Request,
    records: list[Json],
    fk_field: str,
    target_obj: str,
    subpaths: list[str],
    fetch: Fetch,
    *,
    depth: int,
) -> dict[str, Json]:
    fk_ids = list(
        dict.fromkeys(
            str(r[fk_field]) for r in records if isinstance(r.get(fk_field), str) and r[fk_field]
        )
    )
    if not fk_ids:
        return {}
    wants_id = any(p.lower() == "id" for p in subpaths)
    rel_select = list(subpaths) if wants_id else ["Id", *subpaths]
    quoted_ids = ", ".join("'" + i.replace("'", "\\'") + "'" for i in fk_ids)
    rel_soql = f"SELECT {', '.join(rel_select)} FROM {target_obj} WHERE Id IN ({quoted_ids})"
    rel_req = httpx.Request("GET", str(request.url.copy_with(params={"q": rel_soql})))
    rel_resp = (
        await _answer_enriched_query(app, rel_req, rel_soql, fetch, depth=depth + 1)
        if _needs_enrichment(rel_soql)
        else await one_call(app, rel_req, fetch)
    )
    if rel_resp.status_code >= 400:
        return {}
    related_by_id: dict[str, Json] = {}
    rel_body = json_object(parsed(rel_resp.text))
    for rel_rec in json_objects((rel_body or {}).get("records")):
        rel_id = rel_rec.get("Id")
        if isinstance(rel_id, str):
            entry = dict(rel_rec)
            if not wants_id:
                entry.pop("Id", None)
            related_by_id[rel_id] = entry
    return related_by_id


async def _answer_enriched_query(
    app: Salesforce,
    request: httpx.Request,
    soql: str,
    fetch: Fetch,
    *,
    depth: int = 0,
) -> httpx.Response:
    split = _split_select(soql)
    if split is None or depth > 3:
        return await one_call(app, request, fetch)
    fields, raw_obj, rest = split
    canonical = _SOBJECT_BY_LOWER.get(raw_obj.lower())
    if canonical is None:
        return await one_call(app, request, fetch)

    plain: list[str] = []
    rel_groups: dict[str, tuple[str, str, list[str]]] = {}
    for item in fields:
        if "." in item and "(" not in item and " " not in item:
            parts = item.split(".", 1)
            if parts[0].lower() == canonical.lower() and "." not in parts[1]:
                plain.append(parts[1])
                continue
            rel = _relationship_field(canonical, parts[0])
            if rel is not None and len(rel.ref) == 1:
                group = rel_groups.setdefault(rel.rel, (rel.name, rel.ref[0], []))
                group[2].append(parts[1])
                continue
        plain.append(item)

    present_lower = {f.lower() for f in plain}
    injected: list[str] = []
    for fk_field, _, _ in rel_groups.values():
        if fk_field.lower() not in present_lower:
            plain.append(fk_field)
            present_lower.add(fk_field.lower())
            injected.append(fk_field)
    if canonical == "Opportunity":
        wants_closed_or_won = "isclosed" in present_lower or "iswon" in present_lower
        has_all = "*" in present_lower or any(f.startswith("fields(") for f in present_lower)
        if wants_closed_or_won and not has_all and "stagename" not in present_lower:
            plain.append("StageName")
            present_lower.add("stagename")
            injected.append("StageName")
    if not plain:
        plain.append("Id")
        injected.append("Id")

    base_soql = f"SELECT {', '.join(plain)} FROM {canonical}{rest}"
    base_req = httpx.Request("GET", str(request.url.copy_with(params={"q": base_soql})))
    base_resp = await one_call(app, base_req, fetch)
    if base_resp.status_code >= 400:
        return base_resp

    body = json_object(parsed(base_resp.text))
    if body is None or "records" not in body:
        return base_resp
    records = json_objects(body["records"])

    for rel_name, (fk_field, target_obj, subpaths) in rel_groups.items():
        related_by_id = await _fetch_related(
            app, request, records, fk_field, target_obj, subpaths, fetch, depth=depth
        )
        for record in records:
            fk_val = record.get(fk_field)
            record[rel_name] = related_by_id.get(fk_val) if isinstance(fk_val, str) else None

    for key in injected:
        for record in records:
            record.pop(key, None)

    return answer(request, 200, {**body, "records": records})


def _object_of(soql: str) -> str:
    found = _FROM.search(soql)
    return found.group(1).lower() if found else ""


def _sync_opportunity(record: Json) -> Json:
    stage = record.get("StageName")
    if not isinstance(stage, str):
        return record
    folded = stage.strip().lower()
    if not folded.startswith("closed"):
        return record
    updated = dict(record)
    if "IsClosed" in updated:
        updated["IsClosed"] = True
    if "IsWon" in updated:
        updated["IsWon"] = folded.startswith("closed won")
    return updated


def _record(record: Json, kind: str) -> Json:
    synced = _sync_opportunity(record) if kind.lower() == "opportunity" else record
    stamp = synced.get("LastModifiedDate")
    with_stamp = {"SystemModstamp": stamp, **synced} if stamp else synced
    id = synced.get("Id")
    attributes: Json = {"type": kind}
    if id:
        attributes["url"] = f"/services/data/v67.0/sobjects/{kind}/{id}"
    return {**with_stamp, "attributes": attributes}


def _records(request: httpx.Request, records: list[Json]) -> httpx.Response:
    return answer(request, 200, {"totalSize": len(records), "done": True, "records": records})


def _error_from_payload(request: httpx.Request, found: Json) -> httpx.Response | None:
    raw = found.get("error")
    if isinstance(raw, str):
        return _refusal(request, raw)
    if (error := json_object(raw)) is None:
        return None
    message = str(error.get("message") or "")
    raw_status = error.get("code")
    status = raw_status if isinstance(raw_status, int) and 400 <= raw_status < 600 else None
    if status == 401 and "account is connected to this workspace" in message:
        status = 403
    if status is None:
        status = 404 if "not found" in message.lower() else 400
    explicit_code = error.get("errorCode")
    if isinstance(explicit_code, str) and explicit_code:
        error_code = explicit_code
    elif (matched := _CODE.match(message)) is not None:
        error_code = matched.group(1)
        message = _CODE.sub("", message)
    else:
        error_code = {
            401: "INVALID_SESSION_ID",
            403: "INSUFFICIENT_ACCESS",
            404: "NOT_FOUND",
        }.get(status, "INVALID_FIELD")
    return _error_response(request, status, error_code, message)


def _error_response(
    request: httpx.Request, status: int, error_code: str, message: str
) -> httpx.Response:
    body: list[dict[str, Any]] = [{"errorCode": error_code, "message": message}]
    return answer(request, status, body)


def _refusal(request: httpx.Request, words: str) -> httpx.Response:
    code = _CODE.match(words)
    missing = "not found" in words.lower()
    error_code = code.group(1) if code else ("NOT_FOUND" if missing else "INVALID_FIELD")
    message = _CODE.sub("", words)
    return _error_response(request, 404 if missing else 400, error_code, message)
