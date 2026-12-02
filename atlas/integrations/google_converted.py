"""What a Google Sheet, Doc or Slides file that Drive converted from an Office file holds, read back
to compare with what Atlas made: a Sheet's sheet names, formula cells and charts (Sheets API), a
deck's slides (Slides API), a Doc's pages (its PDF export)."""

import io
from typing import Any

import httpx

from atlas.integrations.errors import provider_error
from atlas.integrations.office_outline import Office, Outline
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

_SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
_SLIDES = "https://slides.googleapis.com/v1/presentations"
_DRIVE = "https://www.googleapis.com/drive/v3/files"


async def converted(
    http: httpx.AsyncClient, access_token: str, file_id: str, office: Office
) -> Outline:
    """What the file `file_id` holds, as far as an Office file of kind `office` is compared.
    Raises ProviderError; ValueError for a Doc whose PDF can't be read."""
    if office == "spreadsheet":
        return await _sheet(http, access_token, file_id)
    if office == "presentation":
        found = await _get(
            http, access_token, f"{_SLIDES}/{segment(file_id)}", {"fields": "slides.objectId"}
        )
        return Outline(slides=len(found.get("slides", [])))
    return Outline(pages=await _pages(http, access_token, file_id))


async def _sheet(http: httpx.AsyncClient, access_token: str, sheet_id: str) -> Outline:
    url = f"{_SHEETS}/{segment(sheet_id)}"
    listed = await _get(
        http, access_token, url, {"fields": "sheets(properties.title,charts.chartId)"}
    )
    sheets: list[Json] = listed.get("sheets", [])
    titles = [str(sheet["properties"]["title"]) for sheet in sheets]
    values = await _get(
        http,
        access_token,
        f"{url}/values:batchGet",
        {"ranges": [_range(title) for title in titles], "valueRenderOption": "FORMULA"},
    )
    formulas = {
        f"{title}!{_column(column)}{row}"
        for title, found in zip(titles, values.get("valueRanges", []), strict=False)
        for row, cells in enumerate(found.get("values", []), 1)
        for column, value in enumerate(cells)
        if isinstance(value, str) and value.startswith("=")
    }
    return Outline(
        sheets=tuple(titles),
        formulas=frozenset(formulas),
        charts=sum(len(sheet.get("charts", [])) for sheet in sheets),
    )


async def _pages(http: httpx.AsyncClient, access_token: str, file_id: str) -> int:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    response = await http.get(
        f"{_DRIVE}/{segment(file_id)}/export",
        params={"mimeType": "application/pdf"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.is_error:
        raise provider_error("Google", response)
    try:
        return len(PdfReader(io.BytesIO(response.content)).pages)
    except PdfReadError as error:
        raise ValueError(f"Google's PDF of the Doc can't be read: {error}") from error


async def _get(http: httpx.AsyncClient, access_token: str, url: str, params: Json) -> Json:
    response = await http.get(
        url, params=params, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.is_error:
        raise provider_error("Google", response)
    return response.json()


def _range(title: str) -> str:
    return "'" + title.replace("'", "''") + "'"


def _column(index: int) -> str:
    """The letters of the column at 0-based `index`: A, Z, AA."""
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters
