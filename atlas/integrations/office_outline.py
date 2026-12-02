"""What an Office file holds that a conversion to another app's file may lose, and what was lost: a
workbook's sheet names, the cells that hold formulas and its charts, a deck's slides, a document's
pages. A package is read by its parts' names and XML alone, never opened in an Office library
(docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md)."""

import io
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal
from xml.etree.ElementTree import Element, ParseError

from defusedxml.ElementTree import fromstring, iterparse

from atlas.file_limits import FileReadingSettings
from atlas.integrations.file_parse import validate_package

type Office = Literal["spreadsheet", "document", "presentation"]

# How many of the cells whose formulas were lost a finding names before counting the rest.
_NAMED_CELLS = 5
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_RELATIONSHIP = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


@dataclass(frozen=True)
class Outline:
    """What a file holds, as far as it is known: `pages` 0 when no one counted them."""

    sheets: tuple[str, ...] = ()
    # Each cell holding a formula, as Sheet!A1.
    formulas: frozenset[str] = field(default_factory=frozenset[str])
    charts: int = 0
    slides: int = 0
    pages: int = 0


def outline(content: bytes, settings: FileReadingSettings, *, pages: int = 0) -> Outline | None:
    """What the Office package `content` holds, given its `pages` when they were counted; None
    for a file that isn't a package Atlas can read this way (a legacy .xls, .doc or .ppt)."""
    try:
        validate_package(content, settings)
        with zipfile.ZipFile(io.BytesIO(content)) as package:
            names = package.namelist()
            sheets = _sheets(package) if "xl/workbook.xml" in names else []
            return Outline(
                sheets=tuple(title for title, _ in sheets),
                formulas=frozenset(
                    f"{title}!{cell}"
                    for title, part in sheets
                    if part in names
                    for cell in _formula_cells(package, part)
                ),
                charts=_count(names, r"xl/charts/chart\d+\.xml"),
                slides=_count(names, r"ppt/slides/slide\d+\.xml"),
                pages=pages,
            )
    except (zipfile.BadZipFile, ParseError, KeyError, ValueError):
        return None


def comparable(office: Office, made: Outline) -> bool:
    """Whether `lost` can compare anything of what Atlas `made`: a document only by its pages,
    when they were counted."""
    return office != "document" or made.pages > 0


def lost(office: Office, made: Outline, converted: Outline) -> list[str]:
    """What `converted`, the file Atlas `made` as it came out of a conversion, lost, each as a
    sentence the rep reads; nothing when it kept everything that was known."""
    if office == "spreadsheet":
        return _sheets_lost(made, converted)
    if office == "presentation" and converted.slides < made.slides:
        return [f"It has {converted.slides} of the deck's {made.slides} slides."]
    if office == "document" and made.pages and 0 < converted.pages < made.pages:
        return [
            f"It has {_pages(converted.pages)} where the document Atlas made has {made.pages}:"
            " something may not have come through."
        ]
    return []


def _sheets_lost(made: Outline, converted: Outline) -> list[str]:
    found: list[str] = []
    missing = [title for title in made.sheets if title not in converted.sheets]
    if missing:
        found.append("These sheets didn't come through: " + ", ".join(missing) + ".")
    plain = sorted(
        cell
        for cell in made.formulas - converted.formulas
        if cell.rpartition("!")[0] not in missing
    )
    if plain:
        named = ", ".join(plain[:_NAMED_CELLS])
        more = f" and {len(plain) - _NAMED_CELLS} more" if len(plain) > _NAMED_CELLS else ""
        found.append(f"These cells lost their formulas and hold plain values: {named}{more}.")
    if converted.charts < made.charts:
        found.append(
            f"{made.charts - converted.charts} of its {made.charts} charts didn't come through."
        )
    return found


def _pages(count: int) -> str:
    return "1 page" if count == 1 else f"{count} pages"


def _sheets(package: zipfile.ZipFile) -> list[tuple[str, str]]:
    """Each sheet's title and the part holding its cells, in the workbook's order."""
    workbook = _xml(package, "xl/workbook.xml")
    targets = {
        str(link.get("Id")): str(link.get("Target", ""))
        for link in _xml(package, "xl/_rels/workbook.xml.rels")
    }
    sheets: list[tuple[str, str]] = []
    for sheet in workbook.iter(_MAIN + "sheet"):
        target = targets.get(str(sheet.get(_RELATIONSHIP)), "")
        part = target.lstrip("/") if target.startswith("/") else str(PurePosixPath("xl", target))
        sheets.append((str(sheet.get("name", "")), part))
    return sheets


def _formula_cells(package: zipfile.ZipFile, part: str) -> Iterator[str]:
    with package.open(part) as cells:
        for _, cell in iterparse(cells):
            if cell.tag == _MAIN + "c":
                if cell.find(_MAIN + "f") is not None:
                    yield str(cell.get("r", ""))
                cell.clear()


def _xml(package: zipfile.ZipFile, part: str) -> Element:
    root: Element = fromstring(package.read(part))
    return root


def _count(names: list[str], part: str) -> int:
    return sum(1 for name in names if re.fullmatch(part, name))
