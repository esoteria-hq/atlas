"""The fake Google's Sheets reads, over the Sheets in its Drive: a Sheet's sheet titles (its charts
on the first) and each sheet's cells, a formula as written (edits, and Docs and Slides, are
`tests.fakes.google_edits`); and Drive's export of a Docs, Sheets or Slides file: an export set in
its `exports` (None: Drive refuses that format), else a PDF, its text, or the Office file of its
kind made from what it holds now (a Sheet's cells, a Doc's text, a Slides file's deck)."""

from typing import Any

import httpx

from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES, DriveBox, DriveFile
from tests.fakes.office_pages import DOCX, PPTX, XLSX

type Json = dict[str, Any]


def sheets_answer(drive: DriveBox, request: httpx.Request, path: str) -> httpx.Response:
    sheet_id, _, rest = path.removeprefix("/v4/spreadsheets/").partition("/")
    found = drive.find(sheet_id)
    if found is None or found.mime_type != GOOGLE_SHEET:
        return not_found()
    if rest == "values:batchGet":
        ranges = request.url.params.get_list("ranges")
        values = [
            {"range": f"'{r}'!A1:Z1000", "values": found.sheets.get(r.strip("'"), [])}
            for r in ranges
        ]
        return httpx.Response(200, json={"valueRanges": values})
    titles: list[Json] = [{"properties": {"title": title}} for title in found.sheets]
    if titles and found.charts:
        titles[0]["charts"] = [{"chartId": n} for n in range(1, found.charts + 1)]
    return httpx.Response(200, json={"properties": {"title": found.name}, "sheets": titles})


def not_found() -> httpx.Response:
    return httpx.Response(
        404,
        json={
            "error": {
                "code": 404,
                "message": "Requested entity was not found.",
                "errors": [{"reason": "notFound"}],
            }
        },
    )


def export_answer(found: DriveFile, wanted: str) -> httpx.Response:
    if found.mime_type not in (GOOGLE_DOC, GOOGLE_SLIDES, GOOGLE_SHEET):
        return _refused(403, "fileNotExportable", "Export only supports Docs Editors files.")
    if wanted in found.exports:
        body = found.exports[wanted]
        if body is None:
            return _refused(403, "exportFormatNotSupported", "This export format is unavailable.")
    elif wanted == "application/pdf":
        body = b"%PDF-1.4 exported"
    elif wanted == "text/plain" or (wanted == "text/markdown" and found.mime_type == GOOGLE_DOC):
        body = found.text.encode()
    elif (found.mime_type, wanted) in _OFFICE:
        body = _OFFICE[(found.mime_type, wanted)](found)
    else:
        return _refused(400, "exportFormatNotSupported", "Unsupported export format.")
    return httpx.Response(200, content=body, headers={"content-type": wanted})


def _workbook(found: DriveFile) -> bytes:
    from tests.fakes.documents import xlsx_with

    return xlsx_with(
        {title: [list[object](row) for row in rows] for title, rows in found.sheets.items()}
    )


def _document(found: DriveFile) -> bytes:
    from tests.fakes.documents import docx_with

    return docx_with(*found.text.split("\n"))


def _deck(found: DriveFile) -> bytes:
    from tests.fakes.documents import pptx_with

    return found.content or pptx_with(found.text)


_OFFICE = {
    (GOOGLE_SHEET, XLSX): _workbook,
    (GOOGLE_DOC, DOCX): _document,
    (GOOGLE_SLIDES, PPTX): _deck,
}


def _refused(status: int, reason: str, message: str) -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"code": status, "message": message, "errors": [{"reason": reason}]}}
    )
