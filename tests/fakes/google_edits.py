"""The fake Google's edits of the Docs, Sheets and Slides files in its Drive: a Sheet's values
written (`values.update`, `values.append`, `values:batchUpdate`) into its cells; a Doc read with its
`revisionId` and edited by `batchUpdate` (`insertText` by position, `replaceAllText`); a Slides
file read with its title and each slide's words (a paragraph of the file's `text` each) and its
`batchUpdate` (`createSlide`, `replaceAllText`). A Docs or Slides batch naming a
`writeControl.requiredRevisionId` other than the file's revision now is refused as Google refuses
it, so an edit worked out before the rep's own is never made; each edit made is the next revision. A
file that isn't there, or isn't of the API's kind, is not found."""

import re
from typing import Any

import httpx

from tests.fakes.google_data import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES, DriveBox, DriveFile

type Json = dict[str, Any]


def edit_answer(
    drive: DriveBox, method: str, host: str, path: str, body: Json | None
) -> httpx.Response:
    """What Docs, Sheets or Slides answer a read or write of a file in `drive` at `path`."""
    body = body or {}
    if host == "sheets.googleapis.com":
        return _sheets(drive, method, path, body)
    kinds = {"docs.googleapis.com": GOOGLE_DOC, "slides.googleapis.com": GOOGLE_SLIDES}
    prefix = "/v1/documents/" if host == "docs.googleapis.com" else "/v1/presentations/"
    file_id, _, action = path.removeprefix(prefix).partition(":")
    found = drive.find(file_id)
    if found is None or found.mime_type != kinds[host]:
        return _error(404, "NOT_FOUND", "Requested entity was not found.")
    if method == "GET":
        return httpx.Response(200, json=_read(found))
    if action != "batchUpdate":
        return _error(404, "NOT_FOUND", f"The fake has no {method} {path}.")
    wanted = body.get("writeControl", {}).get("requiredRevisionId")
    if wanted is not None and wanted != _revision(found):
        return _error(
            400,
            "INVALID_ARGUMENT",
            f"The required revision ID '{wanted}' does not match the latest revision.",
        )
    for request in body.get("requests", []):
        if not _apply(found, request):
            return _error(400, "INVALID_ARGUMENT", f"The fake can't make {list(request)}.")
    found.revision += 1
    return httpx.Response(
        200,
        json={
            "replies": [{} for _ in body.get("requests", [])],
            "writeControl": {"requiredRevisionId": _revision(found)},
        },
    )


def _read(found: DriveFile) -> Json:
    if found.mime_type == GOOGLE_SLIDES:
        words = found.text.split("\n\n") if found.text else []
        slides = [
            {
                "objectId": f"slide-{n}",
                "pageElements": _shape(words[n - 1] if n <= len(words) else ""),
            }
            for n in range(1, max(found.slides, len(words)) + 1)
        ]
        return {
            "presentationId": found.file_id,
            "title": found.name,
            "revisionId": _revision(found),
            "slides": slides,
        }
    content: list[Json] = []
    index = 1
    for line in found.text.split("\n"):
        end = index + len(line) + 1
        run = {"startIndex": index, "endIndex": end, "textRun": {"content": line + "\n"}}
        content.append({"startIndex": index, "endIndex": end, "paragraph": {"elements": [run]}})
        index = end
    return {
        "documentId": found.file_id,
        "title": found.name,
        "revisionId": _revision(found),
        "body": {"content": content},
    }


def _shape(words: str) -> list[Json]:
    """A slide's one text box holding `words`, as Slides gives it; none for no words."""
    if not words:
        return []
    run = {"textRun": {"content": words + "\n"}}
    return [{"objectId": "box", "shape": {"text": {"textElements": [run]}}}]


def _apply(found: DriveFile, request: Json) -> bool:
    if "replaceAllText" in request:
        replacing = request["replaceAllText"]
        found.text = found.text.replace(
            replacing["containsText"]["text"], replacing.get("replaceText", "")
        )
        return True
    if "insertText" in request and found.mime_type == GOOGLE_DOC:
        inserting = request["insertText"]
        at = int(inserting["location"]["index"]) - 1
        found.text = found.text[:at] + inserting["text"] + found.text[at:]
        return True
    if "createSlide" in request and found.mime_type == GOOGLE_SLIDES:
        found.slides += 1
        return True
    return False


def _revision(found: DriveFile) -> str:
    return f"rev-{found.revision}"


def _sheets(drive: DriveBox, method: str, path: str, body: Json) -> httpx.Response:
    sheet_id, _, rest = path.removeprefix("/v4/spreadsheets/").partition("/")
    if ":" in sheet_id:
        return _error(404, "NOT_FOUND", f"The fake has no {method} {path}.")
    found = drive.find(sheet_id)
    if found is None or found.mime_type != GOOGLE_SHEET:
        return _error(404, "NOT_FOUND", "Requested entity was not found.")
    if (method, rest) == ("POST", "values:batchUpdate"):
        for each in body.get("data", []):
            _write(found, each["range"], each.get("values", []), append=False)
        return httpx.Response(200, json={"spreadsheetId": found.file_id})
    written = rest.removeprefix("values/")
    if method == "PUT" and written != rest:
        _write(found, written, body.get("values", []), append=False)
    elif method == "POST" and written.endswith(":append"):
        _write(found, written.removesuffix(":append"), body.get("values", []), append=True)
    else:
        return _error(404, "NOT_FOUND", f"The fake has no {method} {path}.")
    return httpx.Response(200, json={"spreadsheetId": found.file_id})


def _write(found: DriveFile, a1: str, values: list[list[Any]], *, append: bool) -> None:
    """`values` into the cells `a1` names ("Deals!C1:C2", "Deals"), or after its last row."""
    title, _, cells = a1.rpartition("!")
    if not title:
        title, cells = cells, ""
    rows = found.sheets.setdefault(title.strip("'"), [])
    start = re.match(r"([A-Z]+)(\d+)", cells)
    column = _column(start.group(1)) if start else 0
    row = int(start.group(2)) - 1 if start and not append else len(rows)
    for offset, given in enumerate(values):
        while len(rows) <= row + offset:
            rows.append([])
        line = rows[row + offset]
        while len(line) < column + len(given):
            line.append("")
        line[column : column + len(given)] = ["" if v is None else str(v) for v in given]


def _column(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number - 1


def _error(status: int, state: str, message: str) -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"code": status, "message": message, "status": state}}
    )
