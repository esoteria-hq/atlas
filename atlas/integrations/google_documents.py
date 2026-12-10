"""A Google Doc, Sheet or Slides file read through its own app's API, for one Drive doesn't show
Atlas (it holds `drive.file`, so Drive shows only the files Atlas made): the id a link names, the
file as its app knows it, and a Doc's or Slides file's words. A Sheet's cells are read through the
Sheets API as for any Sheet (`google_drive.sheet_values`)."""

import re
from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError, provider_refusal, reasons
from atlas.integrations.file_types import FileItem
from atlas.integrations.google_drive import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

# Each app, where its API reads a file, the fields naming it, and the type Drive keeps it as.
_APPS: tuple[tuple[str, str, str, str], ...] = (
    ("document", "https://docs.googleapis.com/v1/documents", "title", GOOGLE_DOC),
    (
        "spreadsheets",
        "https://sheets.googleapis.com/v4/spreadsheets",
        "properties.title",
        GOOGLE_SHEET,
    ),
    ("presentation", "https://slides.googleapis.com/v1/presentations", "title", GOOGLE_SLIDES),
)
# A Google link's file id: docs.google.com/<app>/d/<id>/…, drive.google.com/file/d/<id>/…, or
# …?id=<id>.
_LINKED = re.compile(r"^https?://(?:docs|drive)\.google\.com/.*?(?:/d/|[?&]id=)([\w-]+)")
_DOC_PARA = "paragraph(paragraphStyle/namedStyleType,elements/textRun/content)"
_DOC_BODY = (
    f"content({_DOC_PARA},"
    f"table/tableRows/tableCells/content({_DOC_PARA},"
    f"table/tableRows/tableCells/content({_DOC_PARA})))"
)
_DOC_TAB = f"tabProperties/title,documentTab/body({_DOC_BODY})"
_DOC_FIELDS = f"body({_DOC_BODY}),tabs({_DOC_TAB},childTabs({_DOC_TAB},childTabs({_DOC_TAB})))"
_SLIDE_TEXT = "text/textElements/textRun/content"
_SLIDE_LEAF = f"shape({_SLIDE_TEXT}),table/tableRows/tableCells({_SLIDE_TEXT})"
_SLIDE_GROUP = (
    f"elementGroup/children({_SLIDE_LEAF},"
    f"elementGroup/children({_SLIDE_LEAF},"
    f"elementGroup/children({_SLIDE_LEAF})))"
)
_SLIDE_NOTES = (
    "slideProperties/notesPage("
    f"notesProperties/speakerNotesObjectId,pageElements(objectId,shape({_SLIDE_TEXT})))"
)
_SLIDES_FIELDS = f"slides(pageElements({_SLIDE_LEAF},{_SLIDE_GROUP}),{_SLIDE_NOTES})"


def file_id(named: str) -> str:
    """The id of the file a Google Docs, Sheets, Slides or Drive link names; `named` itself when
    it is no such link."""
    linked = _LINKED.match(named.strip())
    return linked.group(1) if linked else named


async def item(http: httpx.AsyncClient, access_token: str, file_id: str) -> FileItem | None:
    """The file as Docs, Sheets or Slides knows it, asking each in turn; None when none of them
    has it (or lets the user see it). Raises ProviderError for any other refusal."""
    for app, url, fields, mime_type in _APPS:
        found = await _read(http, access_token, f"{url}/{segment(file_id)}", {"fields": fields})
        if found is None:
            continue
        properties = cast(Json, found.get("properties") or {})
        name = str(found.get("title") or properties.get("title") or "")
        link = f"https://docs.google.com/{app}/d/{file_id}/edit"
        return FileItem(file_id, name, mime_type, "", "", link, drive_hides=True)
    return None


async def doc_text(http: httpx.AsyncClient, access_token: str, doc_id: str) -> str:
    """A Doc's words, every tab's: headings marked with #, a table's rows as | cells |. Raises
    ProviderError."""
    url = f"https://docs.googleapis.com/v1/documents/{segment(doc_id)}"
    found = await _read(
        http, access_token, url, {"includeTabsContent": "true", "fields": _DOC_FIELDS}
    )
    if found is None:
        raise ProviderError("not_found", "Google has no such document.")
    tabs = _tabs(cast(list[Json], found.get("tabs") or []))
    if not tabs:
        return _body(cast(Json, found.get("body") or {}))
    return "\n\n".join(
        f"Tab: {title}\n{words}" if len(tabs) > 1 else words for title, words in tabs
    ).strip()


async def slides_text(http: httpx.AsyncClient, access_token: str, deck_id: str) -> str:
    """A Slides file's words, slide by slide: its text boxes, tables and speaker notes. Raises
    ProviderError."""
    url = f"https://slides.googleapis.com/v1/presentations/{segment(deck_id)}"
    found = await _read(http, access_token, url, {"fields": _SLIDES_FIELDS})
    if found is None:
        raise ProviderError("not_found", "Google has no such presentation.")
    slides: list[str] = []
    for number, slide in enumerate(cast(list[Json], found.get("slides") or []), 1):
        words = "\n".join(_shown(cast(list[Json], slide.get("pageElements") or [])))
        notes = _notes(slide)
        said = "\n".join(part for part in (words, f"Notes: {notes}" if notes else "") if part)
        slides.append(f"Slide {number}\n{said}".strip())
    return "\n\n".join(slides)


async def _read(http: httpx.AsyncClient, access_token: str, url: str, params: Json) -> Json | None:
    """The app's answer; None when it has no such file, or one of another app's kind (400) or one
    the user can't see (a 403 giving no reason). A 403 that gives one, such as the API being off
    for the Google Cloud app Atlas signs in with, is an error in Google's words."""
    bearer = {"Authorization": f"Bearer {access_token}"}
    response = await http.get(url, params=params, headers=bearer)
    if not response.is_error:
        return cast(Json, response.json())
    error = provider_refusal("Google", response)
    if error.kind == "not_found" or error.kind == "failed" and error.status == 400:
        return None
    if error.kind == "failed" and error.status == 403:
        if not reasons(response):
            return None
        said = f": {error.said}" if error.said else "."
        raise ProviderError("failed", f"Google refused Atlas this file (403){said}", status=403)
    raise error


def _tabs(tabs: list[Json]) -> list[tuple[str, str]]:
    """Each tab's title and words, a tab's child tabs after it."""
    found: list[tuple[str, str]] = []
    for tab in tabs:
        title = str(cast(Json, tab.get("tabProperties") or {}).get("title") or "")
        body = cast(Json, cast(Json, tab.get("documentTab") or {}).get("body") or {})
        found.append((title, _body(body)))
        found.extend(_tabs(cast(list[Json], tab.get("childTabs") or [])))
    return found


def _body(body: Json) -> str:
    lines: list[str] = []
    for element in cast(list[Json], body.get("content") or []):
        if "paragraph" in element:
            lines.append(_paragraph(cast(Json, element["paragraph"])))
        elif "table" in element:
            rows = cast(list[Json], cast(Json, element["table"]).get("tableRows") or [])
            for row in rows:
                cells = [
                    _body(cell).replace("\n", " ").strip()
                    for cell in cast(list[Json], row.get("tableCells") or [])
                ]
                lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines).strip()


def _paragraph(paragraph: Json) -> str:
    words = "".join(
        str(cast(Json, element.get("textRun") or {}).get("content") or "")
        for element in cast(list[Json], paragraph.get("elements") or [])
    ).rstrip("\n")
    style = str(cast(Json, paragraph.get("paragraphStyle") or {}).get("namedStyleType") or "")
    level = {"TITLE": 1, "HEADING_1": 1, "HEADING_2": 2, "HEADING_3": 3}.get(style)
    return f"{'#' * level} {words}" if level and words else words


def _shown(elements: list[Json]) -> list[str]:
    """The words of a slide's elements, in order: text boxes, tables row by row, groups' own."""
    words: list[str] = []
    for element in elements:
        if "shape" in element:
            text = _text(cast(Json, cast(Json, element["shape"]).get("text") or {}))
            if text:
                words.append(text)
        elif "table" in element:
            for row in cast(list[Json], cast(Json, element["table"]).get("tableRows") or []):
                cells = [
                    _text(cast(Json, cell.get("text") or {})).replace("\n", " ")
                    for cell in cast(list[Json], row.get("tableCells") or [])
                ]
                words.append("| " + " | ".join(cells) + " |")
        elif "elementGroup" in element:
            group = cast(Json, element["elementGroup"])
            words.extend(_shown(cast(list[Json], group.get("children") or [])))
    return words


def _notes(slide: Json) -> str:
    notes = cast(Json, cast(Json, slide.get("slideProperties") or {}).get("notesPage") or {})
    speaker = cast(Json, notes.get("notesProperties") or {}).get("speakerNotesObjectId")
    return "\n".join(
        _text(cast(Json, cast(Json, element.get("shape") or {}).get("text") or {}))
        for element in cast(list[Json], notes.get("pageElements") or [])
        if element.get("objectId") == speaker
    ).strip()


def _text(text: Json) -> str:
    return "".join(
        str(cast(Json, element.get("textRun") or {}).get("content") or "")
        for element in cast(list[Json], text.get("textElements") or [])
    ).strip()
