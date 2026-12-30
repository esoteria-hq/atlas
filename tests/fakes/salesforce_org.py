"""What the pretend Salesforce org holds, and how its query and search answer over it: records of
every object Atlas reads (Account, Contact, Lead, Opportunity with its contact roles, Event, Task,
Note, ContentNote with its links, EmailMessage with its relations, and the users who own them and
the opportunity stages), SOQL queries and SOSL searches, and a change the user approved: a record's
fields updated (a stage must be one of the sales process's) and a record made.

    org = SalesforceOrg(clock)
    org.add(contact("003NW0000PRIYA", "priya@acme.com", first="Priya", owner=MAYA, modified=when))
    org.change("Opportunity", "006NW0000PILOT", StageName="Closed Won")   # modified now

Records are made by `account`, `contact`, `lead`, `opportunity`, `event`, `task`, `note`,
`content_note` and `email_message`, each with its Salesforce fields by their API names (`modified`
becomes `SystemModstamp`, and `LastModifiedDate` too). A query answers as Salesforce's does for the
SOQL Atlas sends: the fields asked (a parent's through its relationship, such as `Account.Name`; a
child relationship's records as a subquery, such as `(SELECT ContactId FROM
OpportunityContactRoles)`), `WHERE` with `AND`, `OR`, `NOT`, parentheses, `=`, `!=`, `<`, `<=`, `>`,
`>=` and `IN` (of values, or of a semi-join's one field: `Id IN (SELECT ContentDocumentId FROM
ContentDocumentLink WHERE ...)`), `ORDER BY`, `LIMIT`. A deleted or archived record is answered
only by `queryAll`.
A search (`FIND {words} IN ALL FIELDS RETURNING Contact(...), Lead(... WHERE ...)`) finds the
records whose name or email has a word starting with each word.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

type Json = dict[str, Any]
type Value = str | int | float | bool | datetime | date | None

API_VERSION = "v67.0"
# The most characters of a Lightning note's words its preview holds.
PREVIEW = 255

# Salesforce's default sales process: each stage's probability, whether it is closed, and won.
STAGES: dict[str, tuple[int, bool, bool]] = {
    "Prospecting": (10, False, False),
    "Qualification": (10, False, False),
    "Needs Analysis": (20, False, False),
    "Value Proposition": (50, False, False),
    "Id. Decision Makers": (60, False, False),
    "Perception Analysis": (70, False, False),
    "Proposal/Price Quote": (75, False, False),
    "Negotiation/Review": (90, False, False),
    "Closed Won": (100, True, True),
    "Closed Lost": (0, True, False),
}

# Each parent relationship, by its name, and the field holding the parent's id.
_PARENTS = {"Account": "AccountId", "Owner": "OwnerId", "Opportunity": "OpportunityId"}
# Each child relationship, by the parent object and its name: the child object and the field
# naming the parent.
_CHILDREN = {
    ("Opportunity", "OpportunityContactRoles"): ("OpportunityContactRole", "OpportunityId"),
    ("EmailMessage", "EmailMessageRelations"): ("EmailMessageRelation", "EmailMessageId"),
}


@dataclass
class SObject:
    """One record: its object and its fields by API name (`Id` among them)."""

    type: str
    fields: dict[str, Value]

    @property
    def id(self) -> str:
        return str(self.fields["Id"])


@dataclass(frozen=True)
class Made:
    """A record and the records that hang off it (an opportunity's contact roles)."""

    record: SObject
    children: tuple[SObject, ...] = field(default=())


def salesforce_time(moment: datetime) -> str:
    """A time as Salesforce writes it in a record: UTC, milliseconds, +0000."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000+0000")


def organization(id: str, name: str) -> Made:
    """The org itself, as `SELECT Name FROM Organization` answers it."""
    return Made(SObject("Organization", {"Id": id, "Name": name}))


def user(id: str, name: str, email: str) -> Made:
    """One of the org's users, as a record's `Owner` names them."""
    return Made(SObject("User", {"Id": id, "Name": name, "Email": email}))


def opportunity_stages() -> tuple[Made, ...]:
    """The default sales process's stages, active, as `OpportunityStage` lists them."""
    return tuple(
        Made(
            SObject(
                "OpportunityStage",
                {
                    "Id": f"01JNW00000STG{n:02d}AAA",
                    "ApiName": name,
                    "MasterLabel": name,
                    "IsActive": True,
                    "SortOrder": n,
                    "IsClosed": closed,
                    "IsWon": won,
                    "DefaultProbability": probability,
                },
            )
        )  # fmt: skip
        for n, (name, (probability, closed, won)) in enumerate(STAGES.items())
    )


def account(
    id: str,
    name: str,
    *,
    modified: datetime,
    website: str = "",
    industry: str = "",
    employees: int | None = None,
    type: str = "",
    owner: str = "",
) -> Made:
    return _made("Account", id, modified, Name=name, Website=website, Industry=industry,
                 NumberOfEmployees=employees, Type=type, OwnerId=owner)  # fmt: skip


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
    account: str = "",
    owner: str = "",
) -> Made:
    return _made("Contact", id, modified, Email=email, FirstName=first, LastName=last,
                 Title=title, Phone=phone, MobilePhone=mobile, AccountId=account,
                 OwnerId=owner)  # fmt: skip


def lead(
    id: str,
    email: str,
    *,
    modified: datetime,
    first: str = "",
    last: str = "",
    title: str = "",
    company: str = "",
    website: str = "",
    phone: str = "",
    owner: str = "",
    converted: bool = False,
) -> Made:
    return _made("Lead", id, modified, Email=email, FirstName=first, LastName=last, Title=title,
                 Company=company, Website=website, Phone=phone, OwnerId=owner,
                 IsConverted=converted)  # fmt: skip


def opportunity(
    id: str,
    name: str,
    stage: str,
    *,
    modified: datetime,
    amount: float | None = None,
    close: date | None = None,
    account: str = "",
    owner: str = "",
    roles: tuple[tuple[str, str], ...] = (),
) -> Made:
    """An opportunity at a stage of the default sales process; `roles` are its contact roles,
    (contact id, role), the first one primary."""
    probability, closed, won = STAGES[stage]
    made = _made("Opportunity", id, modified, Name=name, StageName=stage, IsClosed=closed,
                 IsWon=won, Probability=probability, Amount=amount, CloseDate=close,
                 AccountId=account, OwnerId=owner)  # fmt: skip
    children = tuple(
        SObject(
            "OpportunityContactRole",
            {
                "Id": f"00K{id[3:]}{n}",
                "OpportunityId": id,
                "ContactId": contact_id,
                "Role": role,
                "IsPrimary": n == 0,
                "SystemModstamp": modified,
            },
        )  # fmt: skip
        for n, (contact_id, role) in enumerate(roles)
    )
    return Made(made.record, children)


def event(
    id: str,
    subject: str,
    start: datetime,
    end: datetime,
    *,
    modified: datetime,
    who: str = "",
    what: str = "",
    owner: str = "",
    description: str = "",
    archived: bool = False,
) -> Made:
    return _made("Event", id, modified, Subject=subject, StartDateTime=start, EndDateTime=end,
                 WhoId=who, WhatId=what, OwnerId=owner, Description=description,
                 IsArchived=archived)  # fmt: skip


def task(
    id: str,
    subject: str,
    *,
    modified: datetime,
    completed: datetime | None = None,
    subtype: str = "Task",
    type: str = "",
    call_type: str = "",
    closed: bool = True,
    who: str = "",
    what: str = "",
    owner: str = "",
    description: str = "",
    archived: bool = False,
) -> Made:
    """A task, completed at `completed` when it is closed; `type` is its Type picklist's value
    (Call, Email, Meeting, Other)."""
    return _made("Task", id, modified, Subject=subject, TaskSubtype=subtype, Type=type,
                 CallType=call_type,
                 Status="Completed" if closed else "Not Started", IsClosed=closed,
                 CompletedDateTime=completed if closed else None,
                 ActivityDate=(completed or modified).date(), CreatedDate=modified, WhoId=who,
                 WhatId=what, OwnerId=owner, Description=description,
                 IsArchived=archived)  # fmt: skip


def note(
    id: str, title: str, body: str, *, modified: datetime, parent: str, owner: str = ""
) -> Made:
    return _made("Note", id, modified, Title=title, Body=body, ParentId=parent, OwnerId=owner,
                 CreatedDate=modified)  # fmt: skip


def content_note(
    id: str,
    title: str,
    text: str,
    *,
    modified: datetime,
    owner: str = "",
    linked: tuple[str, ...] = (),
) -> Made:
    """A note made in Lightning, linked to each record of `linked` (and its owner): its words as
    its latest version's body (HTML, a paragraph a line) and the first `PREVIEW` characters of
    them as its preview."""
    version = f"068{id[3:]}"
    made = _made("ContentNote", id, modified, Title=title, TextPreview=text[:PREVIEW],
                 LatestPublishedVersionId=version, OwnerId=owner,
                 CreatedDate=modified)  # fmt: skip
    body = "".join(f"<p>{line}</p>" for line in text.splitlines())
    links = tuple(
        SObject("ContentDocumentLink",
                {"Id": f"06A{id[3:]}{n}", "ContentDocumentId": id, "LinkedEntityId": entity})
        for n, entity in enumerate((*linked, owner) if owner else linked)
    )  # fmt: skip
    latest = SObject("ContentVersion", {"Id": version, "ContentDocumentId": id,
                                        "VersionData": body})  # fmt: skip
    return Made(made.record, (*links, latest))


def email_message(
    id: str,
    subject: str,
    at: datetime,
    *,
    modified: datetime,
    sender: str,
    to: tuple[str, ...],
    sender_name: str = "",
    incoming: bool = False,
    text: str = "",
    related_to: str = "",
    created_by: str = "",
    relations: tuple[str, ...] = (),
    message_id: str = "",
) -> Made:
    """An email logged in Salesforce, related to the contacts, leads and users of `relations`;
    `message_id` is its RFC Message-ID (`MessageIdentifier`), null when not given."""
    made = _made("EmailMessage", id, modified, Subject=subject, MessageDate=at,
                 FromAddress=sender, FromName=sender_name, ToAddress="; ".join(to),
                 CcAddress="", Incoming=incoming, TextBody=text, RelatedToId=related_to,
                 CreatedById=created_by,
                 MessageIdentifier=message_id or None)  # fmt: skip
    children = tuple(
        SObject("EmailMessageRelation",
                {"Id": f"0EM{id[3:]}{n}", "EmailMessageId": id, "RelationId": relation})
        for n, relation in enumerate(relations)
    )  # fmt: skip
    return Made(made.record, children)


class SalesforceOrg:
    """One org's records by id, and its query and search."""

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock
        self._records: dict[str, SObject] = {}
        self._made = 0

    def add(self, *given: Made) -> None:
        """Copies of the records (and those hanging off them) are in the org, so a change here
        never reaches another test's."""
        for made in given:
            for record in (made.record, *made.children):
                self._records[record.id] = SObject(record.type, dict(record.fields))

    def change(self, type: str, id: str, **fields: Value) -> None:
        """Someone (a teammate, a flow) changed the record now, on the clock. A stage brings its
        probability, closed and won along."""
        record = self._records[id]
        assert record.type == type, f"{id} is a {record.type}"
        record.fields.update(fields)
        stage = fields.get("StageName")
        if isinstance(stage, str):
            probability, closed, won = STAGES[stage]
            record.fields.update(Probability=probability, IsClosed=closed, IsWon=won)
        record.fields["SystemModstamp"] = record.fields["LastModifiedDate"] = self._clock()

    def get(self, id: str) -> SObject:
        return self._records[id]

    def records_of(self, type: str) -> list[SObject]:
        """The records of `type` a plain query sees (none deleted or archived)."""
        return [r for r in self._records.values() if r.type == type and not _hidden(r)]

    def update(self, type: str, id: str, fields: Json) -> Json | None:
        """Salesforce's update of one record's fields, as a change the user approved sends them:
        None when done, else its refusal (a stage the sales process lacks)."""
        record = self._records.get(id)
        if record is None or record.type != type:
            return {"message": "Provided external ID field does not exist or is not accessible",
                    "errorCode": "NOT_FOUND", "fields": []}  # fmt: skip
        stage = fields.get("StageName")
        if stage is not None and stage not in STAGES:
            return {"message": f"Stage: bad value for restricted picklist field: {stage}",
                    "errorCode": "INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST",
                    "fields": ["StageName"]}  # fmt: skip
        held = {k: date.fromisoformat(v) if k.endswith("Date") and isinstance(v, str) else v
                for k, v in fields.items()}  # fmt: skip
        self.change(type, id, **held)
        return None

    def create(self, type: str, fields: Json, *, owner: str) -> str:
        """A record of `type` made by `owner` now, holding `fields`; its id."""
        self._made += 1
        prefix = {"Note": "002", "Contact": "003"}.get(type, "a0X")
        id = f"{prefix}NW{self._made:010d}AAA"
        now = self._clock()
        if type == "Contact":
            fields = {
                **fields,
                "Name": " ".join(
                    str(fields.get(key) or "") for key in ("FirstName", "LastName")
                ).strip(),
            }
        self._records[id] = SObject(type, {"Id": id, **fields, "OwnerId": owner,
                                           "CreatedDate": now, "SystemModstamp": now,
                                           "LastModifiedDate": now})  # fmt: skip
        return id

    def query(self, soql: str, *, every: bool) -> list[Json]:
        """The records `soql` asks for, as Salesforce answers them; `every` (queryAll) takes in
        deleted and archived records too. Raises SoqlError for what it can't read."""
        parsed = _Parser(soql).query()
        rows = [
            r
            for r in self._records.values()
            if r.type == parsed.object
            and (every or not _hidden(r))
            and _holds(self, r, parsed.where)
        ]
        rows = _ordered(self, rows, parsed.order)
        if parsed.limit is not None:
            rows = rows[: parsed.limit]
        return [self._shown(row, parsed) for row in rows]

    def search(self, sosl: str) -> list[Json]:
        """The records a SOSL search finds, each object's in the order it names them."""
        match = re.fullmatch(r"FIND \{(.*?)\} IN ALL FIELDS RETURNING (.*)", sosl, re.DOTALL)
        if match is None:
            raise SoqlError(f"the pretend Salesforce can't search {sosl!r}")
        words = [w for w in re.split(r"[\s*]+", re.sub(r"\\(.)", r"\1", match[1]).lower()) if w]
        found: list[Json] = []
        for object, inside in re.findall(r"(\w+)\(([^()]*)\)", match[2]):
            inside, _, limit = inside.partition(" LIMIT ")
            fields, _, where = inside.partition(" WHERE ")
            soql = f"SELECT {fields} FROM {object}" + (f" WHERE {where}" if where else "")
            shown = [
                row
                for row in self.query(soql, every=False)
                if _found_by(self._records[str(row["Id"])], words)
            ]
            found += shown[: int(limit)] if limit else shown
        return found

    def parent(self, record: SObject, relationship: str) -> SObject | None:
        parent_id = record.fields.get(_PARENTS.get(relationship, f"{relationship}Id"))
        return self._records.get(str(parent_id)) if parent_id else None

    def children(self, record: SObject, relationship: str) -> list[SObject]:
        child, field_name = _CHILDREN[(record.type, relationship)]
        return [
            r
            for r in self._records.values()
            if r.type == child and r.fields.get(field_name) == record.id
        ]

    def _shown(self, record: SObject, parsed: "_Query") -> Json:
        shown: Json = {"attributes": _attributes(record)}
        for item in parsed.fields:
            if isinstance(item, _Query):
                rows = [
                    r for r in self.children(record, item.object) if _holds(self, r, item.where)
                ]
                rows = _ordered(self, rows, item.order)
                shown[item.object] = (
                    {"totalSize": len(rows), "done": True,
                     "records": [self._shown(r, item) for r in rows]}
                    if rows
                    else None
                )  # fmt: skip
                continue
            relationship, _, name = item.rpartition(".")
            if not relationship:
                shown[name] = _json(record.fields.get(name))
                continue
            parent = self.parent(record, relationship)
            if parent is None:
                shown[relationship] = None
                continue
            into = shown.setdefault(relationship, {"attributes": _attributes(parent)})
            into[name] = _json(parent.fields.get(name))
        return shown


class SoqlError(ValueError):
    """A query or search the pretend Salesforce can't read (Salesforce's MALFORMED_QUERY)."""


@dataclass(frozen=True)
class _Query:
    # A subquery's `object` is its child relationship's name.
    object: str
    fields: list["str | _Query"]
    where: Any
    order: list[tuple[str, bool]]
    limit: int | None


_TOKEN = re.compile(
    r"\s*(?:(?P<datetime>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)|(?P<date>\d{4}-\d\d-\d\d)"
    r"|(?P<number>\d+(?:\.\d+)?)|(?P<string>'(?:\\.|[^'\\])*')|(?P<op><=|>=|!=|<>|[=<>(),])"
    r"|(?P<word>[A-Za-z_][\w.]*))"
)


class _Parser:
    def __init__(self, text: str) -> None:
        self.tokens: list[tuple[str, str]] = []
        position = 0
        text = text.strip()
        while position < len(text):
            match = _TOKEN.match(text, position)
            if match is None or match.end() == position:
                raise SoqlError(f"unexpected {text[position : position + 20]!r}")
            kind = match.lastgroup or ""
            self.tokens.append((kind, match[kind]))
            position = match.end()
        self.at = 0

    def query(self) -> _Query:
        self.expect("SELECT")
        fields: list[str | _Query] = []
        while True:
            if self.take("("):
                fields.append(self.query())
                self.expect(")")
            else:
                fields.append(self.word())
            if not self.take(","):
                break
        self.expect("FROM")
        object = self.word()
        where = self.condition() if self.take("WHERE") else None
        order: list[tuple[str, bool]] = []
        if self.take("ORDER"):
            self.expect("BY")
            while True:
                name = self.word()
                descending = bool(self.take("DESC"))
                if not descending:
                    self.take("ASC")
                order.append((name, descending))
                if not self.take(","):
                    break
        limit = int(self.next()[1]) if self.take("LIMIT") else None
        return _Query(object, fields, where, order, limit)

    def condition(self) -> Any:
        left = self.conjunction()
        while self.take("OR"):
            left = ("or", left, self.conjunction())
        return left

    def conjunction(self) -> Any:
        left = self.unary()
        while self.take("AND"):
            left = ("and", left, self.unary())
        return left

    def unary(self) -> Any:
        if self.take("NOT"):
            return ("not", self.unary())
        if self.take("("):
            inside = self.condition()
            self.expect(")")
            return inside
        name = self.word()
        negated = bool(self.take("NOT"))
        if self.take("IN"):
            self.expect("(")
            if self.at < len(self.tokens) and self.tokens[self.at][1].upper() == "SELECT":
                inner = self.query()
                self.expect(")")
                joined = ("joined", name, inner)
                return ("not", joined) if negated else joined
            values = [self.value()]
            while self.take(","):
                values.append(self.value())
            self.expect(")")
            return ("not", ("in", name, values)) if negated else ("in", name, values)
        kind, op = self.next()
        if kind != "op":
            raise SoqlError(f"expected an operator after {name}, not {op!r}")
        return ("compare", name, "!=" if op == "<>" else op, self.value())

    def value(self) -> Value:
        kind, text = self.next()
        if kind == "string":
            return re.sub(r"\\(.)", r"\1", text[1:-1])
        if kind == "datetime":
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        if kind == "date":
            return date.fromisoformat(text)
        if kind == "number":
            return float(text) if "." in text else int(text)
        if kind == "word" and text.lower() in ("true", "false", "null"):
            return {"true": True, "false": False, "null": None}[text.lower()]
        raise SoqlError(f"unexpected value {text!r}")

    def word(self) -> str:
        kind, text = self.next()
        if kind != "word":
            raise SoqlError(f"expected a name, not {text!r}")
        return text

    def next(self) -> tuple[str, str]:
        if self.at >= len(self.tokens):
            raise SoqlError("the query ends too soon")
        self.at += 1
        return self.tokens[self.at - 1]

    def take(self, text: str) -> bool:
        if self.at < len(self.tokens) and self.tokens[self.at][1].upper() == text.upper():
            self.at += 1
            return True
        return False

    def expect(self, text: str) -> None:
        if not self.take(text):
            raise SoqlError(f"expected {text}")


def _holds(org: SalesforceOrg, record: SObject, condition: Any) -> bool:
    if condition is None:
        return True
    match condition[0]:
        case "and":
            return _holds(org, record, condition[1]) and _holds(org, record, condition[2])
        case "or":
            return _holds(org, record, condition[1]) or _holds(org, record, condition[2])
        case "not":
            return not _holds(org, record, condition[1])
        case "in":
            return _value(org, record, condition[1]) in condition[2]
        case "joined":
            _, name, inner = condition
            [field] = inner.fields
            assert isinstance(field, str), "a semi-join selects one field"
            selected = {_value(org, r, field) for r in org.records_of(inner.object)
                        if _holds(org, r, inner.where)}  # fmt: skip
            return _value(org, record, name) in selected
        case _:
            _, name, op, wanted = condition
            have = _value(org, record, name)
            if op == "=":
                return have == wanted
            if op == "!=":
                return have != wanted
            if have is None or wanted is None:
                return False
            left, right = _comparable(have), _comparable(wanted)
            return {"<": left < right, "<=": left <= right, ">": left > right,
                    ">=": left >= right}[op]  # fmt: skip


def _value(org: SalesforceOrg, record: SObject, name: str) -> Value:
    relationship, _, field_name = name.rpartition(".")
    if relationship:
        parent = org.parent(record, relationship)
        return parent.fields.get(field_name) if parent else None
    value = record.fields.get(field_name)
    return False if value is None and field_name.startswith("Is") else value


def _comparable(value: Value) -> Any:
    if isinstance(value, datetime):
        return value.timestamp()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC).timestamp()
    return value


def _sort_key(org: SalesforceOrg, record: SObject, name: str) -> tuple[bool, Any]:
    value = _value(org, record, name)
    if value is None:
        return (True, 0)
    return (False, _comparable(value))


def _ordered(
    org: SalesforceOrg, rows: list[SObject], order: list[tuple[str, bool]]
) -> list[SObject]:
    for name, descending in reversed(order):
        rows = sorted(
            rows,
            key=lambda r, field=name: _sort_key(org, r, field),
            reverse=descending,
        )
    return rows


def _hidden(record: SObject) -> bool:
    return bool(record.fields.get("IsDeleted") or record.fields.get("IsArchived"))


def _found_by(record: SObject, words: list[str]) -> bool:
    fields = record.fields
    said = " ".join(str(fields.get(k) or "") for k in ("FirstName", "LastName", "Email", "Company"))
    have = [w for w in re.split(r"[^\w@.]+", said.lower()) if w]
    return bool(words) and all(any(h.startswith(w) for h in have) for w in words)


def _attributes(record: SObject) -> Json:
    return {
        "type": record.type,
        "url": f"/services/data/{API_VERSION}/sobjects/{record.type}/{record.id}",
    }


def _json(value: Value) -> object:
    if isinstance(value, datetime):
        return salesforce_time(value)
    if isinstance(value, date):
        return value.isoformat()
    return None if value == "" else value


def _made(type: str, id: str, modified: datetime, **fields: Value) -> Made:
    kept: dict[str, Value] = {"Id": id, **fields}
    kept["SystemModstamp"] = kept["LastModifiedDate"] = modified
    return Made(SObject(type, kept))
