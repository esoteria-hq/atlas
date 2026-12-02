"""Preview and Download show a OneDrive file as it is now: a workbook's sheet grid and its bytes
with the rep's own edits, a Word document's or deck's pages as Graph converts the current file to
a PDF; an unreachable OneDrive gives the version Atlas made marked stale, a deleted file that
version marked removed, which the file card then says
(.scratch/drive-files/issues/07-current-onedrive-version-in-preview-and-download.md)."""

import base64
import io
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from tests.api.drive_file_reads import cells, downloaded, make, previewed
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.fakes.documents import docx_with, pptx_with, xlsx_with
from tests.fakes.fake_microsoft import FakeMicrosoft, OneDriveFile
from tests.fakes.fake_openai import FakeOpenAI

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

REP = "rep@contoso.com"
PIPELINE: dict[str, Any] = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
AS_ATLAS_MADE = [["Account", "Amount"], ["Acme", "120"]]
# What the rep made of the workbook in Excel on the web.
EDITED: dict[str, list[list[object]]] = {
    "Deals": [["Account", "Amount"], ["Acme", 150], ["Globex", 75]]
}


def placed(fake_microsoft: FakeMicrosoft) -> OneDriveFile:
    [found] = [f for f in fake_microsoft.drive(REP).files if not f.folder]
    return found


def test_a_workbook_the_rep_changed_in_onedrive_shows_in_the_preview_and_the_download(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    # One workbook: its zip's times differ from a second one made a moment later.
    edited = xlsx_with(EDITED)
    placed(fake_microsoft).content = edited

    grid = rpc.call("artifact.sheets", {"id": file_id})
    content, state = downloaded(rpc, file_id)

    rows = [["Account", "Amount"], ["Acme", "150"], ["Globex", "75"]]
    assert grid == {
        "sheets": [{"name": "Deals", "rows": rows, "truncated": False}],
        "drive_state": "current",
    }
    assert (content, state) == (edited, "current")


@pytest.mark.parametrize(
    ("made", "edited", "pages"),
    [
        (
            {
                "name": "Acme proposal.docx",
                "save_to_drive": True,
                "title": "Acme",
                "blocks": [{"text": "Hi"}],
            },
            docx_with("Hi Priya", "Pricing is attached."),
            1,
        ),
        (
            {"name": "Acme pitch.pptx", "save_to_drive": True, "slides": [{"title": "Why Acme"}]},
            pptx_with("Why Acme", "Pricing", "Next steps"),
            3,
        ),
    ],
    ids=["document", "deck"],
)
def test_a_word_or_powerpoint_preview_is_the_current_files_pages(
    made: dict[str, Any],
    edited: bytes,
    pages: int,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    file_id = make(fake_openai, rpc, made)
    placed(fake_microsoft).content = edited

    content, state = previewed(rpc, file_id)

    assert (len(PdfReader(io.BytesIO(content)).pages), state) == (pages, "current")
    assert downloaded(rpc, file_id) == (edited, "current")


def test_an_unreachable_onedrive_gives_the_version_atlas_made_marked_stale(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    workbook = placed(fake_microsoft)
    workbook.content = xlsx_with(EDITED)
    item = f"/drives/{workbook.drive_id}/items/{workbook.item_id}"
    fake_microsoft.answer("GET", item, {"error": {"code": "generalException"}}, 500)

    grid = rpc.call("artifact.sheets", {"id": file_id})
    content, state = downloaded(rpc, file_id)

    assert (grid["sheets"][0]["rows"], grid["drive_state"]) == (AS_ATLAS_MADE, "stale")
    assert (cells(content), state) == (AS_ATLAS_MADE, "stale")
    assert rpc.call("artifact.get", {"id": file_id})["file"]["drive_problem"] is None


def test_a_deleted_onedrive_file_gives_the_version_atlas_made_and_the_card_says_it_was_removed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    made = base64.b64decode(rpc.call("artifact.read", {"id": file_id})["data"])
    workbook = placed(fake_microsoft)
    workbook.content = xlsx_with(EDITED)
    workbook.deleted = True

    grid = rpc.call("artifact.sheets", {"id": file_id})

    assert (grid["sheets"][0]["rows"], grid["drive_state"]) == (AS_ATLAS_MADE, "removed")
    assert downloaded(rpc, file_id) == (made, "removed")
    assert rpc.call("artifact.get", {"id": file_id})["file"]["drive_problem"] == "removed"
