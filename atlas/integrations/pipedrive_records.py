"""Pipedrive's records as every CRM's are read (`crm_types`): the objects Atlas reads in Pipedrive,
in order, and each record in the shared shapes (old Atlas's crm/pipedrive-import.ts mapping). An
organization's domain is the web address it carries, when it carries one. A meeting or call
counts as held only when Pipedrive marks it done; a call has no direction there, so it is the
rep's. A won deal proves its people clients and an open one prospects, as Pipedrive's persons say
neither. A person its search found, or listed as one of an organization its search found, is
read as a listed one is, its organization's name its company."""

from dataclasses import replace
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
    ladder_stage,
)
from atlas.integrations.json_shapes import json_list, json_object
from atlas.integrations.mail_text import html_to_text
from atlas.integrations.pipedrive import Stage, seconds

# What Atlas reads in Pipedrive, in order: organizations before the persons at them, persons
# before the deals they are on, all of them before the activities and notes on them.
OBJECTS: tuple[CrmObject, ...] = (
    CrmObject("organizations", "company", "organization"),
    CrmObject("persons", "person", "person"),
    CrmObject("deals", "deal", "deal"),
    CrmObject("activities", "activity", "activity"),
    CrmObject("notes", "activity", "note"),
)
# The object whose records are each kind (the persons and organizations on a deal).
BY_KIND = {"person": "persons", "company": "organizations"}
# The objects whose records are the rep's own (by `owner_id`): their organizations, persons and
# deals, and their own activities (a teammate's meeting or call wasn't the rep's). Notes are read
# whoever wrote them and kept when on someone the rep's records name: Pipedrive's notes filter by
# one person or deal a request, and its feed of notes changed since a time by none, so asking
# them only on the records read in would be a request for each of those every run.
OWNED = frozenset({"organizations", "persons", "deals", "activities"})

# The activity types read: Pipedrive's tasks, deadlines, emails to send and the like are plans,
# not touches.
_KINDS: dict[str, ActivityKind] = {"call": "call", "meeting": "meeting"}

type _Found = dict[str, Any]


def record(
    object: CrmObject, found: _Found, *, rep: str, stages: dict[str, Stage]
) -> CrmRecord | None:
    """One Pipedrive record (a list's) as every CRM's are read; `stages` the pipelines' stages,
    by id. None for one Atlas doesn't read (a deleted deal, a task, a note with no words)."""
    changed = seconds(_text(found, "update_time")) or 0.0
    owner = _id(found.get("owner_id" if object.name != "notes" else "user_id"))
    rep_owns = bool(rep) and owner == rep
    match object.name:
        case "organizations":
            return _company(found, rep_owns, changed)
        case "persons":
            return _person(found, rep_owns, changed)
        case "deals":
            return _deal(found, stages, rep_owns, changed)
        case "activities":
            return _activity(found, rep_owns, changed)
        case _:
            return _note(found, rep_owns, changed)


def searched(found: _Found, *, rep: str) -> CrmPerson:
    """A person Pipedrive's search found (its `owner` and `organization` objects, its emails and
    phones plain values) as every CRM's people are read, the organization's name their company."""
    organization = json_object(found.get("organization"))
    owner = _id(json_object(found.get("owner")).get("id"))
    listed = {**found, "org_id": organization.get("id")}
    changed = seconds(_text(found, "update_time")) or 0.0
    person = _person(listed, bool(rep) and owner == rep, changed)
    return replace(person, company=_text(organization, "name"))


def at_organization(found: _Found, company: str, *, rep: str) -> CrmPerson:
    """A person of an organization named `company` as v2's list answered them, as every CRM's
    people are read, that name their company."""
    changed = seconds(_text(found, "update_time")) or 0.0
    rep_owns = bool(rep) and _id(found.get("owner_id")) == rep
    return replace(_person(found, rep_owns, changed), company=company)


def _company(found: _Found, rep_owns: bool, changed: float) -> CrmCompany:
    website = _text(found, "website")
    host = urlsplit(website if "//" in website else f"//{website}").hostname if website else ""
    employees = found.get("employee_count")
    return CrmCompany(
        id=_id(found.get("id")),
        name=_text(found, "name"),
        domains=(host.removeprefix("www."),) if host else (),
        website=website,
        industry=_text(found, "industry"),
        headcount=str(employees) if isinstance(employees, int) and employees > 0 else "",
        linkedin=_text(found, "linkedin"),
        rep_owns=rep_owns,
        changed_at=changed,
    )


def _person(found: _Found, rep_owns: bool, changed: float) -> CrmPerson:
    # v2 says `emails` and `phones`, v1 `email` and `phone`; the primary one first.
    emails = sorted(json_list(found.get("emails") or found.get("email")), key=_not_primary)
    phones = sorted(json_list(found.get("phones") or found.get("phone")), key=_not_primary)
    name = _text(found, "name") or " ".join(
        part for part in (_text(found, "first_name"), _text(found, "last_name")) if part
    )
    org = _id(found.get("org_id"))
    return CrmPerson(
        id=_id(found.get("id")),
        emails=tuple(dict.fromkeys(_value(e).lower() for e in emails if "@" in _value(e))),
        name=name,
        title=_text(found, "job_title"),
        phones=tuple(_value(p) for p in phones if _value(p)),
        linkedin="",
        company="",
        companies=(org,) if org else (),
        customer=False,
        rep_owns=rep_owns,
        changed_at=changed,
    )


def _deal(
    found: _Found, stages: dict[str, Stage], rep_owns: bool, changed: float
) -> CrmDeal | None:
    status = _text(found, "status").lower() or "open"
    if status == "deleted":
        return None
    stage_id = _id(found.get("stage_id"))
    stage = stages.get(stage_id)
    name = stage.name if stage else f"Stage {stage_id}"
    closed = status in ("won", "lost")
    value = found.get("value")
    close = _text(found, "expected_close_date") or _text(found, "close_time")
    person, org = _id(found.get("person_id")), _id(found.get("org_id"))
    proves: DealProof | None = (
        "client" if status == "won" else "prospect" if status == "open" else None
    )
    return CrmDeal(
        id=_id(found.get("id")),
        name=_text(found, "title") or f"Pipedrive deal {_id(found.get('id'))}",
        stage=ladder_stage(
            name,
            closed=closed,
            won=status == "won",
            probability=stage.probability if stage else None,
        ),
        # Pipedrive keeps a won or lost deal at the stage it was in.
        stage_label=f"{name} ({status})" if closed else name,
        amount=str(value) if isinstance(value, int | float) and value > 0 else "",
        currency=_text(found, "currency").upper(),
        close_date=close[:10],
        people=(person,) if person else (),
        companies=(org,) if org else (),
        rep_owns=rep_owns,
        changed_at=changed,
        proves=proves,
    )


def _activity(found: _Found, rep_owns: bool, changed: float) -> CrmActivity | None:
    kind = _KINDS.get(_text(found, "type").lower())
    if kind is None:
        return None
    done = found.get("done") in (True, 1)
    due = _text(found, "due_date")
    at = seconds(f"{due} {_text(found, 'due_time') or '00:00'}:00") if due else None
    people = [_id(found.get("person_id"))]
    people += [_id(json_object(p).get("person_id")) for p in json_list(found.get("participants"))]
    direction: Literal["out", "none"] = "out" if kind == "call" else "none"
    deal, org = _id(found.get("deal_id")), _id(found.get("org_id"))
    return CrmActivity(
        id=_id(found.get("id")),
        kind=kind,
        at=at or changed,
        subject=_text(found, "subject"),
        text=_plain(_text(found, "note")),
        direction=direction,
        outcome="completed" if done else "scheduled",
        people=tuple(dict.fromkeys(p for p in people if p)),
        deals=(deal,) if deal else (),
        companies=(org,) if org else (),
        sender=None,
        to=(),
        cc=(),
        rep_owns=rep_owns,
        changed_at=changed,
    )


def _note(found: _Found, rep_owns: bool, changed: float) -> CrmActivity | None:
    words = _plain(_text(found, "content"))
    if not words or found.get("active_flag") is False:
        return None
    person, deal, org = (_id(found.get(key)) for key in ("person_id", "deal_id", "org_id"))
    return CrmActivity(
        id=_id(found.get("id")),
        kind="note",
        at=seconds(_text(found, "add_time")) or changed,
        subject=words.splitlines()[0][:80],
        text=words,
        direction="none",
        outcome="completed",
        people=(person,) if person else (),
        deals=(deal,) if deal else (),
        companies=(org,) if org else (),
        sender=None,
        to=(),
        cc=(),
        rep_owns=rep_owns,
        changed_at=changed,
    )


def _plain(value: str) -> str:
    """Pipedrive's rich text as plain words, one line each."""
    text = html_to_text(value) if value else ""
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _text(found: _Found, name: str) -> str:
    value = found.get(name)
    return value.strip() if isinstance(value, str) else ""


def _id(value: object) -> str:
    """A record's id as text, whether Pipedrive gives a number or (v1) an object holding it."""
    if isinstance(value, dict):
        held = cast(dict[str, object], value)
        return _id(held.get("value", held.get("id")))
    if isinstance(value, bool) or value is None:
        return ""
    return str(value).strip()


def _value(item: object) -> str:
    """An email's or phone's value, whether a string or Pipedrive's {value, primary}."""
    found = item if isinstance(item, str) else json_object(item).get("value")
    return found.strip() if isinstance(found, str) else ""


def _not_primary(item: object) -> bool:
    return json_object(item).get("primary") is not True
