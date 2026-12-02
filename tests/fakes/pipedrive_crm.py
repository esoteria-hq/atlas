"""What the pretend Pipedrive's company account holds, and how its API answers over it: records of
every object (organizations, persons, deals, activities, notes), the deal pipeline's stages, the
v2 lists, v1 notes and v1 recents.

    crm = PipedriveCrm(clock)
    crm.add(person(5101, "Priya Shah", "priya@acme.com", owner=9101, modified=when))
    crm.change("deals", 2201, stage_id=4)        # updated now, on the clock

Records are made by `organization`, `person`, `deal`, `activity` and `note`, each with its
Pipedrive fields (`modified` becomes its `update_time`: RFC 3339 on v2's objects, Pipedrive's
"YYYY-MM-DD HH:MM:SS" on v1's notes). A v2 list (`GET /api/v2/<object>`) answers as Pipedrive's
does: `owner_id`, `ids` (at most 100), `updated_since` (from, taken in) and `updated_until` (up to,
left out), sorted by `sort_by` in `sort_direction`, `limit` a page (at most 500) from an opaque
`cursor`, the next one in `additional_data.next_cursor`. Archived deals (`deal(archived=True)`)
are only in `GET /api/v2/deals/archived`, which filters the same way, and are refused a change
403. A v2 list of persons takes `org_id` too. `GET /api/v1/notes` takes those updated from
`updated_since` (RFC 3339), pages by `start` and `limit`, sorted by `sort` ("update_time DESC"),
saying `more_items_in_collection` and `next_start` (and `data: null` when there are none). `GET
/api/v1/recents` answers the records of `items` changed after `since_timestamp` within the last 30
days only, oldest first, paged the same way. `GET /api/v2/persons/search` finds persons whose name,
email or phone (`fields`; every one when not given) holds `term` (two characters at least), case
aside, whoever owns them, at most `limit` (one over 100 refused 400), each as Pipedrive's search
answers one: `owner` and `organization` objects, emails and phones as plain values; it never
searches an organization's name. `GET /api/v2/organizations/search` finds organizations by name the
same way. A change the rep approved updates a deal or person (`update`: a stage must be one of the
pipeline's) and makes a note (`add_note`). Without contact sync (`crm.contact_sync = False`) a
person is answered without its contact sync fields and a change setting one is refused 403, as
Pipedrive does.
"""

import base64
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

type Json = dict[str, Any]

OBJECTS = ("organizations", "persons", "deals", "activities", "notes")
_MAX_PAGE = 500
_MAX_IDS = 100
_MAX_SEARCH = 100

# A person's fields Pipedrive has only once the company sets up contact sync: left out of what it
# answers without it, and setting one is refused 403
# (developers.pipedrive.com/docs/api/v1/Persons#updatePerson).
CONTACT_SYNC_FIELDS = ("ims", "postal_address", "notes", "birthday", "job_title")

# The default pipeline's stages: id, name, deal probability (percent).
STAGES = (
    (1, "Qualified", 10),
    (2, "Contact Made", 20),
    (3, "Demo Scheduled", 40),
    (4, "Proposal Made", 60),
    (5, "Negotiations Started", 80),
)


@dataclass
class Record:
    """One Pipedrive record: its object, id and fields as the API answers them."""

    object: str
    id: int
    fields: Json


def v2_time(moment: datetime) -> str:
    """A time as Pipedrive's v2 API writes it: RFC 3339, UTC, to the second."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def v1_time(moment: datetime) -> str:
    """A time as Pipedrive's v1 API writes it: UTC, "YYYY-MM-DD HH:MM:SS"."""
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def organization(
    id: int,
    name: str,
    *,
    owner: int,
    modified: datetime,
    website: str = "",
    industry: str = "",
    employees: int | None = None,
) -> Record:
    return _record(
        "organizations",
        id,
        modified,
        name=name,
        owner_id=owner,
        website=website or None,
        industry=industry or None,
        employee_count=employees,
    )


def person(
    id: int,
    name: str,
    email: str,
    *,
    owner: int,
    modified: datetime,
    org: int | None = None,
    phone: str = "",
    job_title: str = "",
) -> Record:
    first, _, last = name.partition(" ")
    return _record(
        "persons",
        id,
        modified,
        name=name,
        first_name=first,
        last_name=last,
        owner_id=owner,
        org_id=org,
        emails=[{"value": email, "primary": True, "label": "work"}] if email else [],
        phones=[{"value": phone, "primary": True, "label": "work"}] if phone else [],
        job_title=job_title or None,
    )


def deal(
    id: int,
    title: str,
    stage: int,
    *,
    owner: int,
    modified: datetime,
    person: int | None = None,
    org: int | None = None,
    value: float | None = None,
    currency: str = "",
    status: str = "open",
    close: str = "",
    archived: bool = False,
) -> Record:
    return _record(
        "deals",
        id,
        modified,
        title=title,
        owner_id=owner,
        person_id=person,
        org_id=org,
        pipeline_id=1,
        stage_id=stage,
        value=value,
        currency=currency or None,
        status=status,
        expected_close_date=close or None,
        is_archived=archived,
        archive_time=v2_time(modified) if archived else None,
    )


def activity(
    id: int,
    subject: str,
    type: str,
    due: datetime,
    *,
    owner: int,
    modified: datetime,
    done: bool = False,
    person: int | None = None,
    participants: tuple[int, ...] = (),
    deal: int | None = None,
    org: int | None = None,
    note: str = "",
) -> Record:
    return _record(
        "activities",
        id,
        modified,
        subject=subject,
        type=type,
        owner_id=owner,
        done=done,
        due_date=due.astimezone(UTC).strftime("%Y-%m-%d"),
        due_time=due.astimezone(UTC).strftime("%H:%M"),
        duration="01:00",
        person_id=person,
        participants=[
            {"person_id": p, "primary": p == person} for p in (participants or (person,)) if p
        ],
        deal_id=deal,
        org_id=org,
        note=note or None,
        marked_as_done_time=v2_time(modified) if done else None,
    )


def note(
    id: int,
    content: str,
    at: datetime,
    *,
    user: int,
    modified: datetime,
    person: int | None = None,
    deal: int | None = None,
    org: int | None = None,
) -> Record:
    return Record(
        "notes",
        id,
        {
            "id": id,
            "content": content,
            "user_id": user,
            "person_id": person,
            "deal_id": deal,
            "org_id": org,
            "add_time": v1_time(at),
            "update_time": v1_time(modified),
            "active_flag": True,
        },
    )


class PipedriveCrm:
    """One Pipedrive company account's records, by object and id."""

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock
        self._records: dict[str, dict[int, Record]] = {object: {} for object in OBJECTS}
        # Whether the company set up contact sync.
        self.contact_sync = True

    def add(self, *given: Record) -> None:
        """Copies of the records are in the account, so a change here never reaches another
        test's."""
        for record in given:
            self._records[record.object][record.id] = Record(
                record.object, record.id, dict(record.fields)
            )

    def change(self, object: str, id: int, **fields: Any) -> None:
        """Someone (the rep, a teammate) changed the record now, on the clock."""
        record = self._records[object][id]
        record.fields.update(fields)
        now = self._clock()
        record.fields["update_time"] = v1_time(now) if object == "notes" else v2_time(now)

    def get(self, object: str, id: int) -> Record:
        return self._records[object][id]

    def update(self, object: str, id: int, body: Json) -> tuple[int, Json]:
        """v2's update of a deal or person: (status, answer), updated now."""
        record = self._records.get(object, {}).get(id)
        if record is None:
            return 404, {"success": False, "error": f"{object[:-1].title()} not found"}
        if object == "persons" and not self.contact_sync and set(body) & set(CONTACT_SYNC_FIELDS):
            return 403, {
                "success": False,
                "error": "Contact sync fields can't be set without contact sync",
                "errorCode": 403,
            }
        if record.fields.get("is_archived") and set(body) != {"is_archived"}:
            return 403, {
                "success": False,
                "error": "Archived deal can't be edited",
                "code": "ERR_DEAL_ARCHIVED",
                "errorCode": 403,
            }
        stage = body.get("stage_id")
        if stage is not None and stage not in {id for id, *_ in STAGES}:
            return 400, {"success": False, "error": f"Stage with id {stage} not found"}
        self.change(object, id, **body)
        return 200, {"success": True, "data": self._answered(record)}

    def create_person(self, body: Json, *, user: int) -> tuple[int, Json]:
        """The persons POST returns the new record's actual shape and generated ID."""
        identifier = 990000 + len(self._records["persons"]) + 1
        made = person(
            identifier,
            str(body["name"]),
            str(body["emails"][0]["value"]),
            owner=int(body.get("owner_id") or user),
            modified=self._clock(),
        )
        self.add(made)
        return 201, {"success": True, "data": self._answered(made)}

    def add_note(self, body: Json, *, user: int) -> tuple[int, Json]:
        """v1's making of a note by `user` now: (status, answer)."""
        id = 7900 + len(self._records["notes"]) + 1
        now = self._clock()
        self.add(note(id, str(body.get("content") or ""), now, user=user, modified=now,
                      person=body.get("person_id"), deal=body.get("deal_id"),
                      org=body.get("org_id")))  # fmt: skip
        return 201, {"success": True, "data": dict(self._records["notes"][id].fields)}

    def list_v2(
        self, object: str, params: dict[str, str], *, archived: bool = False
    ) -> tuple[int, Json]:
        """A v2 list: (status, answer). Since 2025-07-15 Pipedrive leaves archived deals out of
        `/api/v2/deals`, answering them only from `/api/v2/deals/archived` (`archived`)."""
        found = [
            r
            for r in self._records[object].values()
            if bool(r.fields.get("is_archived")) == archived
        ]
        try:
            since = _when(params["updated_since"]) if "updated_since" in params else None
            until = _when(params["updated_until"]) if "updated_until" in params else None
        except ValueError:
            return 400, {"success": False, "error": "updated_since/until isn't RFC 3339"}
        if "ids" in params:
            ids = [int(i) for i in params["ids"].split(",") if i]
            if len(ids) > _MAX_IDS:
                return 400, {"success": False, "error": "At most 100 ids"}
            found = [r for r in found if r.id in ids]
        if "owner_id" in params:
            found = [r for r in found if r.fields.get("owner_id") == int(params["owner_id"])]
        if "org_id" in params:
            found = [r for r in found if r.fields.get("org_id") == int(params["org_id"])]
        if since is not None:
            found = [r for r in found if _when(r.fields["update_time"]) >= since]
        if until is not None:
            found = [r for r in found if _when(r.fields["update_time"]) < until]
        key = params.get("sort_by", "id")
        found.sort(
            key=lambda r: (_when(r.fields[key]) if key.endswith("_time") else r.fields[key], r.id),
            reverse=params.get("sort_direction", "asc") == "desc",
        )
        offset = _offset(params.get("cursor"))
        limit = min(int(params.get("limit") or 100), _MAX_PAGE)
        page = found[offset : offset + limit]
        more = offset + limit < len(found)
        next_cursor = _cursor(offset + limit) if more else None
        answer = {
            "success": True,
            "data": [self._answered(r) for r in page],
            "additional_data": {"next_cursor": next_cursor},
        }
        return 200, answer

    def _answered(self, record: Record) -> Json:
        """A record as a v2 list answers it: a person without contact sync fields when the
        company has no contact sync."""
        fields = dict(record.fields)
        if record.object == "persons" and not self.contact_sync:
            for name in CONTACT_SYNC_FIELDS:
                fields.pop(name, None)
        return fields

    def search_persons(self, params: dict[str, str]) -> tuple[int, Json]:
        """v2's persons search: (status, answer)."""
        term = params.get("term", "").strip().lower()
        if len(term) < 2:
            return 400, {"success": False, "error": "term must be at least 2 characters"}
        refused = _over_the_search_limit(params)
        if refused is not None:
            return refused
        fields = params.get("fields", "custom_fields,email,notes,phone,name").split(",")
        found: list[Json] = []
        for record in self._records["persons"].values():
            emails = _values(record.fields.get("emails"))
            said = ([str(record.fields["name"])] if "name" in fields else []) + (
                emails if "email" in fields else []
            )
            said += _values(record.fields.get("phones")) if "phone" in fields else []
            if any(term in words.lower() for words in said):
                found.append(self._searched(record, emails))
        limit = int(params.get("limit") or 100)
        answer = {
            "success": True,
            "data": {"items": [{"result_score": 1.0, "item": item} for item in found[:limit]]},
            "additional_data": {"next_cursor": None},
        }
        return 200, answer

    def search_organizations(self, params: dict[str, str]) -> tuple[int, Json]:
        """v2's organizations search, by name: (status, answer)."""
        term = params.get("term", "").strip().lower()
        if len(term) < 2:
            return 400, {"success": False, "error": "term must be at least 2 characters"}
        refused = _over_the_search_limit(params)
        if refused is not None:
            return refused
        fields = params.get("fields", "address,custom_fields,notes,name").split(",")
        found: list[Json] = [
            {
                "id": record.id,
                "type": "organization",
                "name": record.fields["name"],
                "address": None,
                "visible_to": 3,
                "owner": {"id": record.fields["owner_id"]},
                "custom_fields": [],
                "notes": [],
            }
            for record in self._records["organizations"].values()
            if "name" in fields and term in str(record.fields["name"]).lower()
        ]
        limit = int(params.get("limit") or 100)
        answer = {
            "success": True,
            "data": {"items": [{"result_score": 1.0, "item": item} for item in found[:limit]]},
            "additional_data": {"next_cursor": None},
        }
        return 200, answer

    def _searched(self, record: Record, emails: list[str]) -> Json:
        org_id = record.fields.get("org_id")
        org = self._records["organizations"].get(org_id) if org_id is not None else None
        return {
            "id": record.id,
            "type": "person",
            "name": record.fields["name"],
            "phones": _values(record.fields.get("phones")),
            "emails": emails,
            "visible_to": 3,
            "owner": {"id": record.fields["owner_id"]},
            "organization": (
                {"id": org.id, "name": org.fields["name"], "address": None} if org else None
            ),
            "custom_fields": [],
            "notes": [],
        }

    def stages(self) -> Json:
        return {
            "success": True,
            "data": [
                {
                    "id": id,
                    "name": name,
                    "pipeline_id": 1,
                    "deal_probability": chance,
                    "order_nr": order,
                }
                for order, (id, name, chance) in enumerate(STAGES)
            ],  # fmt: skip
            "additional_data": {"next_cursor": None},
        }

    def notes(self, params: dict[str, str]) -> tuple[int, Json]:
        """v1's notes updated from `updated_since`, sorted as `sort` asks, a page from `start`:
        (status, answer)."""
        found = list(self._records["notes"].values())
        if "updated_since" in params:
            if "T" not in params["updated_since"]:
                return 400, {"success": False, "error": "updated_since isn't RFC 3339"}
            since = _when(params["updated_since"])
            found = [r for r in found if _when(r.fields["update_time"]) >= since]
        field, _, direction = params.get("sort", "id ASC").partition(" ")
        found = sorted(
            found,
            key=lambda r: _when(r.fields[field]) if field.endswith("_time") else r.fields[field],
            reverse=direction.upper() == "DESC",
        )
        return 200, _v1_page([dict(r.fields) for r in found], params)

    def recents(self, params: dict[str, str]) -> Json:
        """v1's recents: the records of `items` changed after `since_timestamp`, oldest first.
        Pipedrive's recents keep only the last 30 days, whatever is asked
        (fivetran.com/docs/applications/pipedrive/changelog, January 2025)."""
        since = max(_when(params["since_timestamp"]), self._clock() - timedelta(days=30))
        items = params.get("items", "").split(",")
        changed = [
            r
            for object in OBJECTS
            if object.removesuffix("s") in items
            for r in self._records[object].values()
            if _when(r.fields["update_time"]) > since
        ]
        changed.sort(key=lambda r: _when(r.fields["update_time"]))
        entries = [
            {"item": r.object.removesuffix("s"), "id": r.id, "data": dict(r.fields)}
            for r in changed
        ]
        return _v1_page(entries, params)


def _record(object: str, id: int, modified: datetime, **fields: Any) -> Record:
    stamp = v2_time(modified)
    return Record(object, id, {"id": id, **fields, "add_time": stamp, "update_time": stamp})


def _over_the_search_limit(params: dict[str, str]) -> tuple[int, Json] | None:
    """Pipedrive's searches answer at most 100 a page
    (developers.pipedrive.com/docs/api/v1/Persons#searchPersons)."""
    if int(params.get("limit") or 100) > _MAX_SEARCH:
        return 400, {"success": False, "error": "limit must be at most 100"}
    return None


def _values(items: list[Json] | None) -> list[str]:
    """The values of a person's emails or phones, as Pipedrive's search lists them."""
    return [str(item["value"]) for item in items or []]


def _v1_page(items: list[Json], params: dict[str, str]) -> Json:
    start = int(params.get("start") or 0)
    limit = min(int(params.get("limit") or 100), _MAX_PAGE)
    page = items[start : start + limit]
    more = start + limit < len(items)
    pagination: Json = {"start": start, "limit": limit, "more_items_in_collection": more}
    if more:
        pagination["next_start"] = start + limit
    return {"success": True, "data": page or None, "additional_data": {"pagination": pagination}}


def _when(value: str) -> datetime:
    """A Pipedrive time, v2's or v1's, as a moment."""
    if "T" not in value:
        value = value.replace(" ", "T") + "Z"
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"offset:{offset}".encode()).decode()


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    return int(base64.urlsafe_b64decode(cursor.encode()).decode().removeprefix("offset:"))
