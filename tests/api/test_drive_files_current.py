"""Preview and Download show a Google Drive file as it is now: a Sheet's grid and its .xlsx with
the rep's own edits, a Doc's or Slides file's current pages and its .docx or .pptx; a Drive that
can't be read gives the version Atlas made marked stale, a trashed one that version marked removed,
which the file card then says
(.scratch/drive-files/issues/06-current-google-version-in-preview-and-download.md)."""

import base64
import io
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.document_models import DocumentSpec, Generated
from atlas.integrations import document_runtime
from tests.api.drive_file_reads import cells, downloaded, make, previewed
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES, DriveFile
from tests.fakes.office_pages import pdf_of

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

REP = "rep@example.com"
PIPELINE: dict[str, Any] = {
    "name": "Q4 pipeline.xlsx",
    "save_to_drive": True,
    "google_format": True,
    "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
}
AS_ATLAS_MADE = [["Account", "Amount"], ["Acme", "120"]]


def placed(fake_google: FakeGoogle, google_type: str) -> DriveFile:
    [found] = [f for f in fake_google.drive(REP).files if f.mime_type == google_type]
    return found


def test_a_cell_the_rep_changed_in_the_sheet_shows_in_the_preview_grid(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    placed(fake_google, GOOGLE_SHEET).sheets["Deals"][1][1] = "150"

    assert rpc.call("artifact.sheets", {"id": file_id}) == {
        "sheets": [
            {"name": "Deals", "rows": [["Account", "Amount"], ["Acme", "150"]], "truncated": False}
        ],
        "drive_state": "current",
    }


def test_download_is_the_sheet_as_the_rep_left_it_as_an_xlsx(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    placed(fake_google, GOOGLE_SHEET).sheets["Deals"].append(["Globex", "75"])

    content, state = downloaded(rpc, file_id)

    assert state == "current"
    assert cells(content) == [*AS_ATLAS_MADE, ["Globex", "75"]]


@pytest.mark.parametrize(
    ("made", "google_type"),
    [
        (
            {
                "name": "Acme proposal.docx",
                "save_to_drive": True,
                "google_format": True,
                "title": "Acme",
                "blocks": [{"text": "Hi"}],
            },
            GOOGLE_DOC,
        ),
        (
            {
                "name": "Acme pitch.pptx",
                "save_to_drive": True,
                "google_format": True,
                "slides": [{"title": "Why Acme"}],
            },
            GOOGLE_SLIDES,
        ),
    ],
    ids=["document", "deck"],
)
def test_a_doc_or_slides_preview_is_the_current_exports_pages(
    made: dict[str, Any],
    google_type: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = make(fake_openai, rpc, made)
    # The rep added two pages in the browser.
    placed(fake_google, google_type).exports["application/pdf"] = pdf_of(3)

    assert previewed(rpc, file_id) == (pdf_of(3), "current")


def test_download_of_a_doc_is_the_docx_of_its_words_now(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    import docx

    connect_google(rpc, browser, fake_google, REP)
    made = {
        "name": "Acme proposal.docx",
        "save_to_drive": True,
        "google_format": True,
        "title": "Acme",
        "blocks": [{"text": "Hi"}],
    }
    file_id = make(fake_openai, rpc, made)
    placed(fake_google, GOOGLE_DOC).text = "Hi Priya\nPricing is attached."

    content, state = downloaded(rpc, file_id)

    words = [p.text for p in docx.Document(io.BytesIO(content)).paragraphs]
    assert (words, state) == (["Hi Priya", "Pricing is attached."], "current")


def test_an_unreachable_drive_gives_the_version_atlas_made_marked_stale(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    sheet = placed(fake_google, GOOGLE_SHEET)
    sheet.sheets["Deals"][1][1] = "150"
    fake_google.answer("GET", "www.googleapis.com", f"/drive/v3/files/{sheet.file_id}", {}, 500)

    grid = rpc.call("artifact.sheets", {"id": file_id})
    content, state = downloaded(rpc, file_id)

    assert (grid["sheets"][0]["rows"], grid["drive_state"]) == (AS_ATLAS_MADE, "stale")
    assert (cells(content), state) == (AS_ATLAS_MADE, "stale")
    file = rpc.call("artifact.get", {"id": file_id})["file"]
    assert file["drive_problem"] is None
    assert file["drive_file"]["link"] == sheet.link


def test_a_broken_google_connection_gives_the_version_atlas_made_marked_stale(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    placed(fake_google, GOOGLE_SHEET).sheets["Deals"][1][1] = "150"
    fake_google.revoke_sign_in(REP)

    grid = rpc.call("artifact.sheets", {"id": file_id})

    assert (grid["sheets"][0]["rows"], grid["drive_state"]) == (AS_ATLAS_MADE, "stale")


def test_a_trashed_drive_file_gives_the_version_atlas_made_and_the_card_says_it_was_removed(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    file_id = make(fake_openai, rpc, PIPELINE)
    sheet = placed(fake_google, GOOGLE_SHEET)
    sheet.sheets["Deals"][1][1] = "150"
    sheet.trashed = True

    grid = rpc.call("artifact.sheets", {"id": file_id})
    content, state = downloaded(rpc, file_id)

    assert (grid["sheets"][0]["rows"], grid["drive_state"]) == (AS_ATLAS_MADE, "removed")
    assert (cells(content), state) == (AS_ATLAS_MADE, "removed")
    assert rpc.call("artifact.get", {"id": file_id})["file"]["drive_problem"] == "removed"

    sheet.trashed = False
    assert rpc.call("artifact.sheets", {"id": file_id})["drive_state"] == "current"
    assert rpc.call("artifact.get", {"id": file_id})["file"]["drive_problem"] is None


def test_a_trashed_doc_previews_the_pages_atlas_made(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    previews_atlas_makes(monkeypatch, pdf_of(1))
    made = {
        "name": "Acme proposal.docx",
        "save_to_drive": True,
        "google_format": True,
        "title": "Acme",
        "blocks": [{"text": "Hi"}],
    }
    file_id = make(fake_openai, rpc, made)
    doc = placed(fake_google, GOOGLE_DOC)
    doc.exports["application/pdf"] = pdf_of(3)
    doc.trashed = True

    assert previewed(rpc, file_id) == (pdf_of(1), "removed")


def previews_atlas_makes(monkeypatch: pytest.MonkeyPatch, pdf: bytes) -> None:
    """The document worker renders `pdf` as each file's preview, as it does where LibreOffice is
    installed."""
    made = document_runtime.generate

    async def generate(spec: DocumentSpec, source: bytes, *_: object) -> Generated:
        result = await made(spec, source)
        result.preview = base64.b64encode(pdf).decode()
        return result

    monkeypatch.setattr(document_runtime, "generate", generate)
