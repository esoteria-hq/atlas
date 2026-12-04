"""Drive search names a removed follow-up file only after a complete, successful search."""

import pytest
from fastapi.testclient import TestClient

from tests.api.drive_follow_up_cases import PIPELINE, USER, placed_as
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import GOOGLE_SHEET, DriveFile

pytestmark = pytest.mark.usefixtures("pages_look_fine")


def test_a_later_chat_s_search_names_a_sheet_the_rep_trashed_and_atlas_s_last_version_of_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    made = run_tool(fake_openai, rpc, "WriteDocument", PIPELINE).result
    [sheet] = placed_as(fake_google, GOOGLE_SHEET)
    sheet.trashed = True

    found = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "pipeline"}).result

    assert found["files"] == []
    assert found["removed"] == [
        {
            "account": USER,
            "name": "Q4 pipeline",
            "app": "Google Sheets",
            "published_id": made["file"]["id"],
        }
    ]
    assert "WriteDocument" in found["message"]
    assert sheet.trashed


def lookups_of(fake_google: FakeGoogle, since: int, sheets: list[DriveFile]) -> list[object]:
    """Each time Atlas looked for one of `sheets` in the drive after the first `since` requests."""
    paths = {f"/drive/v3/files/{sheet.file_id}" for sheet in sheets}
    return [r for r in fake_google.requests[since:] if r.method == "GET" and r.url.path in paths]


def test_a_search_that_failed_looks_for_none_of_atlas_s_files(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    refused = {"error": {"code": 400, "message": "Invalid query", "errors": [{"reason": "x"}]}}
    fake_google.answer("GET", "www.googleapis.com", "/drive/v3/files", refused, status=400)
    since = len(fake_google.requests)

    found = run_tool(fake_openai, rpc, "SearchConnectedFiles", {"name": "pipeline"}).result

    assert found["problems"]
    assert "removed" not in found
    assert lookups_of(fake_google, since, placed_as(fake_google, GOOGLE_SHEET)) == []


def test_a_search_that_filled_its_page_looks_for_none_of_atlas_s_files(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, USER)
    run_tool(fake_openai, rpc, "WriteDocument", PIPELINE)
    run_tool(fake_openai, rpc, "WriteDocument", {**PIPELINE, "name": "Pipeline West.xlsx"})
    since = len(fake_google.requests)

    found = run_tool(
        fake_openai, rpc, "SearchConnectedFiles", {"name": "pipeline", "max_results": 1}
    ).result

    assert len(found["files"]) == 1
    assert "removed" not in found
    assert lookups_of(fake_google, since, placed_as(fake_google, GOOGLE_SHEET)) == []
