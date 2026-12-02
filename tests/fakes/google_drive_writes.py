"""Drive's writes in the fake Google: resumable uploads, of a new file or of new content for a file
already there, converted on upload when the metadata names a Google type for an Office file's
bytes (each converted file records the type it came from): a workbook becomes a Sheet (its cells as
text, a formula as written, its charts counted), a Word document a Doc (its words, and a PDF of a
page more than its page breaks), a deck a Slides file (its slides counted, its words, a PDF of a
page a slide); a legacy .xls, .doc or .ppt converts to its Google kind with nothing read from it.
`losing` makes each conversion after lose something, as Google's sometimes do: "chart" (one),
"formula" (each becomes its cached value) or "slide" (the last). `refusing` (a status, Drive's
reason and its words) makes Drive refuse each upload after, as it does one past the rep's storage.
Folders are made by `files.create`. Each new file gets the next `drive-N` id."""

import io
import itertools
import json
import re
import zipfile
from collections.abc import Callable
from typing import Any, Literal

import httpx

from tests.fakes.google_data import (
    FOLDER,
    GOOGLE_DOC,
    GOOGLE_SHEET,
    GOOGLE_SLIDES,
    DriveBox,
    DriveFile,
    file_json,
)
from tests.fakes.office_pages import office_pdf, pdf_of

type Json = dict[str, Any]
type Loss = Literal["chart", "formula", "slide"]

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
# Where each Google type opens, and what it converts from: the Office file and its legacy type.
_GOOGLE: dict[str, tuple[str, tuple[str, str]]] = {
    GOOGLE_SHEET: ("spreadsheets", (_XLSX, "application/vnd.ms-excel")),
    GOOGLE_DOC: ("document", (_DOCX, "application/msword")),
    GOOGLE_SLIDES: ("presentation", (_PPTX, "application/vnd.ms-powerpoint")),
}
_UPLOADS = "https://www.googleapis.com/upload/drive/v3/files"


class DriveWrites:
    """`drive(address)` is the account's Drive; `lose_response()` says, once, that Drive's
    reply to an upload it accepted is lost on the way back."""

    def __init__(self, drive: Callable[[str], DriveBox], lose_response: Callable[[], bool]) -> None:
        self._drive = drive
        self._lose_response = lose_response
        self._ids = itertools.count(1)
        self.losing: set[Loss] = set()
        self.refusing: tuple[int, str, str] | None = None
        # Called with the file whose content an upload replaces, as the upload begins: the rep
        # editing it after Atlas last read it and before the new content lands.
        self.replacing: Callable[[DriveFile], None] | None = None
        # Uploads begun and not yet sent: whose Drive, the file whose content they replace (None
        # for a new file), the metadata and the type of the bytes coming.
        self._begun: dict[str, tuple[str, str | None, Json, str]] = {}

    def begin(self, address: str, request: httpx.Request, file_id: str | None) -> httpx.Response:
        """A resumable upload begun as Drive does: metadata now, the bytes to its session URL."""
        if request.url.params.get("uploadType") != "resumable":
            return _error(400, "badRequest", "Only resumable uploads here.")
        if self.refusing is not None:
            return _error(*self.refusing)
        found = self._drive(address).find(file_id) if file_id is not None else None
        if file_id is not None and found is None:
            return _error(404, "notFound", f"File not found: {file_id}.")
        if found is not None and self.replacing is not None:
            self.replacing(found)
        metadata: Json = json.loads(request.content or b"{}")
        upload_id = f"upload-{next(self._ids)}"
        sent_as = request.headers.get("x-upload-content-type", metadata.get("mimeType", ""))
        self._begun[upload_id] = (address, file_id, metadata, sent_as)
        location = f"{_UPLOADS}?uploadType=resumable&upload_id={upload_id}"
        return httpx.Response(200, headers={"location": location})

    def send(self, request: httpx.Request) -> httpx.Response:
        begun = self._begun.pop(request.url.params.get("upload_id", ""), None)
        if begun is None:
            return _error(404, "notFound", "The upload session doesn't exist.")
        address, file_id, metadata, sent_as = begun
        drive = self._drive(address)
        if file_id is None:
            placed = DriveFile(
                f"drive-{next(self._ids)}",
                metadata["name"],
                metadata.get("mimeType", sent_as),
                parents=list(metadata.get("parents", [])),
            )
            drive.files.append(placed)
        else:
            found = drive.find(file_id)
            assert found is not None
            placed = found
            placed.name = metadata.get("name", placed.name)
        _put(placed, sent_as, request.content, self.losing)
        if self._lose_response():
            raise httpx.ReadTimeout(
                "Drive accepted the upload but its reply was lost", request=request
            )
        return httpx.Response(200, json=file_json(placed, address))

    def create(self, address: str, request: httpx.Request) -> httpx.Response:
        """`files.create` with metadata alone: Atlas makes only folders this way."""
        metadata: Json = json.loads(request.content)
        if metadata.get("mimeType") != FOLDER:
            return _error(400, "badRequest", "The fake makes only folders without content.")
        folder = DriveFile(
            f"drive-{next(self._ids)}",
            metadata["name"],
            FOLDER,
            parents=list(metadata.get("parents", [])),
        )
        self._drive(address).files.append(folder)
        return httpx.Response(200, json=file_json(folder, address))


def _put(placed: DriveFile, sent_as: str, content: bytes, losing: set[Loss]) -> None:
    """The bytes as the file's content: an Office file sent into a Google type is converted, as
    Drive converts an upload whose metadata names one."""
    google = _GOOGLE.get(placed.mime_type)
    if google is None or sent_as not in google[1]:
        placed.content = content
        return
    placed.converted_from = sent_as
    placed.link = f"https://docs.google.com/{google[0]}/d/{placed.file_id}/edit"
    if sent_as == _XLSX:
        placed.sheets = _cells(content, losing)
        placed.charts = max(0, _parts(content, r"xl/charts/chart\d+\.xml") - ("chart" in losing))
    elif sent_as == _DOCX:
        placed.text = _words(content)
        placed.exports["application/pdf"] = office_pdf(content)
    elif sent_as == _PPTX:
        placed.content = content
        placed.slides = max(0, _parts(content, r"ppt/slides/slide\d+\.xml") - ("slide" in losing))
        placed.exports["application/pdf"] = pdf_of(placed.slides)


def _cells(content: bytes, losing: set[Loss]) -> dict[str, list[list[str]]]:
    """Each sheet's rows as text, a formula as written (or, losing formulas, its cached value),
    blank cells past a row's last dropped."""
    import openpyxl

    workbook = openpyxl.load_workbook(io.BytesIO(content), data_only="formula" in losing)
    sheets: dict[str, list[list[str]]] = {}
    for sheet in workbook.worksheets:
        rows = [
            ["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)
        ]
        sheets[sheet.title] = [_trimmed(row) for row in rows]
    return sheets


def _words(content: bytes) -> str:
    import docx

    return "\n".join(paragraph.text for paragraph in docx.Document(io.BytesIO(content)).paragraphs)


def _parts(content: bytes, name: str) -> int:
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        return sum(1 for part in package.namelist() if re.fullmatch(name, part))


def _trimmed(row: list[str]) -> list[str]:
    while row and row[-1] == "":
        row = row[:-1]
    return row


def _error(status: int, reason: str, message: str) -> httpx.Response:
    return httpx.Response(
        status,
        json={"error": {"code": status, "message": message, "errors": [{"reason": reason}]}},
    )
