"""What Atlas may change on a HubSpot record when the rep approves it, and how: a deal's stage
(`dealstage`, by the stage's id in the deal's own pipeline), amount, close date and next step
(`hs_next_step`); a contact's title (`jobtitle`), phone and company (the words on the contact);
and a note, made on the record with HubSpot's association to it. A record is read for a change as
reading reads it (`hubspot_records`), with its pipeline and next step besides."""

from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any, cast

from atlas.integrations import hubspot_records
from atlas.integrations.crm_types import CrmDeal, CrmEditable, CrmField, CrmObject, CrmPerson
from atlas.integrations.errors import ProviderError
from atlas.integrations.hubspot import PipelineStage

# Each field Atlas may change on each object's records, by HubSpot's property.
PROPERTIES: dict[str, dict[CrmField, str]] = {
    "deals": {
        "stage": "dealstage",
        "amount": "amount",
        "close_date": "closedate",
        "next_step": "hs_next_step",
    },
    "contacts": {"title": "jobtitle", "phone": "phone", "company": "company"},
}
# What a change reads of each object's records besides what reading reads.
_BESIDES = {"deals": ("pipeline",), "contacts": ()}
# HubSpot's own association type of a note to each object's record.
_NOTE_TO = {"deals": 214, "contacts": 202}


def object_of(word: str) -> CrmObject:
    """The object whose records are `word` ("deal"); only people and deals change. Raises
    ProviderError for any other."""
    for object in hubspot_records.OBJECTS:
        if object.word == word and object.name in PROPERTIES:
            return object
    raise ProviderError("failed", f"Atlas doesn't change a HubSpot {word}.")


def asked(object: CrmObject) -> tuple[str, ...]:
    """The properties a change reads of `object`'s records."""
    return (*hubspot_records.PROPERTIES[object.name], *_BESIDES[object.name])


def owner(found: dict[str, Any]) -> str:
    """The owner id of a record as HubSpot answered it; "" when it has none."""
    properties = cast(dict[str, Any], found.get("properties") or {})
    return str(properties.get("hubspot_owner_id") or "")


def editable(
    object: CrmObject,
    found: dict[str, Any],
    *,
    rep: str,
    stages: dict[str, PipelineStage],
    owner_name: str,
) -> CrmEditable:
    """A record as HubSpot answered it, read for a change: `stages` are every pipeline's, by
    id, and the deal's own pipeline's are its stages."""
    properties = cast(dict[str, Any], found.get("properties") or {})

    def text(name: str) -> str:
        value = properties.get(name)
        return "" if value is None else str(value).strip()

    record = hubspot_records.record(object, found, rep=rep, associated={}, stages=stages)
    if isinstance(record, CrmDeal):
        pipeline = text("pipeline")
        own = {s.label: id for id, s in stages.items() if not pipeline or s.pipeline == pipeline}
        values: dict[CrmField, str] = {
            "stage": record.stage_label,
            "amount": text("amount"),
            "close_date": record.close_date,
            "next_step": text("hs_next_step"),
        }
        return CrmEditable(object.word, record, record.name, owner_name, values, own)
    assert isinstance(record, CrmPerson)
    values = {"title": record.title, "phone": text("phone"), "company": text("company")}
    return CrmEditable(object.word, record, record.name, owner_name, values, {})


def properties(
    record: CrmEditable, values: dict[CrmField, str], *, zone: tzinfo = UTC
) -> dict[str, str]:
    """The properties that hold `values` on the record: a stage by its id, a close date as a
    time on that day both in UTC, as Atlas reads it back, and in the account's time `zone`, as
    HubSpot shows it (noon UTC is the next day east of UTC+12)."""
    names = PROPERTIES[object_of(record.word).name]
    sent: dict[str, str] = {}
    for field, value in values.items():
        if field == "stage":
            value = record.stages[value]
        elif field == "close_date":
            value = _time(_on_the_day(date.fromisoformat(value), zone))
        sent[names[field]] = value
    return sent


def _on_the_day(day: date, zone: tzinfo) -> datetime:
    """The middle of the hours that are `day` both in UTC and in `zone`."""
    offset = datetime.combine(day, time(12), zone).utcoffset() or timedelta()
    hours = offset.total_seconds() / 3600
    first, last = max(0.0, -hours), min(24.0, 24.0 - hours)
    return datetime.combine(day, time(), UTC) + timedelta(hours=(first + last) / 2)


def note(record: CrmEditable, words: str, *, rep: str, now: float) -> dict[str, Any]:
    """The request making a note of `words` on the record, the rep's, at `now`."""
    object = object_of(record.word)
    to = {"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": _NOTE_TO[object.name]}
    return {
        "properties": {
            "hs_note_body": words,
            "hs_timestamp": _time(datetime.fromtimestamp(now, UTC)),
            "hubspot_owner_id": rep,
        },
        "associations": [{"to": {"id": record.record.id}, "types": [to]}],
    }


def _time(moment: datetime) -> str:
    """A time as HubSpot writes it in a property: ISO, UTC, milliseconds."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
