"""What Atlas may change on a Pipedrive record when the rep approves it, and how: a deal's stage
(`stage_id`, among its own pipeline's stages), amount (`value`) and close date
(`expected_close_date`), since Pipedrive keeps a deal's next step as an activity, not a field; a
person's title (`job_title`, which Pipedrive has only with contact sync) and phone (the primary
one, the others kept as they were), since their company is an organization Atlas doesn't move;
and a note (v1's notes, on the deal or person). A record is read for a change by its id as
reading reads it (`pipedrive_records`)."""

from decimal import Decimal
from typing import Any, cast

from atlas.integrations import pipedrive_records
from atlas.integrations.crm_types import CrmDeal, CrmEditable, CrmField, CrmObject, CrmPerson
from atlas.integrations.errors import ProviderError
from atlas.integrations.pipedrive import Stage

# Each field Atlas may change on each object's records, by Pipedrive's field.
FIELDS: dict[str, dict[CrmField, str]] = {
    "deals": {"stage": "stage_id", "amount": "value", "close_date": "expected_close_date"},
    "persons": {"title": "job_title", "phone": "phones"},
}
# Pipedrive answers a person's `job_title` only when the company set up contact sync, and refuses
# setting it without (developers.pipedrive.com/docs/api/v1/Persons#updatePerson).
_NO_CONTACT_SYNC = (
    "this company hasn't set up contact sync, which Pipedrive needs for a person's title"
)
# The field a note names its record by, for each object.
_NOTE_ON = {"deals": "deal_id", "persons": "person_id"}


def object_of(word: str) -> CrmObject:
    """The object whose records are `word` ("deal"); only people and deals change. Raises
    ProviderError for any other."""
    for object in pipedrive_records.OBJECTS:
        if object.word == word and object.name in FIELDS:
            return object
    raise ProviderError("failed", f"Atlas doesn't change a Pipedrive {word}.")


def owner(found: dict[str, Any]) -> str:
    """The user id that owns a record as Pipedrive answered it; "" when none."""
    held = found.get("owner_id")
    if isinstance(held, dict):
        held = cast(dict[str, Any], held).get("id")
    return "" if held is None or isinstance(held, bool) else str(held)


def editable(
    object: CrmObject,
    found: dict[str, Any],
    *,
    rep: str,
    stages: dict[str, Stage],
    owner_name: str,
) -> CrmEditable:
    """A record as Pipedrive's list answered it, read for a change: `stages` are every
    pipeline's, by id, and the deal's own pipeline's are its stages."""
    record = pipedrive_records.record(object, found, rep=rep, stages=stages)
    if isinstance(record, CrmDeal):
        pipeline = str(found.get("pipeline_id") or "")
        own = {s.name: id for id, s in stages.items() if not pipeline or s.pipeline == pipeline}
        stage = stages.get(str(found.get("stage_id") or ""))
        values: dict[CrmField, str] = {
            "stage": stage.name if stage else record.stage_label,
            "amount": record.amount,
            "close_date": record.close_date,
        }
        return CrmEditable(object.word, record, record.name, owner_name, values, own)
    if not isinstance(record, CrmPerson):
        raise ProviderError("not_found", f"Pipedrive has no {object.word} {found.get('id')}.")
    phone = record.phones[0] if record.phones else ""
    synced = "job_title" in found
    values = {"title": record.title, "phone": phone} if synced else {"phone": phone}
    why_not: dict[CrmField, str] = {} if synced else {"title": _NO_CONTACT_SYNC}
    return CrmEditable(
        object.word, record, record.name, owner_name, values, {}, why_not, _phones(found)
    )


def _phones(found: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    """A person's phones as Pipedrive answered them (v2 `phones`, v1 `phone`); a bare number
    becomes one labelled other."""
    listed = found.get("phones") or found.get("phone")
    items = cast(list[object], listed) if isinstance(listed, list) else []
    return tuple(
        cast(dict[str, Any], item)
        if isinstance(item, dict)
        else {"value": item, "primary": False, "label": "other"}
        for item in items
        if isinstance(item, dict | str)
    )


def body(record: CrmEditable, values: dict[CrmField, str]) -> dict[str, Any]:
    """The fields that hold `values` on the record: a stage by its id, an amount as a number, a
    phone as the primary one before the others the person has."""
    names = FIELDS[object_of(record.word).name]
    sent: dict[str, Any] = {}
    for field, value in values.items():
        held: Any = value
        if field == "stage":
            held = int(record.stages[value])
        elif field == "amount":
            amount = Decimal(value)
            held = int(amount) if amount == amount.to_integral_value() else float(amount)
        elif field == "phone":
            held = _with_primary(record.phones_as_read, value)
        sent[names[field]] = held
    return sent


def _with_primary(phones: tuple[dict[str, Any], ...], value: str) -> list[dict[str, Any]]:
    """`value` in place of the primary phone, under its label (work when there was none), and
    every other phone exactly as Pipedrive gave it, but one that is now `value`."""
    primary = next((p for p in phones if p.get("primary") is True), phones[0] if phones else None)
    label = (primary or {}).get("label") or "work"
    others = [p for p in phones if p is not primary and str(p.get("value") or "").strip() != value]
    return [{"value": value, "primary": True, "label": label}, *others]


def note(record: CrmEditable, words: str) -> dict[str, Any]:
    """The note of `words` on the record."""
    on = _NOTE_ON[object_of(record.word).name]
    return {"content": words, on: int(record.record.id)}
