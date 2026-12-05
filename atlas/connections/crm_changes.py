"""Changing a person or deal in the user's CRM, whatever the CRM, and only as the user asks and
approves."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, cast

import httpx

from atlas.connections.clients import CrmChanging, needed
from atlas.connections.reach import Reach
from atlas.integrations.crm_types import CrmDeal, CrmEditable, CrmField
from atlas.integrations.errors import ProviderError
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.rolodex_rules import folded

type JsonObject = dict[str, Any]

FIELDS: dict[str, tuple[CrmField, ...]] = {
    "deal": ("stage", "amount", "close_date", "next_step"),
    "person": ("title", "phone", "company"),
}
LABELS: dict[CrmField, str] = {
    "stage": "Stage",
    "amount": "Amount",
    "close_date": "Close date",
    "next_step": "Next step",
    "title": "Title",
    "phone": "Phone",
    "company": "Company",
}
_DAY = re.compile(r"\d{4}-\d\d-\d\d")
_MONEY = re.compile(r"[\s,$€£¥]")


class Refused(Exception): ...


@dataclass(frozen=True)
class Changed:
    now: CrmEditable | None
    differs: tuple[tuple[CrmField, str], ...]
    note_id: str
    note_problem: str = ""


def changeable(reach: Reach) -> bool:
    crm = reach.connection.crm
    return reach.clients.crm_changing is not None and crm is not None and bool(crm.user)


def crm_name(reach: Reach) -> str:
    return PROVIDER_NAMES[reach.connection.provider]


async def record_now(reach: Reach, word: str, crm_id: str) -> CrmEditable:
    """Raises ProviderError."""
    return await _changing(reach).read(reach, word, crm_id, rep=_rep(reach))


def proposal(
    record: CrmEditable,
    *,
    crm: str,
    subject_id: str,
    asked: Mapping[str, object],
    note: str | None,
) -> JsonObject:
    """Raises Refused for a teammate's record, a field Atlas doesn't change there, a value that
    can't be one, or nothing to change."""
    kind = "deal" if isinstance(record.record, CrmDeal) else "person"
    if not record.record.rep_owns:
        whose = f"{record.owner_name}'s" if record.owner_name else "a teammate's"
        ask = f" Ask {record.owner_name} to change it." if record.owner_name else ""
        raise Refused(
            f"{record.name} in {crm} is {whose} record ({record.word} {record.record.id}), not"
            f" the user's: Atlas changes only the user's own records in the user's CRM.{ask}"
        )
    old: dict[CrmField, str] = {}
    new: dict[CrmField, str] = {}
    for name, value in asked.items():
        field = _field(name, kind, record, crm)
        if not isinstance(value, str):
            raise Refused(f"{name} is given as words, such as {_EXAMPLES[field]}.")
        wanted = _checked(field, value, list(record.stages), crm=crm, name=record.name)
        if not same(field, record.values[field], wanted):
            old[field], new[field] = record.values[field], wanted
    if not old and note is None:
        held = "; ".join(
            f"{LABELS[_field(name, kind, record, crm)].lower()} {_shown(record, name)}"
            for name in asked
        )
        raise Refused(f"{record.name} in {crm} already has {held}; there's nothing to change.")
    ordered: list[CrmField] = [field for field in FIELDS[kind] if field in old]
    return {
        "crm": crm,
        "subject": kind,
        "subject_id": subject_id,
        "word": record.word,
        "crm_id": record.record.id,
        "name": record.name,
        "old": {field: old[field] for field in ordered},
        **{field: new[field] for field in ordered},
        "note": note,
        "stages": list(record.stages) if kind == "deal" else [],
        "currency": record.record.currency if isinstance(record.record, CrmDeal) else "",
    }


def summary(payload: JsonObject) -> str:
    said = [
        f"{LABELS[field].lower()} to {shown(field, str(payload[field]), payload)}"
        for field in _changed(payload)
    ]
    if payload.get("note") is not None:
        said.append("add a note")
    return f"Change {payload['name']} in {payload['crm']}: {', '.join(said)}"


def changes(payload: JsonObject) -> list[tuple[CrmField, str, str, str]]:
    old = cast(dict[str, str], payload["old"])
    return [
        (f, LABELS[f], shown(f, old[f], payload), shown(f, str(payload[f]), payload))
        for f in _changed(payload)
    ]


_SIGNS = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥", "AUD": "A$", "CAD": "C$"}


def shown(field: CrmField, value: str, payload: JsonObject) -> str:
    if field != "amount" or not value:
        return value
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return value
    number = f"{amount:,.2f}".removesuffix(".00")
    code = str(payload.get("currency") or "").upper()
    if not code:
        return number
    return f"{_SIGNS[code]}{number}" if code in _SIGNS else f"{number} {code}"


def edited(payload: JsonObject, edits: Mapping[str, Any]) -> JsonObject:
    """Raises Refused for a field the card doesn't change or a value that can't be one."""
    changed = dict(payload)
    for name, value in edits.items():
        words = " ".join(str(value).split())
        if name == "note" and payload.get("note") is not None:
            if not words:
                raise Refused("A note needs some words.")
            changed["note"] = str(value).strip()
        elif name in payload["old"]:
            field = cast(CrmField, name)
            stages = cast(list[str], payload["stages"])
            changed[name] = _checked(
                field, words, stages, crm=str(payload["crm"]), name=str(payload["name"])
            )
        else:
            raise Refused(f"This card doesn't change {name}: ask Atlas for that change.")
    return changed


async def change(reach: Reach, payload: JsonObject) -> Changed:
    """Writes only while the record is still the user's and the stage still one of its pipeline's.
    Raises ProviderError when the CRM refuses (its words), httpx errors when it stops answering
    mid-way (the change may have been made)."""
    client, rep, crm = _changing(reach), _rep(reach), str(payload["crm"])
    word, crm_id, name = str(payload["word"]), str(payload["crm_id"]), str(payload["name"])
    record = await client.read(reach, word, crm_id, rep=rep)
    if not record.record.rep_owns:
        whose = f"{record.owner_name}'s" if record.owner_name else "a teammate's"
        raise ProviderError("failed", f"{name} in {crm} is now {whose} record; nothing changed.")
    values: dict[CrmField, str] = {field: str(payload[field]) for field in _changed(payload)}
    gone: CrmField | None = next((f for f in values if f not in record.values), None)
    if gone is not None:
        why = record.why_not.get(gone)
        raise ProviderError(
            "failed",
            f"{name} in {crm} won't take a {LABELS[gone].lower()} any more"
            f"{f': {why}' if why else ''}; nothing changed.",
        )
    if "stage" in values and values["stage"] not in record.stages:
        raise ProviderError(
            "failed", f"{name} in {crm} has no stage {values['stage']} any more; nothing changed."
        )
    if (moved := _changed_since_card(payload, record)) is not None:
        field, held, showed = moved
        raise ProviderError(
            "failed",
            f"{name}'s {LABELS[field].lower()} in {crm} is now {held or 'empty'}, not"
            f" {showed or 'empty'} as the card showed; nothing changed.",
        )
    if values:
        await client.write(reach, record, values)
    note_id, note_problem = "", ""
    if payload.get("note") is not None:
        try:
            note_id = await client.add_note(reach, record, str(payload["note"]), rep=rep)
        except ProviderError as error:
            if not values:
                raise
            note_problem = f"The note wasn't added: {error}"
    try:
        now = await client.read(reach, word, crm_id, rep=rep)
    except (ProviderError, httpx.HTTPError):
        return Changed(None, (), note_id, note_problem)
    differs: tuple[tuple[CrmField, str], ...] = tuple(
        (field, now.values.get(field, ""))
        for field, value in values.items()
        if not same(field, now.values.get(field, ""), value)
    )
    return Changed(now, differs, note_id, note_problem)


def _changed_since_card(
    payload: JsonObject, record: CrmEditable
) -> tuple[CrmField, str, str] | None:
    """A field the card changes that someone changed in the CRM since the card showed it, with
    what the CRM holds now and what the card showed: writing it would undo their change."""
    old = cast(dict[str, str], payload["old"])
    for field in _changed(payload):
        held = record.values.get(field, "")
        if field in old and not same(field, held, old[field]) and (held or old[field]):
            return field, held, old[field]
    return None


def same(field: CrmField, held: str, wanted: str) -> bool:
    if field == "amount":
        try:
            return bool(held) and Decimal(held) == Decimal(wanted)
        except InvalidOperation:
            return False
    if field == "phone":
        return re.sub(r"\D", "", held) == re.sub(r"\D", "", wanted)
    if field == "stage":
        return folded(held) == folded(wanted)
    return " ".join(held.split()) == " ".join(wanted.split())


_EXAMPLES: dict[CrmField, str] = {
    "stage": "Contract sent",
    "amount": "25000",
    "close_date": "2026-11-30",
    "next_step": "Send the order form",
    "title": "VP of Operations",
    "phone": "+1 415 555 0199",
    "company": "Acme",
}


def _field(name: str, kind: str, record: CrmEditable, crm: str) -> CrmField:
    fields = FIELDS[kind]
    if name not in fields:
        listed = _listing([LABELS[f].lower() for f in fields])
        raise Refused(
            f"Atlas changes only a {kind}'s {listed} in the user's CRM, or adds a note to it;"
            f" not its {name.replace('_', ' ')}."
        )
    field: CrmField = name
    if field not in record.values:
        can = _listing([LABELS[f].lower() for f in fields if f in record.values])
        if field in record.why_not:
            whose = "their" if kind == "person" else "its"
            raise Refused(
                f"Atlas can't change {record.name}'s {LABELS[field].lower()} in {crm}:"
                f" {record.why_not[field]}. There it changes {whose} {can}, or adds a note."
            )
        raise Refused(
            f"Atlas can't change a {record.word}'s {LABELS[field].lower()} in {crm}; there it"
            f" changes its {can}, or adds a note."
        )
    return field


def _checked(field: CrmField, value: str, stages: list[str], *, crm: str, name: str) -> str:
    words = " ".join(value.split())
    if field == "stage":
        found = next((stage for stage in stages if folded(stage) == folded(words)), None)
        if found is None:
            raise Refused(
                f"{crm} has no stage {words!r} for {name}. Its stages: {', '.join(stages)}."
            )
        return found
    if field == "amount":
        try:
            amount = Decimal(_MONEY.sub("", words))
        except InvalidOperation:
            amount = Decimal(-1)
        if not amount.is_finite() or amount < 0:
            raise Refused(f"The amount is a number, such as {_EXAMPLES['amount']}.")
        return format(amount.normalize(), "f")
    if field == "close_date":
        try:
            day = date.fromisoformat(words) if _DAY.fullmatch(words) else None
        except ValueError:
            day = None
        if day is None:
            raise Refused(
                f"The close date is a day written year first, such as {_EXAMPLES[field]}."
            )
        return day.isoformat()
    if not words:
        raise Refused(f"The {LABELS[field].lower()} needs a new value.")
    return words


def _changed(payload: JsonObject) -> list[CrmField]:
    return list(cast(dict[CrmField, str], payload["old"]))


def _shown(record: CrmEditable, name: str) -> str:
    return record.values.get(cast(CrmField, name)) or "nothing"


def _listing(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _rep(reach: Reach) -> str:
    crm = reach.connection.crm
    return crm.user if crm is not None else ""


def _changing(reach: Reach) -> CrmChanging:
    return needed(reach.clients.crm_changing, reach)
