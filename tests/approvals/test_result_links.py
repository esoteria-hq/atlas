"""Where an approved card links once it went, worked out from what it did: the CRM record it
changed, the item a tool's write made (`atlas/approvals/result_links.py`)."""

import json
from types import SimpleNamespace
from typing import cast

from atlas.approvals.result_links import of_crm_record, of_tool_answer
from atlas.connections.reach import Reach
from atlas.crm_account import CrmAccount


def _crm(provider: str, account: CrmAccount) -> Reach:
    return cast(Reach, SimpleNamespace(connection=SimpleNamespace(provider=provider, crm=account)))


def test_a_changed_crm_record_links_to_it_in_its_crm() -> None:
    hub = CrmAccount("4421", "northwind.io", "", "301")
    org = CrmAccount("00D1", "Northwind", "https://northwind.my.salesforce.com", "005A")
    company = CrmAccount("77", "Northwind", "https://northwind.pipedrive.com", "9")
    deal, person = {"subject": "deal"}, {"subject": "person"}
    assert of_crm_record(_crm("hubspot", hub), deal, "981") == (
        "https://app.hubspot.com/contacts/4421/deal/981"
    )
    assert of_crm_record(_crm("hubspot", hub), person, "12") == (
        "https://app.hubspot.com/contacts/4421/contact/12"
    )
    assert of_crm_record(_crm("salesforce", org), deal, "006X") == (
        "https://northwind.my.salesforce.com/lightning/r/Opportunity/006X/view"
    )
    assert of_crm_record(_crm("pipedrive", company), person, "5") == (
        "https://northwind.pipedrive.com/person/5"
    )
    assert of_crm_record(_crm("attio", company), deal, "5") is None


def test_a_changed_salesforce_lead_links_to_the_lead() -> None:
    org = CrmAccount("00D1", "Northwind", "https://northwind.my.salesforce.com", "005A")
    lead = {"subject": "person", "word": "lead"}
    assert of_crm_record(_crm("salesforce", org), lead, "00Q1") == (
        "https://northwind.my.salesforce.com/lightning/r/Lead/00Q1/view"
    )


def test_a_tools_write_links_to_the_item_it_made_where_its_answer_says() -> None:
    linear = {"issue": {"identifier": "ENG-412", "url": "https://linear.app/acme/issue/ENG-412"}}
    assert of_tool_answer(json.dumps(linear)) == "https://linear.app/acme/issue/ENG-412"
    notion = {"id": "p1", "url": "https://www.notion.so/Acme-p1", "message": "Made."}
    assert of_tool_answer(json.dumps(notion)) == "https://www.notion.so/Acme-p1"
    github = {
        "url": "https://api.github.com/repos/acme/app/pulls/7",
        "html_url": "https://github.com/acme/app/pull/7",
    }
    assert of_tool_answer(json.dumps(github)) == "https://github.com/acme/app/pull/7"
    assert of_tool_answer(json.dumps({"message": "Commented."})) is None
    assert of_tool_answer(json.dumps({"url": "javascript:alert(1)"})) is None
    assert of_tool_answer("not json") is None
