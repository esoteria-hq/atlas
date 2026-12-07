"""What Atlas may change on a Salesforce record when the user approves it, and how: an opportunity's
stage (`StageName`, by the stage's API name among the CRM account's active opportunity stages),
amount, close date and next step (`NextStep`); a contact's or lead's title and phone, and a lead's
company (a contact's company is its Account, which Atlas doesn't move); and a note (a Note on the
record). A record is read for a change by its id as reading reads it (`salesforce_records`), with
its owner's name and an opportunity's next step besides."""

from decimal import Decimal
from typing import Any, cast

from atlas.integrations import salesforce_records
from atlas.integrations.crm_types import (
    CrmDeal,
    CrmEditable,
    CrmField,
    CrmObject,
    CrmPerson,
    amount_text,
    day_text,
)
from atlas.integrations.errors import ProviderError
from atlas.integrations.salesforce import soql_text

# Each field Atlas may change on each object's records, by Salesforce's field.
FIELDS: dict[str, dict[CrmField, str]] = {
    "Opportunity": {
        "stage": "StageName",
        "amount": "Amount",
        "close_date": "CloseDate",
        "next_step": "NextStep",
    },
    "Contact": {"title": "Title", "phone": "Phone"},
    "Lead": {"title": "Title", "phone": "Phone", "company": "Company"},
}
# The CRM account's active opportunity stages, in its order.
STAGES = (
    "SELECT ApiName, MasterLabel FROM OpportunityStage WHERE IsActive = true ORDER BY SortOrder"
)
# The most a note's title holds.
_TITLE = 80


def object_of(word: str) -> CrmObject:
    """The object whose records are `word` ("opportunity"); only people and deals change. Raises
    ProviderError for any other."""
    for object in salesforce_records.OBJECTS:
        if object.word == word and object.name in FIELDS:
            return object
    raise ProviderError("failed", f"Atlas doesn't change a Salesforce {word}.")


def soql(object: CrmObject, crm_id: str) -> str:
    """The query for the record `crm_id` of `object`, read for a change."""
    besides = ", Owner.Name"
    fields = salesforce_records.fields(object)
    return f"SELECT {fields}{besides} FROM {object.name} WHERE Id = {soql_text(crm_id)}"


def stages(found: list[dict[str, Any]]) -> dict[str, str]:
    """The CRM account's active opportunity stages (STAGES' records), each label with its API
    name."""
    return {str(s.get("MasterLabel") or s.get("ApiName")): str(s.get("ApiName")) for s in found}


def editable(
    object: CrmObject,
    found: dict[str, Any],
    *,
    rep: str,
    stages: dict[str, str],
) -> CrmEditable:
    """A record as Salesforce's query answered it, read for a change: an opportunity's stage by
    its label in `stages`."""
    owner = cast(dict[str, Any], found.get("Owner") or {})
    owner_name = str(owner.get("Name") or "")

    def text(name: str) -> str:
        value = found.get(name)
        return "" if value is None else str(value).strip()

    record = salesforce_records.record(object, found, rep=rep, linked={})
    if isinstance(record, CrmDeal):
        # StageName holds the stage's API name; a change speaks of stages by their labels.
        labels = {api_name: label for label, api_name in stages.items()}
        values: dict[CrmField, str] = {
            "stage": labels.get(record.stage_label, record.stage_label),
            "amount": amount_text(record.amount),
            "close_date": day_text(record.close_date),
            "next_step": text("NextStep"),
        }
        return CrmEditable(object.word, record, record.name, owner_name, values, stages)
    assert isinstance(record, CrmPerson)
    values = {"title": record.title, "phone": text("Phone")}
    if object.name == "Lead":
        values["company"] = text("Company")
    return CrmEditable(object.word, record, record.name, owner_name, values, {})


def fields(record: CrmEditable, values: dict[CrmField, str]) -> dict[str, Any]:
    """The fields that hold `values` on the record: a stage by its API name, an amount as a
    number."""
    names = FIELDS[object_of(record.word).name]
    sent: dict[str, Any] = {}
    for field, value in values.items():
        held: Any = value
        if field == "stage":
            held = record.stages[value]
        elif field == "amount":
            amount = Decimal(value)
            held = int(amount) if amount == amount.to_integral_value() else float(amount)
        sent[names[field]] = held
    return sent


def note(record: CrmEditable, words: str) -> dict[str, str]:
    """A Note of `words` on the record, titled by its first line."""
    title = words.strip().splitlines()[0][:_TITLE]
    return {"ParentId": record.record.id, "Title": title, "Body": words}
