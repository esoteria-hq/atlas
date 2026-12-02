"""What the pretend HubSpot's account holds, and how its CRM API answers over it: records of every
object (contacts, companies, deals, and the activity: meetings, calls, notes, emails), their
associations, the deal pipeline's stages, searches, batch reads and association reads, and the
writes a change the rep approved makes: a record's properties updated (a deal's stage must be one
of the pipeline's) and a record made with its associations.

    crm = HubSpotCrm(clock)
    crm.add(contact("5512", "priya@acme.com", first="Priya", owner="301", modified=when))
    crm.change("deals", "18273645", dealstage="contractsent")   # modified now, on the clock

Records are made by `contact`, `company`, `deal`, `meeting`, `call`, `note` and `email`, each with
its HubSpot properties (`modified` becomes the object's last-modified property, an ISO time as
HubSpot writes it) and its associations, which run both ways once added. A search answers as
HubSpot's does: filter groups ORed, each group's filters ANDed (`EQ`, `NEQ`, `IN`, `GT`, `GTE`,
`LT`, `LTE`; a time compared by its milliseconds; `associations.contact` and the like, `EQ` or
`IN`, by the records associated), a `query`'s words each starting a word of the names,
email or company, sorted as `sorts` asks, else by when each record was made (a contact's
`created`), oldest first, as HubSpot's search does
(developers.hubspot.com/docs/api-reference/search/guide), `limit` a page (at most 200) from
`after`, and never past 10,000 results (`after` that far is HTTP 400, as HubSpot refuses it);
only the properties asked for come back, with `hs_object_id`.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from typing import Any, cast

type Json = dict[str, Any]

# HubSpot's search answers no more than this many results for one query.
SEARCH_CAP = 10_000
_MAX_PAGE = 200
# Each object as a search's `associations.<object>` names it.
_PLURAL = {"contact": "contacts", "company": "companies", "deal": "deals"}

# Each object's last-modified property.
MODIFIED = {
    "contacts": "lastmodifieddate",
    "companies": "hs_lastmodifieddate",
    "deals": "hs_lastmodifieddate",
    "meetings": "hs_lastmodifieddate",
    "calls": "hs_lastmodifieddate",
    "notes": "hs_lastmodifieddate",
    "emails": "hs_lastmodifieddate",
}

# The default sales pipeline's stages: id, label, closed, probability.
STAGES = (
    ("appointmentscheduled", "Appointment scheduled", False, "0.2"),
    ("qualifiedtobuy", "Qualified to buy", False, "0.4"),
    ("presentationscheduled", "Presentation scheduled", False, "0.6"),
    ("decisionmakerboughtin", "Decision maker bought-in", False, "0.8"),
    ("contractsent", "Contract sent", False, "0.9"),
    ("closedwon", "Closed won", True, "1.0"),
    ("closedlost", "Closed lost", True, "0.0"),
)


@dataclass
class Record:
    """One HubSpot record: its object, id, properties and the records it is associated with, by
    object."""

    object: str
    id: str
    properties: dict[str, str]
    associations: dict[str, list[str]] = field(default_factory=dict[str, list[str]])


def hubspot_time(moment: datetime) -> str:
    """A time as HubSpot writes it in a property: ISO, UTC, milliseconds."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def contact(
    id: str,
    email: str,
    *,
    modified: datetime,
    first: str = "",
    last: str = "",
    title: str = "",
    phone: str = "",
    mobile: str = "",
    linkedin: str = "",
    company: str = "",
    lifecycle: str = "",
    owner: str = "",
    companies: tuple[str, ...] = (),
    created: datetime | None = None,
) -> Record:
    return _record(
        "contacts",
        id,
        modified,
        {
            "createdate": hubspot_time(created or modified),
            "email": email,
            "firstname": first,
            "lastname": last,
            "jobtitle": title,
            "phone": phone,
            "mobilephone": mobile,
            "hs_linkedin_url": linkedin,
            "company": company,
            "lifecyclestage": lifecycle,
            "hubspot_owner_id": owner,
        },
        companies=companies,
    )


def company(
    id: str,
    name: str,
    domain: str,
    *,
    modified: datetime,
    website: str = "",
    industry: str = "",
    employees: str = "",
    linkedin: str = "",
    owner: str = "",
) -> Record:
    return _record(
        "companies",
        id,
        modified,
        {
            "name": name,
            "domain": domain,
            "website": website,
            "industry": industry,
            "numberofemployees": employees,
            "linkedin_company_page": linkedin,
            "hubspot_owner_id": owner,
        },
    )


def deal(
    id: str,
    name: str,
    stage: str,
    *,
    modified: datetime,
    amount: str = "",
    currency: str = "",
    close: datetime | None = None,
    owner: str = "",
    contacts: tuple[str, ...] = (),
    companies: tuple[str, ...] = (),
) -> Record:
    return _record(
        "deals",
        id,
        modified,
        {
            "dealname": name,
            "dealstage": stage,
            "pipeline": "default",
            "amount": amount,
            "deal_currency_code": currency,
            "closedate": hubspot_time(close) if close else "",
            "hubspot_owner_id": owner,
        },
        contacts=contacts,
        companies=companies,
    )


def meeting(
    id: str,
    title: str,
    start: datetime,
    *,
    modified: datetime,
    outcome: str = "SCHEDULED",
    owner: str = "",
    body: str = "",
    contacts: tuple[str, ...] = (),
    deals: tuple[str, ...] = (),
) -> Record:
    return _record(
        "meetings",
        id,
        modified,
        {
            "hs_meeting_title": title,
            "hs_meeting_start_time": hubspot_time(start),
            "hs_timestamp": hubspot_time(start),
            "hs_meeting_outcome": outcome,
            "hs_meeting_body": body,
            "hubspot_owner_id": owner,
        },
        contacts=contacts,
        deals=deals,
    )


def call(
    id: str,
    title: str,
    at: datetime,
    *,
    modified: datetime,
    status: str = "COMPLETED",
    direction: str = "OUTBOUND",
    owner: str = "",
    body: str = "",
    contacts: tuple[str, ...] = (),
    deals: tuple[str, ...] = (),
) -> Record:
    return _record(
        "calls",
        id,
        modified,
        {
            "hs_call_title": title,
            "hs_call_status": status,
            "hs_call_direction": direction,
            "hs_call_body": body,
            "hs_timestamp": hubspot_time(at),
            "hubspot_owner_id": owner,
        },
        contacts=contacts,
        deals=deals,
    )


def note(
    id: str,
    body: str,
    at: datetime,
    *,
    modified: datetime,
    owner: str = "",
    contacts: tuple[str, ...] = (),
    deals: tuple[str, ...] = (),
) -> Record:
    return _record(
        "notes",
        id,
        modified,
        {"hs_note_body": body, "hs_timestamp": hubspot_time(at), "hubspot_owner_id": owner},
        contacts=contacts,
        deals=deals,
    )


def email(
    id: str,
    subject: str,
    at: datetime,
    *,
    modified: datetime,
    sender: str,
    to: tuple[str, ...],
    direction: str = "EMAIL",
    owner: str = "",
    text: str = "",
    contacts: tuple[str, ...] = (),
    deals: tuple[str, ...] = (),
    message_id: str = "",
) -> Record:
    """An email logged in HubSpot; `message_id`, its RFC Message-ID, rides in its headers."""
    headers: dict[str, object] = {
        "from": {"email": sender},
        "to": [{"email": a} for a in to],
        "cc": [],
        "bcc": [],
    }
    if message_id:
        headers["Message-Id"] = message_id
    return _record(
        "emails",
        id,
        modified,
        {
            "hs_email_subject": subject,
            "hs_email_direction": direction,
            "hs_email_text": text,
            "hs_email_headers": json.dumps(headers),
            "hs_timestamp": hubspot_time(at),
            "hubspot_owner_id": owner,
        },
        contacts=contacts,
        deals=deals,
    )


class HubSpotCrm:
    """One HubSpot account's CRM: its records by object and id."""

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock
        self._records: dict[str, dict[str, Record]] = {object: {} for object in MODIFIED}
        self._made = 0

    def add(self, *given: Record) -> None:
        """Copies of the records are in the account (so a change here never reaches another
        test's), associated both ways with those they name."""
        records = [
            Record(
                r.object, r.id, dict(r.properties), {k: list(v) for k, v in r.associations.items()}
            )
            for r in given
        ]
        for record in records:
            self._records[record.object][record.id] = record
        for record in records:
            for to_object, ids in record.associations.items():
                for to_id in ids:
                    other = self._records[to_object].get(to_id)
                    if other is not None:
                        back = other.associations.setdefault(record.object, [])
                        if record.id not in back:
                            back.append(record.id)

    def change(self, object: str, id: str, **properties: str) -> None:
        """Someone (a teammate, HubSpot's AI) changed the record now, on the clock."""
        record = self._records[object][id]
        record.properties.update(properties)
        record.properties[MODIFIED[object]] = hubspot_time(self._clock())

    def get(self, object: str, id: str) -> Record:
        return self._records[object][id]

    def update(self, object: str, id: str, body: Json) -> tuple[int, Json]:
        """HubSpot's update of one record's properties: (status, answer), the record modified
        now."""
        record = self._records.get(object, {}).get(id)
        if record is None:
            return 404, {
                "status": "error",
                "message": "Object not found.",
                "category": "OBJECT_NOT_FOUND",
            }
        properties = {str(k): str(v) for k, v in cast(Json, body.get("properties") or {}).items()}
        stage = properties.get("dealstage")
        if stage is not None and stage not in {id for id, *_ in STAGES}:
            return 400, {
                "status": "error",
                "message": "Property values were not valid: "
                f'[{{"isValid":false,"message":"{stage} was not one of the allowed options",'
                '"error":"INVALID_OPTION","name":"dealstage"}]',
                "category": "VALIDATION_ERROR",
            }
        self.change(object, id, **properties)
        return 200, {"id": id, "properties": record.properties, "archived": False}

    def create(self, object: str, body: Json) -> tuple[int, Json]:
        """HubSpot's making of a record with its associations: (status, answer)."""
        self._made += 1
        id = str(990000 + self._made)
        properties = {str(k): str(v) for k, v in cast(Json, body.get("properties") or {}).items()}
        associations: dict[str, list[str]] = {}
        for item in _items(body.get("associations")):
            to = str(cast(Json, item.get("to") or {}).get("id"))
            to_object = next((o for o, held in self._records.items() if to in held), "")
            associations.setdefault(to_object, []).append(to)
        self.add(_record(object, id, self._clock(), properties, **{
            o: tuple(ids) for o, ids in associations.items()}))  # fmt: skip
        return 201, {"id": id, "properties": self._records[object][id].properties}

    def search(self, object: str, body: Json) -> tuple[int, Json]:
        """HubSpot's search: (status, answer)."""
        after = int(body.get("after") or 0)
        limit = min(int(body.get("limit") or 10), _MAX_PAGE)
        if after >= SEARCH_CAP:
            return 400, {
                "status": "error",
                "message": "The search can't page past 10,000 results.",
                "category": "VALIDATION_ERROR",
            }
        words = str(body.get("query") or "").lower().split()
        found = [
            r
            for r in self._records[object].values()
            if _matches(r, body) and (not words or _found_by(r, words))
        ]
        if not body.get("sorts"):
            found.sort(key=lambda r: (_sortable(r.properties.get("createdate", "")), r.id))
        for sort in reversed(cast(list[Json], body.get("sorts") or [])):
            name = str(sort.get("propertyName"))
            found.sort(
                key=lambda r: _sortable(r.properties.get(name, "")),
                reverse=sort.get("direction") == "DESCENDING",
            )
        page = found[after : after + limit]
        properties = _names(body.get("properties"))
        answer: Json = {"total": len(found), "results": [_shown(r, properties) for r in page]}
        if after + limit < len(found):
            answer["paging"] = {"next": {"after": str(after + limit)}}
        return 200, answer

    def read(self, object: str, id: str, properties: list[str]) -> tuple[int, Json]:
        """HubSpot's read of one record: (status, answer), with the properties asked for, else
        every one it has."""
        record = self._records[object].get(id)
        if record is None:
            return 404, {
                "status": "error",
                "message": "Object not found.",
                "category": "OBJECT_NOT_FOUND",
            }
        return 200, _shown(record, properties or list(record.properties))

    def batch_read(self, object: str, body: Json) -> Json:
        properties = _names(body.get("properties"))
        ids = [str(i.get("id")) for i in _items(body.get("inputs"))]
        found = [self._records[object][i] for i in ids if i in self._records[object]]
        return {"status": "COMPLETE", "results": [_shown(r, properties) for r in found]}

    def associations(self, from_object: str, to_object: str, body: Json) -> Json:
        results: list[Json] = []
        for item in _items(body.get("inputs")):
            record = self._records[from_object].get(str(item.get("id")))
            ids = record.associations.get(to_object, []) if record else []
            if ids:
                to: list[Json] = [{"toObjectId": int(i), "associationTypes": []} for i in ids]
                results.append({"from": {"id": record.id if record else ""}, "to": to})
        return {"status": "COMPLETE", "results": results}

    def pipelines(self) -> Json:
        stages = [
            {
                "id": id,
                "label": label,
                "displayOrder": order,
                "metadata": {"isClosed": "true" if closed else "false", "probability": chance},
            }
            for order, (id, label, closed, chance) in enumerate(STAGES)
        ]
        return {"results": [{"id": "default", "label": "Sales Pipeline", "stages": stages}]}


def _record(
    object: str,
    id: str,
    modified: datetime,
    properties: dict[str, str],
    **associations: tuple[str, ...],
) -> Record:
    kept = {name: value for name, value in properties.items() if value}
    kept[MODIFIED[object]] = hubspot_time(modified)
    kept["hs_object_id"] = id
    linked = {to: list(ids) for to, ids in associations.items() if ids}
    return Record(object, id, kept, linked)


def _shown(record: Record, properties: list[str]) -> Json:
    shown = {name: record.properties.get(name) for name in properties}
    shown["hs_object_id"] = record.id
    return {"id": record.id, "properties": shown, "archived": False}


def _matches(record: Record, body: Json) -> bool:
    groups = cast(list[Json], body.get("filterGroups") or [])
    if not groups:
        return True
    return any(all(_holds(record, f) for f in _items(group.get("filters"))) for group in groups)


def _holds(record: Record, filter: Json) -> bool:
    name = str(filter.get("propertyName"))
    operator = filter.get("operator")
    if name.startswith("associations."):
        linked = record.associations.get(_PLURAL[name.removeprefix("associations.")], [])
        wanted = _names(filter.get("values")) if operator == "IN" else [str(filter.get("value"))]
        assert operator in ("IN", "EQ"), f"the pretend HubSpot doesn't filter {name} by {operator}"
        return any(id in wanted for id in linked)
    have = record.properties.get(name, "")
    want = str(filter.get("value", ""))
    if operator == "IN":
        return have in _names(filter.get("values"))
    if operator == "EQ":
        return have == want
    if operator == "NEQ":
        return have != want
    left, right = _sortable(have), _sortable(want)
    if not have:
        return False
    match operator:
        case "GT":
            return left > right
        case "GTE":
            return left >= right
        case "LT":
            return left < right
        case "LTE":
            return left <= right
        case _:
            pass
    raise AssertionError(f"the pretend HubSpot doesn't filter by {operator}")


def _found_by(record: Record, words: list[str]) -> bool:
    """Whether each word starts a word of the record's names (a deal's too), email or company, as
    HubSpot's `query` searches them."""
    fields = ("firstname", "lastname", "email", "company", "name", "domain", "dealname")
    said = " ".join(record.properties.get(f, "") for f in fields).lower()
    have = [w for w in said.replace("@", " ").split() if w]
    return all(any(h.startswith(w) for h in have) for w in words)


def _items(value: object) -> list[Json]:
    return [cast(Json, item) for item in cast(list[object], value or []) if isinstance(item, dict)]


def _names(value: object) -> list[str]:
    return [str(name) for name in cast(list[object], value or [])]


@cache
def _sortable(value: str) -> float:
    """A property as search compares it: a time by its milliseconds, a number as itself."""
    if not value:
        return 0.0
    try:
        return float(value)
    except ValueError:
        return datetime.fromisoformat(value).timestamp() * 1000
