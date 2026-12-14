"""Tests for AutomationBench's Salesforce adapter: metadata discovery, error translation,
null-clearing updates, SOQL predicate rewrites, relationship projections, and SOSL responses."""

import asyncio
import json
from typing import Any

import httpx

from atlas.integrations import salesforce_changes, salesforce_records
from evals.automationbench.salesforce import Salesforce
from evals.automationbench.world import Asked

type Json = dict[str, Any]

BASE = "https://northwind.my.salesforce.com/services/data/v67.0"


def request(method: str, url: str, **kwargs: Any) -> httpx.Request:
    return httpx.Request(method, url, **kwargs)


def test_metadata_endpoints_list_resources_sobjects_and_describe_fields() -> None:
    sf = Salesforce()

    root = sf.answer_here(request("GET", f"{BASE}/"))
    assert root is not None and root.status_code == 200
    root_body = root.json()
    assert root_body["sobjects"] == "/services/data/v67.0/sobjects"
    assert root_body["query"] == "/services/data/v67.0/query"
    assert root_body["search"] == "/services/data/v67.0/search"

    root_no_slash = sf.answer_here(request("GET", BASE))
    assert root_no_slash is not None and root_no_slash.status_code == 200

    listed = sf.answer_here(request("GET", f"{BASE}/sobjects"))
    assert listed is not None and listed.status_code == 200
    names = {item["name"] for item in listed.json()["sobjects"]}
    assert {"Account", "Contact", "Lead", "Opportunity", "Task", "Note", "Campaign"} <= names

    lead = sf.answer_here(request("GET", f"{BASE}/sobjects/Lead/describe"))
    assert lead is not None and lead.status_code == 200
    lead_fields = {f["name"]: f for f in lead.json()["fields"]}
    assert {"HasOpenedEmail", "DaysSinceActivity", "LeadScore", "AnnualRevenue"} <= set(lead_fields)
    assert lead_fields["HasOpenedEmail"]["type"] == "boolean"
    assert lead_fields["LeadScore"]["type"] == "int"

    account = sf.answer_here(request("GET", f"{BASE}/sobjects/Account/describe"))
    assert account is not None and account.status_code == 200
    account_fields = {f["name"] for f in account.json()["fields"]}
    assert {"Tier", "AnnualRevenue", "HealthStatus", "ContractRenewalDate"} <= account_fields

    opp = sf.answer_here(request("GET", f"{BASE}/sobjects/Opportunity/describe"))
    assert opp is not None and opp.status_code == 200
    opp_fields = {f["name"]: f for f in opp.json()["fields"]}
    assert "Risk_Level__c" in opp_fields and opp_fields["Risk_Level__c"]["custom"] is True

    note = sf.answer_here(request("GET", f"{BASE}/sobjects/Note/describe"))
    assert note is not None and note.status_code == 200
    assert {"Id", "ParentId", "Title", "Body"} <= {f["name"] for f in note.json()["fields"]}

    unknown = sf.answer_here(request("GET", f"{BASE}/sobjects/NonExistent__c/describe"))
    assert unknown is not None and unknown.status_code == 404
    assert unknown.json()[0]["errorCode"] == "NOT_FOUND"


def test_dict_shaped_errors_return_matching_http_status_and_salesforce_error_array() -> None:
    sf = Salesforce()
    req = request("GET", f"{BASE}/sobjects/Contact/003MISSING00000001")

    missing = sf.response(
        req,
        json.dumps({"error": {"code": 404, "message": "Contact with id '003MISSING' not found"}}),
    )
    assert missing.status_code == 404
    assert missing.json() == [
        {"errorCode": "NOT_FOUND", "message": "Contact with id '003MISSING' not found"}
    ]

    bad_sosl = sf.response(
        request("GET", f"{BASE}/search", params={"q": "SELECT Id FROM Contact"}),
        json.dumps(
            {
                "error": {
                    "errorCode": "MALFORMED_SEARCH",
                    "message": "SOSL search requires FIND {term} syntax.",
                }
            }
        ),
    )
    assert bad_sosl.status_code == 400
    assert bad_sosl.json() == [
        {"errorCode": "MALFORMED_SEARCH", "message": "SOSL search requires FIND {term} syntax."}
    ]

    unconnected = sf.response(
        req,
        json.dumps(
            {
                "error": {
                    "code": 401,
                    "message": "No salesforce account is connected to this workspace.",
                }
            }
        ),
    )
    assert unconnected.status_code == 403
    assert unconnected.json()[0]["errorCode"] == "INSUFFICIENT_ACCESS"


def test_patch_with_null_clears_string_fields_on_contact_and_lead() -> None:
    sf = Salesforce()

    contact_patch = request(
        "PATCH",
        f"{BASE}/sobjects/Contact/003BENCH0000000001",
        json={"Email": None, "Title": "VP"},
    )
    assert sf.asked(contact_patch).body == {"Email": "", "Title": "VP"}

    lead_patch = request(
        "PATCH",
        f"{BASE}/sobjects/Lead/00QBENCH0000000001",
        json={"Email": None, "Phone": None, "AnnualRevenue": None},
    )
    assert sf.asked(lead_patch).body == {"Email": "", "Phone": "", "AnnualRevenue": None}

    account_patch = request(
        "PATCH",
        f"{BASE}/sobjects/Account/001BENCH0000000001",
        json={"Phone": None},
    )
    assert sf.asked(account_patch).body == {"Phone": None}


def test_is_deleted_and_opportunity_closed_won_predicates_and_sync() -> None:
    sf = Salesforce()

    deleted_req = request(
        "GET",
        f"{BASE}/query",
        params={"q": "SELECT Id, Name FROM Account WHERE IsDeleted = false ORDER BY Name"},
    )
    rewritten_deleted = sf.asked(deleted_req).params["q"]
    assert "IsDeleted" not in rewritten_deleted
    assert "Id IS NOT NULL" in rewritten_deleted

    literal_req = request(
        "GET",
        f"{BASE}/query",
        params={"q": "SELECT Id FROM Account WHERE Description = 'IsDeleted = false'"},
    )
    assert "Description = 'IsDeleted = false'" in sf.asked(literal_req).params["q"]

    opp_req = request(
        "GET",
        f"{BASE}/query",
        params={
            "q": (
                "SELECT Id, Name, StageName, IsClosed, IsWon FROM Opportunity"
                " WHERE IsClosed = true AND IsWon = true"
            )
        },
    )
    rewritten_opp = sf.asked(opp_req).params["q"]
    assert "StageName LIKE 'Closed%'" in rewritten_opp
    assert "StageName LIKE 'Closed Won%'" in rewritten_opp

    task_req = request(
        "GET",
        f"{BASE}/query",
        params={"q": "SELECT Id, Subject FROM Task WHERE IsDeleted = false AND IsClosed = true"},
    )
    rewritten_task = sf.asked(task_req).params["q"]
    assert "StageName" not in rewritten_task
    assert "IsClosed = true" in rewritten_task

    synced = sf.response(
        opp_req,
        json.dumps(
            {
                "records": [
                    {
                        "Id": "006A",
                        "Name": "Won Deal",
                        "StageName": "Closed Won",
                        "IsClosed": False,
                        "IsWon": False,
                    },
                    {
                        "Id": "006B",
                        "Name": "Lost Deal",
                        "StageName": "Closed Lost",
                        "IsClosed": False,
                        "IsWon": False,
                    },
                    {
                        "Id": "006C",
                        "Name": "Open Deal",
                        "StageName": "Negotiation",
                        "IsClosed": False,
                        "IsWon": False,
                    },
                ],
                "totalSize": 3,
            }
        ),
    ).json()["records"]
    assert (synced[0]["IsClosed"], synced[0]["IsWon"]) == (True, True)
    assert (synced[1]["IsClosed"], synced[1]["IsWon"]) == (True, False)
    assert (synced[2]["IsClosed"], synced[2]["IsWon"]) == (False, False)

    seen_queries: list[str] = []

    async def fetch_without_stage(call: Asked) -> str:
        seen_queries.append(str(call.params.get("q", "")))
        return json.dumps(
            {
                "records": [
                    {
                        "Id": "006A",
                        "Name": "Won Deal",
                        "StageName": "Closed Won",
                        "IsClosed": False,
                        "IsWon": False,
                    }
                ],
                "totalSize": 1,
            }
        )

    no_stage_req = request(
        "GET",
        f"{BASE}/query",
        params={"q": "SELECT Id, Name, IsClosed, IsWon FROM Opportunity"},
    )
    no_stage_records = asyncio.run(sf.answer(no_stage_req, fetch_without_stage)).json()["records"]
    assert "StageName" in seen_queries[0]
    assert no_stage_records[0]["IsClosed"] is True
    assert no_stage_records[0]["IsWon"] is True
    assert "StageName" not in no_stage_records[0]


def test_sosl_maps_search_records_to_salesforce_search_records_key() -> None:
    sf = Salesforce()
    req = request("GET", f"{BASE}/search", params={"q": "FIND {Acme} IN ALL FIELDS"})
    raw = json.dumps(
        {
            "success": True,
            "search_records": [
                {"Id": "001A", "Name": "Acme Corp", "attributes": {"type": "Account"}}
            ],
            "query": "FIND {Acme} IN ALL FIELDS",
        }
    )

    body = sf.response(req, raw).json()

    assert "search_records" not in body
    assert body["searchRecords"] == [
        {
            "attributes": {"type": "Account", "url": "/services/data/v67.0/sobjects/Account/001A"},
            "Id": "001A",
            "Name": "Acme Corp",
        }
    ]


def test_unknown_soql_fields_return_400_invalid_field_while_atlas_queries_pass() -> None:
    sf = Salesforce()

    bad_lead = sf.answer_here(
        request(
            "GET",
            f"{BASE}/query",
            params={"q": "SELECT Id, IsEmailOpened__c, Lead_Score__c FROM Lead"},
        )
    )
    assert bad_lead is not None and bad_lead.status_code == 400
    assert bad_lead.json()[0]["errorCode"] == "INVALID_FIELD"
    assert "IsEmailOpened__c" in bad_lead.json()[0]["message"]

    bad_rel = sf.answer_here(
        request(
            "GET",
            f"{BASE}/query",
            params={"q": "SELECT Id, Account.NonExistent__c FROM Opportunity"},
        )
    )
    assert bad_rel is not None and bad_rel.status_code == 400
    assert bad_rel.json()[0]["errorCode"] == "INVALID_FIELD"

    good_lead = sf.answer_here(
        request(
            "GET",
            f"{BASE}/query",
            params={"q": "SELECT Id, HasOpenedEmail, DaysSinceActivity, LeadScore FROM Lead"},
        )
    )
    assert good_lead is None

    for obj in salesforce_records.OBJECTS:
        if obj.name in {"ContentNote", "EmailMessage"}:
            continue
        soql = salesforce_records.soql(
            obj,
            rep="005REP000000000001",
            since=1700000000.0,
            until=None,
            newest_first=True,
            on=("003BENCH0000000001",),
        )
        assert sf.answer_here(request("GET", f"{BASE}/query", params={"q": soql})) is None
    for obj in salesforce_records.OBJECTS:
        if obj.name in salesforce_changes.FIELDS:
            soql = salesforce_changes.soql(obj, "006BENCH0000000001")
            assert sf.answer_here(request("GET", f"{BASE}/query", params={"q": soql})) is None


def test_dotted_relationship_fields_nest_without_overwriting_record_name() -> None:
    sf = Salesforce()
    asked: list[Asked] = []

    async def fetch(call: Asked) -> str:
        asked.append(call)
        q = str(call.params.get("q", ""))
        if "FROM Opportunity" in q:
            return json.dumps(
                {
                    "records": [
                        {
                            "Id": "006A",
                            "Name": "BigClient Renewal",
                            "AccountId": "001A",
                            "OwnerId": "005A",
                            "StageName": "Closed Won",
                            "IsClosed": False,
                            "IsWon": False,
                        }
                    ],
                    "totalSize": 1,
                }
            )
        if "FROM Account" in q:
            return json.dumps(
                {"records": [{"Id": "001A", "Name": "BigClient Corp", "Tier": "Enterprise"}]}
            )
        if "FROM User" in q:
            return json.dumps({"records": [{"Id": "005A", "Name": "Alex Rep"}]})
        return json.dumps({"records": []})

    req = request(
        "GET",
        f"{BASE}/query",
        params={
            "q": (
                "SELECT Id, Name, Account.Name, Account.Tier, Owner.Name, StageName, IsClosed,"
                " IsWon FROM Opportunity"
            )
        },
    )
    resp = asyncio.run(sf.answer(req, fetch))

    assert resp.status_code == 200
    [record] = resp.json()["records"]
    assert record["Name"] == "BigClient Renewal"
    assert record["Account"] == {
        "attributes": {"type": "Account", "url": "/services/data/v67.0/sobjects/Account/001A"},
        "Name": "BigClient Corp",
        "Tier": "Enterprise",
    }
    assert record["Owner"] == {
        "attributes": {"type": "User", "url": "/services/data/v67.0/sobjects/User/005A"},
        "Name": "Alex Rep",
    }
    assert "AccountId" not in record
    assert "OwnerId" not in record
    assert (record["IsClosed"], record["IsWon"]) == (True, True)
    assert "Account.Name" not in str(asked[0].params["q"])
