"""Google Sheets and Drive adapter translations for `:getByDataFilter`, `values:batchUpdate`,
and single-quoted tab / A1 range handling across all Sheets value endpoints."""

import asyncio
import json
from typing import Any
from urllib.parse import unquote

import httpx

from evals.automationbench.calls import json_object
from evals.automationbench.google_files import GoogleFiles
from evals.automationbench.world import Asked

type Json = dict[str, Any]

_BASE = "https://sheets.googleapis.com/v4/spreadsheets"


def test_get_by_data_filter_metadata_only_reads_spreadsheet_and_preserves_errors() -> None:
    gf = GoogleFiles()
    asked: list[Asked] = []
    meta = {
        "spreadsheetId": "ss_diversity_5115",
        "properties": {"title": "Workforce Demographics"},
        "sheets": [
            {
                "properties": {
                    "sheetId": "ws_demo_5115",
                    "title": "Self-ID Status",
                    "index": 0,
                    "sheetType": "GRID",
                }
            },
            {
                "properties": {
                    "sheetId": "ws_dept_heads_5115",
                    "title": "Department Heads",
                    "index": 1,
                    "sheetType": "GRID",
                }
            },
        ],
        "spreadsheetUrl": "https://docs.google.com/spreadsheets/d/ss_diversity_5115",
    }

    async def fetch(call: Asked) -> str:
        asked.append(call)
        if ":getByDataFilter" in call.url:
            return json.dumps({"error": {"code": 404, "message": f"No handler for {call.method}"}})
        if call.url.endswith("/ss_missing"):
            return json.dumps({"error": "Spreadsheet with id 'ss_missing' not found"})
        if call.url.endswith("/ss_unconnected"):
            return json.dumps(
                {
                    "error": {
                        "code": 401,
                        "message": "No google_sheets account is connected to this workspace.",
                    }
                }
            )
        return json.dumps(meta)

    req = httpx.Request(
        "POST",
        f"{_BASE}/ss_diversity_5115:getByDataFilter",
        params={"fields": "properties(title),sheets(properties(sheetId,title))"},
        json={"dataFilters": [], "includeGridData": False},
    )
    resp = asyncio.run(gf.answer(req, fetch))

    assert resp.status_code == 200
    assert resp.json()["spreadsheetId"] == "ss_diversity_5115"
    assert [s["properties"]["title"] for s in resp.json()["sheets"]] == [
        "Self-ID Status",
        "Department Heads",
    ]
    assert asked == [
        Asked(
            "GET",
            f"{_BASE}/ss_diversity_5115",
            {"fields": "properties(title),sheets(properties(sheetId,title))"},
            None,
        )
    ]

    missing = asyncio.run(
        gf.answer(
            httpx.Request("POST", f"{_BASE}/ss_missing:getByDataFilter", json={"dataFilters": []}),
            fetch,
        )
    )
    assert missing.status_code == 404

    unconnected = asyncio.run(
        gf.answer(
            httpx.Request(
                "POST", f"{_BASE}/ss_unconnected:getByDataFilter", json={"dataFilters": []}
            ),
            fetch,
        )
    )
    assert unconnected.status_code == 403


def test_get_by_data_filter_with_grid_data_populates_cell_rows_for_filtered_sheets() -> None:
    gf = GoogleFiles()
    asked: list[Asked] = []
    meta = {
        "spreadsheetId": "ss_deals",
        "properties": {"title": "Win Loss Data"},
        "sheets": [
            {
                "properties": {
                    "sheetId": "ws_data",
                    "title": "Data",
                    "index": 0,
                    "sheetType": "GRID",
                }
            },
            {
                "properties": {
                    "sheetId": "ws_notes",
                    "title": "Notes",
                    "index": 1,
                    "sheetType": "GRID",
                }
            },
        ],
        "spreadsheetUrl": "https://docs.google.com/spreadsheets/d/ss_deals",
    }

    async def fetch(call: Asked) -> str:
        asked.append(call)
        if call.url.endswith("/values:batchGet"):
            return json.dumps(
                {
                    "spreadsheetId": "ss_deals",
                    "valueRanges": [
                        {
                            "range": "ws_data!A:ZZ",
                            "majorDimension": "ROWS",
                            "values": [
                                ["deal", "value", "won", "notes"],
                                ["Acme", 45000, True, ""],
                            ],
                        }
                    ],
                }
            )
        return json.dumps(meta)

    req = httpx.Request(
        "POST",
        f"{_BASE}/ss_deals:getByDataFilter",
        params={"fields": "properties,sheets.properties,sheets.data.rowData.values"},
        json={"includeGridData": True, "dataFilters": [{"a1Range": "ws_data"}]},
    )
    resp = asyncio.run(gf.answer(req, fetch))

    assert resp.status_code == 200
    body = resp.json()
    assert len(body["sheets"]) == 1
    sheet = body["sheets"][0]
    assert sheet["properties"]["sheetId"] == "ws_data"
    assert sheet["properties"]["gridProperties"] == {"rowCount": 2, "columnCount": 4}
    [grid] = sheet["data"]
    assert grid["startRow"] == 0 and grid["startColumn"] == 0
    assert grid["rowData"][0]["values"][0] == {
        "userEnteredValue": {"stringValue": "deal"},
        "effectiveValue": {"stringValue": "deal"},
        "formattedValue": "deal",
    }
    assert grid["rowData"][1]["values"] == [
        {
            "userEnteredValue": {"stringValue": "Acme"},
            "effectiveValue": {"stringValue": "Acme"},
            "formattedValue": "Acme",
        },
        {
            "userEnteredValue": {"numberValue": 45000},
            "effectiveValue": {"numberValue": 45000},
            "formattedValue": "45000",
        },
        {
            "userEnteredValue": {"boolValue": True},
            "effectiveValue": {"boolValue": True},
            "formattedValue": "TRUE",
        },
        {},
    ]
    assert [a.url for a in asked] == [
        f"{_BASE}/ss_deals",
        f"{_BASE}/ss_deals/values:batchGet",
    ]
    assert asked[1].params == {"ranges": ["ws_data!A:ZZ"]}


def test_get_by_data_filter_supports_grid_range_and_empty_filters_with_grid_data() -> None:
    gf = GoogleFiles()
    asked: list[Asked] = []
    meta = {
        "spreadsheetId": "ss_1",
        "properties": {"title": "Tracker"},
        "sheets": [
            {"properties": {"sheetId": "ws_a", "title": "Tab A", "index": 0, "sheetType": "GRID"}},
            {"properties": {"sheetId": "ws_b", "title": "Tab B", "index": 1, "sheetType": "GRID"}},
        ],
    }

    async def fetch(call: Asked) -> str:
        asked.append(call)
        if call.url.endswith("/values:batchGet"):
            ranges: list[str] = list(call.params.get("ranges") or [])
            return json.dumps(
                {
                    "spreadsheetId": "ss_1",
                    "valueRanges": [
                        {"range": r, "majorDimension": "ROWS", "values": [["ok"]]} for r in ranges
                    ],
                }
            )
        return json.dumps(meta)

    grid_req = httpx.Request(
        "POST",
        f"{_BASE}/ss_1:getByDataFilter",
        json={
            "includeGridData": True,
            "dataFilters": [
                {
                    "gridRange": {
                        "sheetId": "ws_b",
                        "startRowIndex": 1,
                        "endRowIndex": 4,
                        "startColumnIndex": 0,
                        "endColumnIndex": 3,
                    }
                }
            ],
        },
    )
    grid_resp = asyncio.run(gf.answer(grid_req, fetch))
    assert grid_resp.status_code == 200
    assert [s["properties"]["sheetId"] for s in grid_resp.json()["sheets"]] == ["ws_b"]
    assert grid_resp.json()["sheets"][0]["data"][0]["startRow"] == 1
    assert asked[-1].params == {"ranges": ["'Tab B'!A2:C4"]}

    all_req = httpx.Request(
        "POST",
        f"{_BASE}/ss_1:getByDataFilter",
        json={"includeGridData": True, "dataFilters": []},
    )
    all_resp = asyncio.run(gf.answer(all_req, fetch))
    assert all_resp.status_code == 200
    assert len(all_resp.json()["sheets"]) == 2
    assert asked[-1].params == {"ranges": ["'Tab A'!A:ZZ", "'Tab B'!A:ZZ"]}


def test_values_batch_update_fans_out_to_put_and_aggregates_totals() -> None:
    gf = GoogleFiles()
    asked: list[Asked] = []

    async def fetch(call: Asked) -> str:
        asked.append(call)
        if "/values/" not in call.url:
            return json.dumps({"error": {"code": 404, "message": f"No handler for {call.method}"}})
        body_dict = json_object(call.body) or {}
        values: list[list[Any]] = list(body_dict.get("values") or [])
        rows = len(values)
        cols = max((len(r) for r in values), default=0)
        range_str = unquote(call.url.split("/values/", 1)[1])
        return json.dumps(
            {
                "spreadsheetId": "ss_inv_tracker",
                "updatedRange": range_str,
                "updatedRows": rows,
                "updatedColumns": cols,
                "updatedCells": rows * cols,
                "updatedData": {"range": range_str, "majorDimension": "ROWS", "values": values},
            }
        )

    payload = {
        "valueInputOption": "RAW",
        "includeValuesInResponse": True,
        "data": [
            {
                "range": "'Pending Invoices'!E1:F1",
                "majorDimension": "ROWS",
                "values": [["Date", "Due Date"]],
            },
            {
                "range": "'Pending Invoices'!A2:F2",
                "majorDimension": "ROWS",
                "values": [["Acme", "INV-1", "$100", "", "2026-01-28", "2026-02-27"]],
            },
        ],
    }
    resp = asyncio.run(
        gf.answer(
            httpx.Request("POST", f"{_BASE}/ss_inv_tracker/values:batchUpdate", json=payload), fetch
        )
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["spreadsheetId"] == "ss_inv_tracker"
    assert (
        body["totalUpdatedRows"],
        body["totalUpdatedColumns"],
        body["totalUpdatedCells"],
        body["totalUpdatedSheets"],
    ) == (2, 6, 8, 1)
    assert len(body["responses"]) == 2
    assert "updatedData" in body["responses"][0]
    assert [a.method for a in asked] == ["PUT", "PUT"]
    assert [a.params for a in asked] == [
        {"valueInputOption": "RAW"},
        {"valueInputOption": "RAW"},
    ]
    assert [unquote(a.url.split("/values/", 1)[1]) for a in asked] == [
        "'Pending Invoices'!E1:F1",
        "'Pending Invoices'!A2:F2",
    ]


def test_values_batch_update_handles_columns_omitted_response_data_empty_and_errors() -> None:
    gf = GoogleFiles()
    asked: list[Asked] = []

    async def fetch(call: Asked) -> str:
        asked.append(call)
        if "/values/" not in call.url:
            return json.dumps({"error": {"code": 404, "message": f"No handler for {call.method}"}})
        range_str = unquote(call.url.split("/values/", 1)[1])
        if "BadTab" in range_str:
            return json.dumps(
                {"error": {"code": 400, "message": f"Unable to parse range: {range_str}"}}
            )
        body_dict = json_object(call.body) or {}
        values: list[list[Any]] = list(body_dict.get("values") or [])
        return json.dumps(
            {
                "spreadsheetId": "ss_1",
                "updatedRange": range_str,
                "updatedRows": len(values),
                "updatedColumns": max((len(r) for r in values), default=0),
                "updatedCells": sum(len(r) for r in values),
                "updatedData": {"range": range_str, "majorDimension": "ROWS", "values": values},
            }
        )

    col_payload = {
        "valueInputOption": "USER_ENTERED",
        "data": [
            {
                "range": "'Bob''s Sheet'!A1:B2",
                "majorDimension": "COLUMNS",
                "values": [["h1", "v1"], ["h2", "v2"]],
            }
        ],
    }
    col_resp = asyncio.run(
        gf.answer(
            httpx.Request("POST", f"{_BASE}/ss_1/values:batchUpdate", json=col_payload), fetch
        )
    )
    assert col_resp.status_code == 200
    assert "updatedData" not in col_resp.json()["responses"][0]
    assert unquote(asked[-1].url.split("/values/", 1)[1]) == "Bob's Sheet!A1:B2"
    assert asked[-1].body["values"] == [["h1", "h2"], ["v1", "v2"]]

    empty_resp = asyncio.run(
        gf.answer(
            httpx.Request("POST", f"{_BASE}/ss_1/values:batchUpdate", json={"data": []}), fetch
        )
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json() == {
        "spreadsheetId": "ss_1",
        "totalUpdatedRows": 0,
        "totalUpdatedColumns": 0,
        "totalUpdatedCells": 0,
        "totalUpdatedSheets": 0,
        "responses": [],
    }

    bad_resp = asyncio.run(
        gf.answer(
            httpx.Request(
                "POST",
                f"{_BASE}/ss_1/values:batchUpdate",
                json={"data": [{"range": "'BadTab'!A1", "values": [["x"]]}]},
            ),
            fetch,
        )
    )
    assert bad_resp.status_code == 400
    assert "Unable to parse range" in bad_resp.json()["error"]["message"]


def test_quoted_tab_and_a1_ranges_are_normalized_across_all_value_endpoints() -> None:
    gf = GoogleFiles()

    # Path-based endpoints: bare quoted tab names fail in AutomationBench without `!A:ZZ`.
    get_asked = gf.asked(httpx.Request("GET", f"{_BASE}/ss_1/values/%27Industry%20Restrictions%27"))
    assert unquote(get_asked.url.split("/values/", 1)[1]) == "'Industry Restrictions'!A:ZZ"

    put_asked = gf.asked(
        httpx.Request(
            "PUT",
            f"{_BASE}/ss_1/values/%27Q2%20Balances%27",
            params={"valueInputOption": "RAW"},
            json={"range": "'Q2 Balances'", "values": [["a", "b"]]},
        )
    )
    assert unquote(put_asked.url.split("/values/", 1)[1]) == "'Q2 Balances'!A:ZZ"
    assert put_asked.body["range"] == "'Q2 Balances'!A:ZZ"

    append_asked = gf.asked(
        httpx.Request(
            "POST",
            f"{_BASE}/ss_1/values/%27Q2%20Balances%27:append",
            params={"valueInputOption": "RAW"},
            json={"values": [["a"]]},
        )
    )
    assert append_asked.url.endswith(":append")
    assert unquote(append_asked.url.split("/values/", 1)[1]) == "'Q2 Balances'!A:ZZ:append"

    clear_asked = gf.asked(
        httpx.Request("POST", f"{_BASE}/ss_1/values/%27Q2%20Balances%27:clear", json={})
    )
    assert clear_asked.url.endswith(":clear")
    assert unquote(clear_asked.url.split("/values/", 1)[1]) == "'Q2 Balances'!A:ZZ:clear"

    # Escaped single quotes inside quoted sheet names are unescaped for AutomationBench.
    apos_path = gf.asked(
        httpx.Request("GET", f"{_BASE}/ss_1/values/%27Bob%27%27s%20Sheet%27%21A1:C5")
    )
    assert unquote(apos_path.url.split("/values/", 1)[1]) == "Bob's Sheet!A1:C5"

    # batchGet preserves bare A1 ranges, normalizes quoted tabs (including A1-like tab names),
    # and unescapes doubled apostrophes.
    batch_asked = gf.asked(
        httpx.Request(
            "GET",
            f"{_BASE}/ss_1/values:batchGet",
            params=[
                ("ranges", "A1:B3"),
                ("ranges", "'Q2'"),
                ("ranges", "'Bob''s Sheet'"),
                ("ranges", "'Bob''s Sheet'!A1:C5"),
                ("ranges", "'Rates'"),
            ],
        )
    )
    assert batch_asked.params == {
        "ranges": [
            "A1:B3",
            "'Q2'!A:ZZ",
            "Bob's Sheet!A:ZZ",
            "Bob's Sheet!A1:C5",
            "'Rates'!A:ZZ",
        ]
    }

    # Row-id shorthand, lookup, and bare A1 path ranges stay untouched.
    bare_a1 = gf.asked(httpx.Request("GET", f"{_BASE}/ss_1/values/A1:B3"))
    assert bare_a1.url == f"{_BASE}/ss_1/values/A1:B3"
    rows_put = gf.asked(
        httpx.Request("PUT", f"{_BASE}/ss_1/values/ws_1/rows/row_1", json={"cells": {}})
    )
    assert rows_put.url == f"{_BASE}/ss_1/values/ws_1/rows/row_1"
    shorthand_put = gf.asked(
        httpx.Request("PUT", f"{_BASE}/ss_1/values/ws_1/row_1", json={"cells": {}})
    )
    assert shorthand_put.url == f"{_BASE}/ss_1/values/ws_1/row_1"
    lookup_get = gf.asked(
        httpx.Request("GET", f"{_BASE}/ss_1/values/ws_1:lookup", params={"lookupKey": "a"})
    )
    assert lookup_get.url == f"{_BASE}/ss_1/values/ws_1:lookup"
