"""Google Sheets value reads escape single quotes in sheet tab titles."""

import httpx
import pytest

from atlas.integrations import google_drive

pytestmark = pytest.mark.anyio


async def test_sheet_values_escapes_single_quotes_in_sheet_titles() -> None:
    requested_ranges: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/values:batchGet"):
            ranges = request.url.params.get_list("ranges")
            requested_ranges.append(ranges)
            return httpx.Response(200, json={"valueRanges": [{"values": [["Item", "Amount"]]}]})
        return httpx.Response(
            200,
            json={"sheets": [{"properties": {"title": "Q1's Budget"}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        all_tabs = await google_drive.sheet_values(http, "token", "sheet-1")
        one_tab = await google_drive.sheet_values(http, "token", "sheet-1", only="Q1's Budget")

    assert all_tabs == [("Q1's Budget", [["Item", "Amount"]])]
    assert one_tab == [("Q1's Budget", [["Item", "Amount"]])]
    assert requested_ranges == [["'Q1''s Budget'"], ["'Q1''s Budget'"]]
