"""HubSpot's records as every CRM's are read (`crm_types`): the objects Atlas reads in HubSpot, in
order, the properties it asks each for, the records each is associated with, and each record in
the shared shapes (old Atlas's crm/hubspot-import.ts mapping). A meeting or call counts as held
only when HubSpot marks it completed; a contact whose lifecycle stage is customer is a client, and
so is everyone on a won deal, while everyone on an open deal is a prospect, as Salesforce's and
Pipedrive's deals prove."""

import html
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from atlas.integrations.crm_types import (
    ActivityKind,
    CrmActivity,
    CrmCompany,
    CrmDeal,
    CrmObject,
    CrmPerson,
    CrmRecord,
    DealProof,
    Outcome,
    ReadIn,
    ladder_stage,
)
from atlas.integrations.hubspot import GROUPS, IN_AT_ONCE, PipelineStage
from atlas.integrations.mail_types import MailAddress

# What Atlas reads in HubSpot, in order: companies before the contacts at them, contacts before
# the deals they are on, all of them before the activity on them.
OBJECTS: tuple[CrmObject, ...] = (
    CrmObject("companies", "company", "company"),
    CrmObject("contacts", "person", "contact"),
    CrmObject("deals", "deal", "deal"),
    CrmObject("meetings", "activity", "meeting"),
    CrmObject("calls", "activity", "call"),
    CrmObject("notes", "activity", "note"),
    CrmObject("emails", "activity", "email"),
)
# The object whose records are each kind (the people and companies on a deal).
BY_KIND = {"person": "contacts", "company": "companies"}
# The objects whose records are the rep's own (by `hubspot_owner_id`): their companies, contacts
# and deals, and their own meetings, calls and logged emails (a teammate's weren't the rep's).
OWNED = frozenset({"companies", "contacts", "deals", "meetings", "calls", "emails"})
# The objects read only where associated with the contacts and deals read in: notes, whoever
# wrote them (a teammate's note on the rep's contact is still what the rep's team knows).
ON_RECORDS = frozenset({"notes"})

# Each object's last-modified property, which reading pages by.
MODIFIED = {name: "hs_lastmodifieddate" for name in (o.name for o in OBJECTS)} | {
    "contacts": "lastmodifieddate"
}

_ACTIVITY = ("hs_timestamp", "hubspot_owner_id")
# The properties asked of each object's records, its last-modified one among them.
_ASKED: dict[str, tuple[str, ...]] = {
    "companies": (
        "name",
        "domain",
        "hs_additional_domains",
        "website",
        "industry",
        "numberofemployees",
        "linkedin_company_page",
        "hubspot_owner_id",
    ),
    "contacts": (
        "email",
        "hs_additional_emails",
        "firstname",
        "lastname",
        "jobtitle",
        "company",
        "phone",
        "mobilephone",
        "hs_linkedin_url",
        "lifecyclestage",
        "hubspot_owner_id",
    ),
    "deals": (
        "dealname",
        "dealstage",
        "amount",
        "deal_currency_code",
        "closedate",
        "hs_next_step",
        "hubspot_owner_id",
    ),
    "meetings": (
        "hs_meeting_title",
        "hs_meeting_body",
        "hs_internal_meeting_notes",
        "hs_meeting_start_time",
        "hs_meeting_outcome",
        *_ACTIVITY,
    ),
    "calls": ("hs_call_title", "hs_call_body", "hs_call_status", "hs_call_direction", *_ACTIVITY),
    "notes": ("hs_note_body", *_ACTIVITY),
    "emails": (
        "hs_email_subject",
        "hs_email_text",
        "hs_email_direction",
        "hs_email_headers",
        *_ACTIVITY,
    ),
}
PROPERTIES = {name: (*asked, MODIFIED[name]) for name, asked in _ASKED.items()}

# The records each object's records are associated with, read beside every page.
ASSOCIATED: dict[str, tuple[str, ...]] = {
    "companies": (),
    "contacts": ("companies",),
    "deals": ("contacts", "companies"),
} | {name: ("contacts", "deals", "companies") for name in ("meetings", "calls", "notes", "emails")}

# A meeting that didn't happen, by HubSpot's outcome.
_NOT_HELD = frozenset({"CANCELED", "CANCELLED", "NO_SHOW", "RESCHEDULED"})
_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"<\s*(br|/p|/div|/li)\s*/?>", re.IGNORECASE)

type Associated = dict[str, dict[str, tuple[str, ...]]]
# A record's property as text, and the ids of the records of an object it is associated with.
type _Text = Callable[[str], str]
type _Linked = Callable[[str], tuple[str, ...]]
_KINDS: dict[str, ActivityKind] = {
    "meetings": "meeting",
    "calls": "call",
    "notes": "note",
    "emails": "email",
}


def lists_on(on: ReadIn) -> list[tuple[tuple[str, tuple[str, ...]], ...]]:
    """The searches that together ask for what is associated with every contact and deal of
    `on`: each a few groups of ids, as `hubspot.search` takes them."""
    groups = [
        (to, ids[start : start + IN_AT_ONCE])
        for to, ids in (("contact", on.people), ("deal", on.deals))
        for start in range(0, len(ids), IN_AT_ONCE)
    ]
    return [tuple(groups[start : start + GROUPS]) for start in range(0, len(groups), GROUPS)]


def record(
    object: CrmObject,
    found: dict[str, Any],
    *,
    rep: str,
    associated: Associated,
    stages: dict[str, PipelineStage],
) -> CrmRecord | None:
    """One HubSpot record (a search's or batch read's result) as every CRM's are read;
    `associated` holds the ids of the records it is associated with by object, `stages` the deal
    pipelines' stages. None for one Atlas doesn't read (a note with no words)."""
    id = str(found.get("id"))
    properties = cast(dict[str, Any], found.get("properties") or {})

    def text(name: str) -> str:
        value = properties.get(name)
        return "" if value is None else str(value).strip()

    def linked(to: str) -> tuple[str, ...]:
        return associated.get(to, {}).get(id, ())

    changed = _seconds(text(MODIFIED[object.name])) or 0.0
    rep_owns = bool(rep) and text("hubspot_owner_id") == rep
    match object.name:
        case "companies":
            return _company(id, text, rep_owns, changed)
        case "contacts":
            return _person(id, text, linked("companies"), rep_owns, changed)
        case "deals":
            return _deal(id, text, stages, linked, rep_owns, changed)
        case _:
            return _activity(object, id, text, linked, rep_owns, changed)


def _company(id: str, text: _Text, rep_owns: bool, changed: float) -> CrmCompany:
    domains = [text("domain"), *text("hs_additional_domains").split(";")]
    website = text("website")
    if website:
        domains.append(urlsplit(website if "//" in website else f"//{website}").hostname or "")
    kept = tuple(dict.fromkeys(d.strip().lower().removeprefix("www.") for d in domains if d))
    employees = text("numberofemployees")
    return CrmCompany(
        id=id,
        name=text("name"),
        domains=tuple(d for d in kept if d),
        website=website,
        industry=_label(text("industry")),
        headcount=employees if employees.isdigit() else "",
        linkedin=text("linkedin_company_page"),
        rep_owns=rep_owns,
        changed_at=changed,
    )


def _person(
    id: str, text: _Text, companies: tuple[str, ...], rep_owns: bool, changed: float
) -> CrmPerson:
    emails = [text("email"), *text("hs_additional_emails").split(";")]
    return CrmPerson(
        id=id,
        emails=tuple(dict.fromkeys(e.strip().lower() for e in emails if "@" in e)),
        name=" ".join(part for part in (text("firstname"), text("lastname")) if part),
        title=text("jobtitle"),
        phones=tuple(p for p in (text("phone"), text("mobilephone")) if p),
        linkedin=text("hs_linkedin_url"),
        company=text("company"),
        companies=companies,
        customer=text("lifecyclestage").lower() == "customer",
        rep_owns=rep_owns,
        changed_at=changed,
    )


def _deal(
    id: str,
    text: _Text,
    stages: dict[str, PipelineStage],
    linked: _Linked,
    rep_owns: bool,
    changed: float,
) -> CrmDeal:
    stage_id = text("dealstage")
    stage = stages.get(stage_id)
    label = stage.label if stage else stage_id
    closed = stage.closed if stage else stage_id.startswith("closed")
    won = None if stage else ("won" in stage_id)
    close = _seconds(text("closedate"))
    rung = ladder_stage(
        label, closed=closed, won=won, probability=stage.probability if stage else None
    )
    proves: DealProof | None = "client" if rung == "won" else None if closed else "prospect"
    return CrmDeal(
        id=id,
        name=text("dealname") or f"HubSpot deal {id}",
        stage=rung,
        stage_label=label,
        amount=text("amount"),
        currency=text("deal_currency_code").upper(),
        close_date=datetime.fromtimestamp(close, UTC).date().isoformat() if close else "",
        people=linked("contacts"),
        companies=linked("companies"),
        rep_owns=rep_owns,
        changed_at=changed,
        proves=proves,
        next_step=text("hs_next_step"),
    )


def _activity(
    object: CrmObject, id: str, text: _Text, linked: _Linked, rep_owns: bool, changed: float
) -> CrmActivity | None:
    at = _seconds(text("hs_timestamp")) or changed
    subject, words = "", ""
    direction: Literal["out", "in", "none"] = "none"
    outcome: Outcome = "completed"
    sender: MailAddress | None = None
    to: tuple[MailAddress, ...] = ()
    cc: tuple[MailAddress, ...] = ()
    message_id = ""
    match object.name:
        case "meetings":
            at = _seconds(text("hs_meeting_start_time")) or at
            subject = text("hs_meeting_title")
            words = _plain(f"{text('hs_meeting_body')}\n{text('hs_internal_meeting_notes')}")
            outcome = _meeting_outcome(text("hs_meeting_outcome"))
        case "calls":
            subject, words = text("hs_call_title"), _plain(text("hs_call_body"))
            direction = "in" if text("hs_call_direction").upper() == "INBOUND" else "out"
            outcome = "completed" if text("hs_call_status").upper() == "COMPLETED" else "missed"
        case "notes":
            words = _plain(text("hs_note_body"))
            if not words:
                return None
            subject = words.splitlines()[0][:80]
        case _:
            subject, words = text("hs_email_subject"), _plain(text("hs_email_text"))
            incoming = text("hs_email_direction").upper() in ("INCOMING_EMAIL", "FORWARDED_EMAIL")
            direction = "in" if incoming else "out"
            sender, to, cc, message_id = _headers(text("hs_email_headers"))
    return CrmActivity(
        id=id,
        kind=_KINDS[object.name],
        at=at,
        subject=subject,
        text=words,
        direction=direction,
        outcome=outcome,
        people=linked("contacts"),
        deals=linked("deals"),
        companies=linked("companies"),
        sender=sender,
        to=to,
        cc=cc,
        rep_owns=rep_owns,
        changed_at=changed,
        message_id=message_id,
    )


def _meeting_outcome(outcome: str) -> Outcome:
    """Held only when HubSpot marks it completed (old Atlas's ADR-2046)."""
    upper = outcome.upper()
    if upper == "COMPLETED":
        return "completed"
    return "cancelled" if upper in _NOT_HELD else "scheduled"


def _headers(
    value: str,
) -> tuple[MailAddress | None, tuple[MailAddress, ...], tuple[MailAddress, ...], str]:
    """A logged email's sender, recipients and RFC Message-ID ("" when it has none), from
    HubSpot's `hs_email_headers`. HubSpot documents only from, to, cc, bcc and sender there; the
    Message-ID is taken under any key spelled as one ("Message-Id", "messageId")."""
    try:
        parsed: object = json.loads(value) if value else {}
    except ValueError:
        parsed = {}
    headers = cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}

    def address(item: object) -> MailAddress | None:
        found = cast(dict[str, Any], item) if isinstance(item, dict) else {}
        email = str(found.get("email") or "").strip()
        if "@" not in email:
            return None
        name = " ".join(str(found.get(k) or "") for k in ("firstName", "lastName")).strip()
        return MailAddress(email.lower(), name)

    def addresses(key: str) -> tuple[MailAddress, ...]:
        items = cast(list[object], headers.get(key) or [])
        return tuple(a for a in map(address, items) if a is not None)

    message_ids = [
        str(v).strip()
        for k, v in headers.items()
        if re.sub(r"[^a-z]", "", k.lower()) == "messageid" and isinstance(v, str)
    ]
    message_id = next((m for m in message_ids if m), "")
    return address(headers.get("from")), addresses("to"), addresses("cc"), message_id


def _plain(value: str) -> str:
    """HubSpot's rich text as plain words: tags gone, breaks as new lines, entities read."""
    text = html.unescape(_TAG.sub("", _BREAK.sub("\n", value)))
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _label(value: str) -> str:
    """An enumerated value as words: COMPUTER_SOFTWARE is Computer software."""
    if value.isupper() and "_" in value:
        words = value.replace("_", " ").lower()
        return words[:1].upper() + words[1:]
    return value


def _seconds(value: str) -> float | None:
    """A HubSpot time (ISO, or milliseconds) in Unix seconds; None when there is none."""
    if not value:
        return None
    if value.isdigit():
        return int(value) / 1000
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
