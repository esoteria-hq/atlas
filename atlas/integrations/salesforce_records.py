"""Salesforce's records as every CRM's are read (`crm_types`): the objects Atlas reads in
Salesforce, in order, the SOQL (and SOSL) each is read by, and each record in the shared shapes
(old Atlas's crm/salesforce-import.ts mapping).

People are Contacts and unconverted Leads (a converted lead already is a contact); companies are
Accounts, by their website; deals are Opportunities, with the contacts their contact roles name
(the primary first). A contact at an Account typed Customer is a client, and so is everyone on a
won opportunity; everyone on an open one is a prospect. Activity is the rep's own Events and
completed Tasks (a call as a call, an email logged as a task not at all, since its description is
the email's body, and any other as a note of what was done; a teammate's meeting or call wasn't
the rep's), Notes and Lightning notes (ContentNote) whoever wrote them, and the emails the rep
logged (EmailMessage). Salesforce marks no Event completed, so an Event is scheduling
context, as a calendar's meeting is: it never proves a meeting held, however long ago it ended
(old Atlas's ADR-2046). Tasks and Events are read with queryAll, since Salesforce archives old
ones out of plain queries.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from urllib.parse import urlsplit

from atlas.integrations.crm_types import (
    ActivityKind,
    CrmActivity,
    CrmCompany,
    CrmDeal,
    CrmKind,
    CrmObject,
    CrmPerson,
    CrmRecord,
    Outcome,
    ReadIn,
    ladder_stage,
)
from atlas.integrations.json_shapes import json_list, json_object
from atlas.integrations.mail_text import html_to_text
from atlas.integrations.mail_types import MailAddress
from atlas.integrations.salesforce import soql_text, soql_time

# What Atlas reads in Salesforce, in order: accounts before the people at them, people before the
# opportunities they are on, all of them before the activity on them.
OBJECTS: tuple[CrmObject, ...] = (
    CrmObject("Account", "company", "account"),
    CrmObject("Contact", "person", "contact"),
    CrmObject("Lead", "person", "lead"),
    CrmObject("Opportunity", "deal", "opportunity"),
    CrmObject("Event", "activity", "event"),
    CrmObject("Task", "activity", "task"),
    CrmObject("Note", "activity", "note"),
    CrmObject("ContentNote", "activity", "note"),
    CrmObject("EmailMessage", "activity", "email"),
)


@dataclass(frozen=True)
class _Asked:
    """How an object's records are asked for: the fields (comma-separated), the field that says
    when one last changed, the field naming whose it is when only the rep's are read (None:
    whoever's), what every record read must be, whether deleted and archived ones are asked too
    (queryAll), what else, changed since, has a record read again with what changed: its
    account's last change (a contact, whose customer type is its account's), and, for an object
    read only on the records read in, how a query names them (`{ids}`, quoted) and the most
    records a page of it holds."""

    fields: str
    owner: str | None = "OwnerId"
    stamp: str = "SystemModstamp"
    where: str = ""
    every: bool = False
    also: str | None = None
    on: str | None = None
    page: int = 2000


_ASKED: dict[str, _Asked] = {
    "Account": _Asked("Id, Name, Website, Industry, NumberOfEmployees, Type, OwnerId"),
    "Contact": _Asked(
        "Id, Email, FirstName, LastName, Title, Phone, MobilePhone, AccountId, Account.Name,"
        " Account.Type, OwnerId",
        also="Account.SystemModstamp",
    ),
    "Lead": _Asked(
        "Id, Email, FirstName, LastName, Title, Company, Phone, MobilePhone, OwnerId",
        where="IsConverted = false",
    ),
    "Opportunity": _Asked(
        "Id, Name, StageName, IsClosed, IsWon, Probability, Amount, CloseDate, NextStep, AccountId,"
        " OwnerId, (SELECT ContactId FROM OpportunityContactRoles ORDER BY IsPrimary DESC)"
    ),
    # A teammate's meeting, call or email wasn't the rep's, so only the rep's are read.
    "Event": _Asked(
        "Id, Subject, Description, StartDateTime, EndDateTime, WhoId, WhatId, OwnerId",
        where="IsDeleted = false",
        every=True,
    ),
    "Task": _Asked(
        "Id, Subject, Description, TaskSubtype, Type, CallType, CompletedDateTime, ActivityDate,"
        " WhoId, WhatId, OwnerId",
        where="IsDeleted = false AND IsClosed = true",
        every=True,
    ),
    # Notes whoever wrote them (a teammate's note on the rep's record is still what the rep's
    # team knows), but only on the records read in.
    "Note": _Asked(
        "Id, Title, Body, ParentId, OwnerId, CreatedDate", owner=None, on="ParentId IN ({ids})"
    ),
    # A page of Lightning notes is small: each one's whole words are a request of their own.
    "ContentNote": _Asked(
        "Id, Title, TextPreview, LatestPublishedVersionId, OwnerId, CreatedDate",
        owner=None,
        stamp="LastModifiedDate",
        on="Id IN (SELECT ContentDocumentId FROM ContentDocumentLink"
        " WHERE LinkedEntityId IN ({ids}))",
        page=25,
    ),
    "EmailMessage": _Asked(
        "Id, Subject, TextBody, FromAddress, FromName, ToAddress, CcAddress, Incoming,"
        " MessageDate, MessageIdentifier, RelatedToId, CreatedById,"
        " (SELECT RelationId FROM EmailMessageRelations)",
        owner="CreatedById",
    ),
}

# How a lead's id starts (a contact's starts 003).
_LEAD = "00Q"
# The most record ids one query names: its address stays well under the 16,000-odd characters
# Salesforce's REST API takes.
IDS_AT_ONCE = 200
# The objects whose records are linked to others by ContentDocumentLink (Lightning notes), and
# whose whole words are their latest version's body, read beside each (`in_full`): a query
# answers only a preview of them.
LINKED = frozenset({"ContentNote"})

# Each record's id prefix, as the kind of record it is in the Rolodex.
_PREFIXES: dict[str, CrmKind] = {"003": "person", "00Q": "person", "001": "company", "006": "deal"}


def soql(
    object: CrmObject,
    *,
    rep: str,
    since: float,
    until: float | None,
    newest_first: bool,
    on: tuple[str, ...] = (),
    after: str | None = None,
) -> str:
    """The query for `object`'s records last changed from `since` to `until` (None: up to now),
    the rep's own where only theirs are read, newest or oldest first; for an object read only on
    the records read in (`on_records`), those on the records of `on` (at most `IDS_AT_ONCE`), a
    page at a time from `after` (`next_after`'s)."""
    asked = _ASKED[object.name]
    conditions = [asked.where] if asked.where else []
    if asked.owner is not None:
        conditions.append(f"{asked.owner} = {soql_text(rep)}")
    if asked.on is not None:
        conditions.append(asked.on.format(ids=", ".join(map(soql_text, on))))
    earliest = soql_time(since)
    changed = f"{asked.stamp} >= {earliest}"
    if until is not None:
        # Whole seconds: the edge's records are read again, which is harmless.
        changed += f" AND {asked.stamp} <= {soql_time(until + 1)}"
    elif asked.also:
        changed = f"({changed} OR {asked.also} >= {earliest})"
    conditions.append(changed)
    if after is not None:
        # The page after the last record read: Salesforce keeps these stamps to the second, so a
        # stamp and an id say exactly where it was.
        stamp, last = json.loads(after)
        beyond, at, id = "<" if newest_first else ">", soql_time(stamp), soql_text(last)
        conditions.append(
            f"({asked.stamp} {beyond} {at} OR ({asked.stamp} = {at} AND Id {beyond} {id}))"
        )
    order = "DESC" if newest_first else "ASC"
    limit = f" LIMIT {asked.page}" if asked.on is not None else ""
    return (
        f"SELECT {_fields(asked)} FROM {object.name}"
        f" WHERE {' AND '.join(conditions)} ORDER BY {asked.stamp} {order}, Id {order}{limit}"
    )


def on_records(object: CrmObject) -> bool:
    """Whether `object` is read only on the records read in, a page at a time by `next_after`."""
    return _ASKED[object.name].on is not None


def lists_on(on: ReadIn) -> list[tuple[str, ...]]:
    """The people and deals of `on`, as the lists of ids that queries name a few at a time."""
    ids = (*on.people, *on.deals)
    return [ids[start : start + IDS_AT_ONCE] for start in range(0, len(ids), IDS_AT_ONCE)]


def next_after(object: CrmObject, found: list[dict[str, Any]]) -> str | None:
    """Where the page after `found` (a page of an object read only on the records read in)
    starts; None when it was the last."""
    asked = _ASKED[object.name]
    if len(found) < asked.page:
        return None
    return after_record(object, found[-1])


def after_record(object: CrmObject, last: dict[str, Any]) -> str:
    """A durable stamp-and-id boundary after a record, independent of query-locator expiry."""
    return json.dumps(
        [
            _seconds(str(last.get(_ASKED[object.name].stamp) or "")),
            str(last.get("Id") or ""),
        ]
    )


def fields(object: CrmObject) -> str:
    """The fields reading asks of `object`'s records, as a SOQL field list."""
    return _fields(_ASKED[object.name])


def every(object: CrmObject) -> bool:
    """Whether `object` is asked with queryAll, which takes in archived records."""
    return _ASKED[object.name].every


def by_id(kind: CrmKind, ids: list[str]) -> list[tuple[CrmObject, str]]:
    """The queries for the people or companies of `ids`, whoever owns them, each with its object:
    accounts for companies; contacts, and leads by their ids, for people."""
    wanted = ("Account",) if kind == "company" else ("Contact", "Lead")
    asked: list[tuple[CrmObject, str]] = []
    for object in (o for o in OBJECTS if o.name in wanted):
        mine = [i for i in ids if (i.startswith(_LEAD)) == (object.name == "Lead")]
        if mine:
            listed = ", ".join(map(soql_text, mine))
            fields = _fields(_ASKED[object.name])
            asked.append((object, f"SELECT {fields} FROM {object.name} WHERE Id IN ({listed})"))
    return asked


def search(words: str, limit: int) -> str:
    """The SOSL search for the contacts and unconverted leads `words` fit (words already
    escaped), at most `limit` of each."""
    contact, lead = (_fields(_ASKED[name]) for name in ("Contact", "Lead"))
    return (
        f"FIND {{{words}}} IN ALL FIELDS RETURNING Contact({contact} LIMIT {limit}),"
        f" Lead({lead} WHERE IsConverted = false LIMIT {limit})"
    )


def object_of(found: dict[str, Any]) -> CrmObject:
    """The object a search's record is of, as its attributes say (a contact, unless a lead)."""
    type = str(json_object(found.get("attributes")).get("type") or "")
    named = type if type == "Lead" else "Contact"
    return next(o for o in OBJECTS if o.name == named)


def version(found: dict[str, Any]) -> str:
    """The id of a Lightning note's latest version, whose body is its whole words; "" when the
    query didn't say."""
    return str(found.get("LatestPublishedVersionId") or "")


def in_full(found: dict[str, Any], body: bytes) -> dict[str, Any]:
    """A Lightning note as its query answered it, with its whole words: its latest version's
    `body` (HTML) as plain lines, read in place of the preview."""
    words = html_to_text(body.decode("utf-8", errors="replace"))
    lines = (line.strip() for line in words.splitlines())
    return {**found, "Content": "\n".join(line for line in lines if line)}


def links(ids: list[str]) -> str:
    """The query for what each of these Lightning notes is linked to."""
    listed = ", ".join(map(soql_text, ids))
    return (
        "SELECT ContentDocumentId, LinkedEntityId FROM ContentDocumentLink"
        f" WHERE ContentDocumentId IN ({listed})"
    )


def record(
    object: CrmObject,
    found: dict[str, Any],
    *,
    rep: str,
    linked: dict[str, tuple[str, ...]],
) -> CrmRecord | None:
    """One Salesforce record (a query's) as every CRM's are read; `linked` holds what each
    Lightning note is linked to. None for one Atlas doesn't read (a note with no words)."""

    def text(name: str) -> str:
        value = found.get(name)
        return "" if value is None else str(value).strip()

    changed = _seconds(text(_ASKED[object.name].stamp)) or 0.0
    owner = _ASKED[object.name].owner or "OwnerId"
    rep_owns = bool(rep) and text(owner) == rep
    id = text("Id")
    match object.name:
        case "Account":
            return _company(id, text, rep_owns, changed)
        case "Contact" | "Lead":
            return _person(object, found, text, rep_owns, changed)
        case "Opportunity":
            return _deal(found, text, rep_owns, changed)
        case "Task" if _is_email(text):
            # An email logged as a task: its description is the email's body, which Atlas never
            # keeps; the mailbox's copy (or its EmailMessage) is the email.
            return None
        case _:
            kind, outcome, direction = _what_happened(object, text)
            return _activity(
                object, found, text, linked.get(id, ()), kind, outcome, direction, rep_owns, changed
            )


type _Text = Callable[[str], str]


def _company(id: str, text: _Text, rep_owns: bool, changed: float) -> CrmCompany:
    website = text("Website")
    host = urlsplit(website if "//" in website else f"//{website}").hostname or ""
    employees = text("NumberOfEmployees")
    return CrmCompany(
        id=id,
        name=text("Name"),
        domains=(host.lower().removeprefix("www."),) if host else (),
        website=website,
        industry=text("Industry"),
        headcount=employees if employees.isdigit() else "",
        linkedin="",
        rep_owns=rep_owns,
        changed_at=changed,
    )


def _person(
    object: CrmObject, found: dict[str, Any], text: _Text, rep_owns: bool, changed: float
) -> CrmPerson:
    at = json_object(found.get("Account"))
    account = text("AccountId")
    email = text("Email").lower()
    return CrmPerson(
        id=text("Id"),
        emails=(email,) if "@" in email else (),
        name=" ".join(part for part in (text("FirstName"), text("LastName")) if part),
        title=text("Title"),
        phones=tuple(p for p in (text("Phone"), text("MobilePhone")) if p),
        linkedin="",
        company=str(at.get("Name") or "") if object.name == "Contact" else text("Company"),
        companies=(account,) if account else (),
        customer="customer" in str(at.get("Type") or "").lower(),
        rep_owns=rep_owns,
        changed_at=changed,
    )


def _deal(found: dict[str, Any], text: _Text, rep_owns: bool, changed: float) -> CrmDeal:
    roles = json_list(json_object(found.get("OpportunityContactRoles")).get("records"))
    people = (str(json_object(role).get("ContactId") or "") for role in roles)
    closed, won = found.get("IsClosed") is True, found.get("IsWon") is True
    chance = found.get("Probability")
    account = text("AccountId")
    stage = text("StageName")
    proves: Literal["client", "prospect"] | None = (
        "client" if won else None if closed else "prospect"
    )
    return CrmDeal(
        id=text("Id"),
        name=text("Name") or f"Salesforce opportunity {text('Id')}",
        stage=ladder_stage(
            stage,
            closed=closed,
            won=won,
            probability=float(chance) / 100 if isinstance(chance, int | float) else None,
        ),
        stage_label=stage,
        amount=_amount(found.get("Amount")),
        currency="",
        close_date=text("CloseDate"),
        people=tuple(dict.fromkeys(p for p in people if p)),
        companies=(account,) if account else (),
        rep_owns=rep_owns,
        changed_at=changed,
        proves=proves,
        next_step=text("NextStep"),
    )


def _what_happened(
    object: CrmObject, text: _Text
) -> tuple[ActivityKind, Outcome, Literal["out", "in", "none"]]:
    """What kind of activity the record is, what became of it, and who reached whom."""
    match object.name:
        case "Event":
            # Salesforce marks no Event completed, so one never proves a meeting held, however
            # long ago it ended (old Atlas's ADR-2046): it is the calendar's kind of meeting.
            return "meeting", "scheduled", "none"
        case "Task" if text("TaskSubtype") == "Call":
            return "call", "completed", "in" if text("CallType") == "Inbound" else "out"
        case "EmailMessage":
            return "email", "completed", "in" if text("Incoming").lower() == "true" else "out"
        case _:
            return "note", "completed", "none"


def _is_email(text: _Text) -> bool:
    """Whether a task is an email logged as one: its subtype or type says Email, or its subject
    starts "Email:" as Salesforce's email logging writes it."""
    return (
        text("TaskSubtype") in ("Email", "ListEmail")
        or text("Type").lower() == "email"
        or text("Subject").lower().startswith("email:")
    )


def _activity(
    object: CrmObject,
    found: dict[str, Any],
    text: _Text,
    linked: tuple[str, ...],
    kind: ActivityKind,
    outcome: Outcome,
    direction: Literal["out", "in", "none"],
    rep_owns: bool,
    changed: float,
) -> CrmActivity | None:
    relations = json_list(json_object(found.get("EmailMessageRelations")).get("records"))
    on = [
        text("WhoId"),
        text("WhatId"),
        text("ParentId"),
        text("RelatedToId"),
        *linked,
        *(str(json_object(r).get("RelationId") or "") for r in relations),
    ]
    by_kind = {kind: tuple(dict.fromkeys(i for i in on if _PREFIXES.get(i[:3]) == kind))
               for kind in ("person", "deal", "company")}  # fmt: skip
    subject, words = _words(object, text)
    if kind == "note" and not words:
        return None
    sender = MailAddress(text("FromAddress").lower(), text("FromName")) if kind == "email" else None
    return CrmActivity(
        id=text("Id"),
        kind=kind,
        at=_when(object, text) or changed,
        subject=subject,
        text=words,
        direction=direction,
        outcome=outcome,
        people=by_kind["person"],
        deals=by_kind["deal"],
        companies=by_kind["company"],
        sender=sender if sender and sender.address else None,
        to=_addresses(text("ToAddress")),
        cc=_addresses(text("CcAddress")),
        rep_owns=rep_owns,
        changed_at=changed,
        message_id=text("MessageIdentifier") if kind == "email" else "",
    )


def _words(object: CrmObject, text: _Text) -> tuple[str, str]:
    """An activity's subject and its free text."""
    match object.name:
        case "Note":
            return text("Title"), "\n".join(p for p in (text("Title"), text("Body")) if p)
        case "ContentNote":
            words = text("Content") or text("TextPreview")
            return text("Title"), "\n".join(p for p in (text("Title"), words) if p)
        case "EmailMessage":
            return text("Subject"), text("TextBody")
        case _:
            return text("Subject"), text("Description") or text("Subject")


def _when(object: CrmObject, text: _Text) -> float | None:
    match object.name:
        case "Event":
            return _seconds(text("StartDateTime"))
        case "Task":
            return _seconds(text("CompletedDateTime")) or _seconds(text("ActivityDate"))
        case "EmailMessage":
            return _seconds(text("MessageDate"))
        case _:
            return _seconds(text("CreatedDate"))


def _fields(asked: _Asked) -> str:
    """The fields asked, as a SOQL field list: the last-changed field after the plain ones, and a
    child relationship's subquery last."""
    plain, _, subquery = asked.fields.partition("(")
    named = [name.strip() for name in plain.split(",") if name.strip()]
    return ", ".join([*named, asked.stamp, *([f"({subquery}"] if subquery else [])])


def _addresses(value: str) -> tuple[MailAddress, ...]:
    """A logged email's recipients, as Salesforce writes them (semicolons between)."""
    found = (part.strip().lower() for part in re.split(r"[;,]", value))
    return tuple(MailAddress(address, "") for address in found if "@" in address)


def _amount(value: object) -> str:
    """An amount as decimal text ("20000"); "" for none."""
    if not isinstance(value, int | float | str) or value == "":
        return ""
    try:
        return format(Decimal(str(value)).normalize(), "f")
    except InvalidOperation:
        return ""


def _seconds(value: str) -> float | None:
    """A Salesforce time (2026-10-05T09:00:00.000+0000) or date in Unix seconds; None when there
    is none."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp()
