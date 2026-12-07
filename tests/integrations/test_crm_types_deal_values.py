"""A deal's amount and close date as each CRM answers them, read for a change and shown to the
model as the record stands."""

import json
from typing import Any

import pytest

from atlas.integrations import (
    hubspot_changes,
    hubspot_records,
    pipedrive_changes,
    pipedrive_records,
    salesforce_changes,
    salesforce_records,
)
from atlas.integrations.crm_types import CrmEditable, CrmRecord, as_json
from atlas.integrations.hubspot import PipelineStage
from atlas.integrations.pipedrive import Stage


def _hubspot(amount: str, close: str) -> CrmEditable:
    deal = {
        "id": "18273645",
        "properties": {
            "dealname": "Acme pilot",
            "dealstage": "contractsent",
            "amount": amount,
            "closedate": close,
            "deal_currency_code": "usd",
            "pipeline": "default",
        },
    }
    stages = {"contractsent": PipelineStage("Contract sent", False, 0.9, "default")}
    return hubspot_changes.editable(
        hubspot_changes.object_of("deal"),
        deal,
        rep="",  # allow-word: rep - the parameter's name
        stages=stages,
        owner_name="",
    )


def _salesforce(amount: object, close: str) -> CrmEditable:
    opportunity = {
        "Id": "006A",
        "Name": "Acme pilot",
        "StageName": "Proposal",
        "Amount": amount,
        "CloseDate": close,
        "IsClosed": False,
        "IsWon": False,
    }
    return salesforce_changes.editable(
        salesforce_changes.object_of("opportunity"),
        opportunity,
        rep="",  # allow-word: rep - the parameter's name
        stages={"Proposal": "Proposal"},
    )


def _pipedrive(value: object, close: str) -> CrmEditable:
    deal = {
        "id": 7,
        "title": "Acme pilot",
        "status": "open",
        "stage_id": 2,
        "value": value,
        "currency": "eur",
        "expected_close_date": close,
    }
    return pipedrive_changes.editable(
        pipedrive_changes.object_of("deal"),
        deal,
        rep="",  # allow-word: rep - the parameter's name
        stages={"2": Stage("Proposal made", 0.5)},
        owner_name="",
    )


def _shown(record: CrmRecord) -> dict[str, Any]:
    return json.loads(json.dumps(as_json(record)))


@pytest.mark.parametrize(
    ("amount", "close", "values"),
    [
        ("20000.50", "2026-11-30T12:00:00Z", ("20000.50", "2026-11-30")),
        ("48000", "", ("48000", "")),
        ("", "2026-11-30T23:30:00.000Z", ("", "2026-11-30")),
        ("TBD", "2026-11-30T12:00:00Z", ("", "2026-11-30")),
    ],
)
def test_a_hubspot_deals_amount_and_close_date(
    amount: str, close: str, values: tuple[str, str]
) -> None:
    editable = _hubspot(amount, close)

    assert (editable.values["amount"], editable.values["close_date"]) == values
    shown = _shown(editable.record)
    assert (shown["amount"], shown["close_date"], shown["currency"]) == (*values, "USD")


@pytest.mark.parametrize(
    ("amount", "close", "values"),
    [
        (20000.5, "2026-11-30", ("20000.5", "2026-11-30")),
        (48000, "", ("48000", "")),
        ("1.20E+4", "2026-01-02", ("12000", "2026-01-02")),
        (None, "2026-11-30", ("", "2026-11-30")),
    ],
)
def test_a_salesforce_opportunitys_amount_and_close_date(
    amount: object, close: str, values: tuple[str, str]
) -> None:
    editable = _salesforce(amount, close)

    assert (editable.values["amount"], editable.values["close_date"]) == values
    shown = _shown(editable.record)
    assert (shown["amount"], shown["close_date"]) == values


@pytest.mark.parametrize(
    ("value", "close", "values"),
    [
        (20000.5, "2026-11-30", ("20000.5", "2026-11-30")),
        (48000, "2026-11-30 00:00:00", ("48000", "2026-11-30")),
        (0, "", ("", "")),
    ],
)
def test_a_pipedrive_deals_amount_and_close_date(
    value: object, close: str, values: tuple[str, str]
) -> None:
    editable = _pipedrive(value, close)

    assert (editable.values["amount"], editable.values["close_date"]) == values
    shown = _shown(editable.record)
    assert (shown["amount"], shown["close_date"], shown["currency"]) == (*values, "EUR")


def test_each_crm_reads_a_deal_the_same_way_for_a_change_and_for_reading() -> None:
    hubspot = hubspot_records.record(
        hubspot_changes.object_of("deal"),
        {"id": "1", "properties": {"dealname": "Pilot", "amount": "100", "closedate": ""}},
        rep="",  # allow-word: rep - the parameter's name
        associated={},
        stages={},
    )
    salesforce = salesforce_records.record(
        salesforce_changes.object_of("opportunity"),
        {"Id": "006A", "Name": "Pilot", "Amount": 100, "CloseDate": "2026-11-30"},
        rep="",  # allow-word: rep - the parameter's name
        linked={},
    )
    pipedrive = pipedrive_records.record(
        pipedrive_changes.object_of("deal"),
        {"id": 1, "title": "Pilot", "status": "open", "value": 100},
        rep="",  # allow-word: rep - the parameter's name
        stages={},
    )

    read = [record for record in (hubspot, salesforce, pipedrive) if record is not None]
    assert [(_shown(r)["amount"], _shown(r)["close_date"]) for r in read] == [
        ("100", ""),
        ("100", "2026-11-30"),
        ("100", ""),
    ]
